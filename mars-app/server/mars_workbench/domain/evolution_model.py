"""Static, best-effort module inspection. Never import or execute submitted code."""

import ast
import itertools
import math
import re


def _value(node, env):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Name, ast.Attribute)):
        return env.get(ast.unparse(node))
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_value(x, env) for x in node.elts]
    if isinstance(node, ast.Subscript):
        source = _value(node.value, env)
        key = _value(node.slice, env)
        if isinstance(source, dict) and isinstance(key, str):
            return source.get(key)
    if isinstance(node, ast.Call) and node.args:
        val = _value(node.args[0], env)
        name = ast.unparse(node.func)
        if name in ("int", "list", "tuple"):
            return val
        if name == "len" and isinstance(val, (list, dict)):
            return len(val)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "get":
            source = _value(node.func.value, env)
            if isinstance(source, dict) and isinstance(val, str):
                return source.get(val, _value(node.args[1], env) if len(node.args) > 1 else None)
    if isinstance(node, ast.BinOp):
        a, b = _value(node.left, env), _value(node.right, env)
        if all(type(v) is int and abs(v) < 10**8 for v in (a, b)):
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.FloorDiv) and b:
                return a // b


def _details(call, cls, env):
    name = ast.unparse(call.func).split(".")[-1].lower()
    fields = []
    args = {}
    init = next((f for f in cls.body if getattr(f, "name", "") == "__init__"), None) if cls else None
    if init:
        fields = [a.arg for a in init.args.args[1:]]
        args.update(zip(fields[-len(init.args.defaults) :], init.args.defaults))
    elif "conv" in name or name == "linear":
        fields = ["in_ch", "out_ch", "kernel_size", "stride", "padding", "dilation", "groups"]
    args.update(zip(fields, call.args))
    args.update({k.arg: k.value for k in call.keywords if k.arg})
    aliases = {
        "in_channels": "in_ch",
        "out_channels": "out_ch",
        "in_features": "in_ch",
        "out_features": "out_ch",
        "in_per_band": "in_ch",
        "out_per_band": "out_ch",
        "kernel_size": "taps",
        "channels": "ch",
    }
    details = {}
    for key, expr in args.items():
        key = aliases.get(key, key)
        value = _value(expr, env)
        if key == "taps" and isinstance(value, list) and all(type(x) is int for x in value[:3]):
            value = math.prod(value[:3])
        if type(value) is int and 0 < value <= 10**8 and not re.search("password|secret|token", key, re.IGNORECASE):
            details[key] = value
        elif key in {"taps", "groups", "dilation", "rank", "in_ch", "out_ch"}:
            details[key] = (
                "?"
                if any(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in ast.walk(expr))
                else ast.unparse(expr)[:56]
            )
    return details


def _kind(name, d, code):
    name = name.lower()
    code = code.lower()
    if re.search("butterfly|2x2|channel_shuffle|interleave", name + " " + code):
        return "butterfly"
    if re.search(r"^lut|lut\d|lut$|knots|spline|piecewise|lookup", name) or re.search(
        r"\blut|knots|cumsum|spline|piecewise|lookup", code
    ):
        return "lut"
    if re.search("mixer|conj|shifts|terms", name + " " + code) or re.search(r"return \w+ \* \w+", code):
        return "mixer"
    rank = d.get("rank")
    if (
        ("down" in code and "up" in code)
        or re.search("bottleneck|low_?rank", name)
        or (isinstance(rank, int) and any(isinstance(d.get(k), int) and rank < d[k] for k in ("ch", "in_ch", "out_ch")))
    ):
        return "bottleneck"
    if d.get("taps", 1) != 1 or "fir" in name:
        return "fir_taps"
    if d.get("groups", 1) != 1 or re.search("block|sparse", name):
        return "block_matrix"
    if re.search("linear|conv|dense", name) or re.search(r"einsum|matmul|\.linear\(", code) or "taps" in d:
        return "dense_matrix"
    return "op"


class _Flow(ast.NodeVisitor):
    """Visit inner calls first, following helper methods and container iterations."""

    def __init__(self, methods, modules):
        self.methods = methods
        self.modules = modules
        self.order = []
        self.seen = set()
        self.products = []

    def method(self, name):
        if name in self.methods and name not in self.seen:
            self.seen.add(name)
            self.visit(self.methods[name])

    def visit_Call(self, node):
        for arg in node.args + node.keywords:
            self.visit(arg)
        if isinstance(node.func, ast.Attribute) and ast.unparse(node.func.value) == "self":
            self.method(node.func.attr)
        self.visit(node.func)
        if re.search(r"\.conj$|^torch\.conj$", ast.unparse(node.func)):
            self.product(node)

    def product(self, node):
        if not self.products:
            self.order.append("×")
        self.products.append(ast.dump(node))

    def visit_Subscript(self, node):
        # Index arithmetic (e.g. band * width) isn't signal mixing.
        self.visit(node.value)

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Mult) and (
            re.search(r"shifts|terms|conj", ast.unparse(node))
            or (isinstance(node.left, ast.Name) and isinstance(node.right, ast.Name))
        ):
            self.product(node)

    def visit_Attribute(self, node):
        if ast.unparse(node.value) == "self" and node.attr in self.modules and node.attr not in self.order:
            self.order.append(node.attr)
        self.generic_visit(node)


def _network(methods, classes, config):
    init = methods.get("__init__")
    if not init:
        return []
    env = {arg.arg: config.get(arg.arg, config) for arg in init.args.args[1:]}
    loops = {}
    modules = {}
    for node in sorted(ast.walk(init), key=lambda n: getattr(n, "lineno", 0)):
        if isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.target, ast.Name):
            items = _value(node.iter, env)
            if isinstance(items, list) and items:
                loops[node.target.id] = items[:256]
                env[node.target.id] = items[0]
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            key = ast.unparse(target)
            if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Call) and node.value.args:
                # A parser that unpacks a table into parallel lists generally preserves its length.
                source = _value(node.value.args[0], env)
                if isinstance(source, list):
                    for field in target.elts:
                        env[ast.unparse(field)] = source
            val = _value(node.value, env)
            env[key] = val
            if not re.fullmatch(r"self\.\w+", key) or not isinstance(node.value, ast.Call):
                continue
            name = ast.unparse(node.value.func).split(".")[-1]
            if name[:1].isupper() and name != "Parameter":
                modules.setdefault(target.attr, []).append(node.value)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append":
            key = ast.unparse(node.func.value).removeprefix("self.")
            if key in modules and node.args and isinstance(node.args[0], ast.Call):
                modules[key].append(node.args[0])
    flow = _Flow(methods, modules)
    flow.method("forward")
    stages = []
    for key in flow.order or modules:
        if key == "×":
            stages.append(
                {
                    "id": key,
                    "name": "Mix",
                    "class_name": "Multiply",
                    "details": {},
                    "visual_kind": "mixer",
                    "signature": flow.products,
                }
            )
            continue
        calls = modules[key]
        nested = [c for root in calls for c in ast.walk(root) if isinstance(c, ast.Call)]
        operators = [
            c
            for c in nested
            if ast.unparse(c.func).split(".")[-1][:1].isupper()
            and ast.unparse(c.func).split(".")[-1] not in {"ModuleList", "ModuleDict", "Sequential"}
        ]
        call = (operators or calls)[0]
        name = ast.unparse(call.func).split(".")[-1]
        cls = classes.get(name)
        details = _details(call, cls, env)
        for variable, items in loops.items():
            if not any(isinstance(n, ast.Name) and n.id == variable for n in ast.walk(call)):
                continue
            parts = [_details(call, cls, {**env, variable: item}) for item in items]
            taps = [part.get("taps") for part in parts]
            if len(parts) > 1 and all(isinstance(x, int) for x in taps):
                details["total_taps"] = sum(taps)
                for param in ("taps", "dilation"):
                    values = [part.get(param, 1) for part in parts]
                    if len(set(values)) > 1:
                        details[param] = "/".join(map(str, values))
            break
        code = ast.unparse(cls) if cls else ""
        kind = _kind(name, details, code)
        if len(operators) > 1 and ast.unparse(calls[0].func).endswith("Sequential"):
            other = _details(operators[-1], None, env)
            if all(
                isinstance(v, int) for v in (details.get("in_ch"), details.get("out_ch"), other.get("out_ch"))
            ) and details["out_ch"] < min(details["in_ch"], other["out_ch"]):
                details.update(rank=details["out_ch"], out_ch=other["out_ch"])
                kind = "bottleneck"
        signature = [ast.dump(c) for c in calls] + [
            ast.dump(classes[n]) for c in operators if (n := ast.unparse(c.func).split(".")[-1]) in classes
        ]
        stages.append(
            {
                "id": key,
                "name": key,
                "class_name": name,
                "details": details,
                "visual_kind": kind,
                "signature": signature,
            }
        )
    return stages


def inspect_model(source, config=None):
    try:
        classes = {c.name: c for c in ast.parse(source).body if isinstance(c, ast.ClassDef)}
        networks = []
        for cls in classes.values():
            methods = {f.name: f for f in cls.body if isinstance(f, ast.FunctionDef)}
            if "forward" in methods:
                networks.append(_network(methods, classes, config or {}))
        return max(reversed(networks), key=len, default=[])
    except (SyntaxError, ValueError, RecursionError):
        return []


def _weights(stage):
    d = stage["details"]

    def num(k, default=1):
        v = d.get(k)
        return v if isinstance(v, (float, int)) and 0 < v <= 10**10 else default

    a, b = num("in_ch", num("rank")), num("out_ch", num("rank"))
    kind = stage["visual_kind"]
    groups = num("groups")
    taps = num("total_taps", num("taps"))
    size = a * b * taps / groups
    if isinstance(stage.get("cost_share"), (int, float)) and stage["cost_share"] >= 0:
        return stage["cost_share"], stage.get("param_share", stage["cost_share"])
    if kind == "bottleneck":
        size = (a + b) * num("rank")
    elif kind == "butterfly":
        size = 2 * b * math.ceil(math.log2(max(2, a / groups)))
    elif kind == "fir_taps" and "in_ch" not in d:
        size = b * taps
    elif kind == "lut":
        return b * 2, b * num("num_knots")
    elif kind == "mixer":
        return b, 0
    return size * num("bands"), size


def architecture(source_file, stages, baseline, build, reference, inputs=None, outputs=None):
    sides = (baseline, stages)
    totals = [m.get("fwd_real_macs") for m in (reference, build)]
    measured = all(isinstance(t, (float, int)) and t > 0 for t, s in zip(totals, sides) if s)
    breakdown = {"unit": "MACs" if measured else "relative"}
    originals = {s["id"]: s for s in baseline}
    for label, layers, total, metrics in zip(("baseline", "candidate"), sides, totals, (reference, build)):
        weights = [_weights(s) for s in layers]
        cost = sum(w[0] for w in weights)
        params = sum(w[1] for w in weights)
        total = total if measured and layers else cost
        segments = []
        for s, (mac, p) in zip(layers, weights):
            old = originals.get(s["id"])
            status = (
                "added"
                if not old
                else "unchanged"
                if all(s.get(k) == old.get(k) for k in ("signature", "details", "class_name", "visual_kind"))
                else "modified"
            )
            share = mac / (cost or 1)
            portion = p / (params or 1)
            s.update(
                change_status=status,
                cost_share=share,
                param_share=portion,
                hotspot=share > 0.25,
                summary=" · ".join(f"{k}={v}" for k, v in s["details"].items()),
                baseline_class=(old or {}).get("class_name"),
                baseline_visual_kind=(old or {}).get("visual_kind"),
            )
            if isinstance(metrics.get("params"), (float, int)):
                s["estimated_params"] = round(portion * metrics["params"])
            segments.append({"id": s["id"], "label": s["name"], "share": share, "value": total * share})
        breakdown[label + "_segments"] = segments
        breakdown[label + "_total"] = total
    for s in baseline + stages:
        s.pop("signature", None)
    chain = ["IN", *(s["id"] for s in stages), "OUT"]
    return {
        "source_file": source_file,
        "inputs": inputs or ["IN"],
        "outputs": outputs or ["OUT"],
        "stages": stages,
        "baseline_stages": baseline,
        "layer_breakdown": breakdown,
        "edges": [{"source": a, "target": b} for a, b in itertools.pairwise(chain)],
    }
