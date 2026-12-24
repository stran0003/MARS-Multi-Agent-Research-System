"""Offline extraction and the same public route used by the evolution explorer."""

import json

import pytest
from mars_workbench.adapters.legacy_artifacts_visuals import Reader, read_curves, visuals
from mars_workbench.domain.evolution_model import architecture, inspect_model
from test_workbench_v1 import body, create_run, mount, write

MODEL = """
class Net(nn.Module):
    def __init__(self):
        self.f = nn.Conv1d(8, 16, 5, dilation=2, groups=2)
        self.a = Butterfly2x2()
        self.b = nn.Conv2d(8, 8, kernel_size=1, groups=4)
        self.c = nn.Linear(8, 8)
        self.d = Spline()
        self.e = nn.ReLU()
        self.g = nn.Sequential(nn.Linear(16,4),nn.Linear(4,16))

    def first(self,x):
        return self.b(self.a(x))

    def forward(self,x):
        x = self.first(x)
        x = self.c(x)
        x = x.conj() * x
        return self.g(self.f(self.e(self.d(x))))
"""


def test_topology_and_cost():
    layers = inspect_model(MODEL)
    assert [x["visual_kind"] for x in layers] == [
        "butterfly",
        "block_matrix",
        "dense_matrix",
        "mixer",
        "lut",
        "op",
        "fir_taps",
        "bottleneck",
    ]
    assert layers[-2]["details"] == {"in_ch": 8, "out_ch": 16, "taps": 5, "dilation": 2, "groups": 2}
    base = inspect_model(MODEL.replace("groups=4", "groups=1").replace("self.d(x)", "x"))
    result = architecture("net.py", layers, base, {"params": 400, "fwd_real_macs": 550}, {"fwd_real_macs": 900})
    assert layers[0]["change_status"] == "unchanged"
    assert layers[1]["change_status"] == "modified"
    assert layers[1]["baseline_visual_kind"] == "dense_matrix"
    assert layers[4]["change_status"] == "added"
    assert layers[-2]["hotspot"]
    assert sum(x["param_share"] for x in layers) == pytest.approx(1)
    assert sum(s["value"] for s in result["layer_breakdown"]["candidate_segments"]) == pytest.approx(550)
    assert result["edges"][0] == {"source": "IN", "target": "a"}
    assert inspect_model("invalid python") == []


def training(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "training.csv").write_text(data, encoding="utf-8")


def test_local_curves(tmp_path):
    root = tmp_path / "runs" / "r"
    training(root / "first/data", "epoch,loss,val_res_db,other,note\n1,2.5,-6,1,a\n2,1,,nan,b\n3,0.5,-9,3,c")
    values = read_curves(Reader(root), "first")
    assert values == {"loss": [[1, 2.5], [2, 1], [3, 0.5]], "val_res_db": [[1, -6], [3, -9]], "other": [[1, 1], [3, 3]]}
    write(root / "later/result.json", {"curve": [[1, 5], [2, 4]]})
    assert read_curves(Reader(root), "later") == {"loss": [[1, 5], [2, 4]]}
    training(tmp_path / "outside/data", "epoch,loss\n1,3")
    assert not read_curves(Reader(root), "../../outside")
    assert not read_curves(Reader(root), str(tmp_path / "outside"))


def test_http_and_proposal(tmp_path, monkeypatch):
    project = tmp_path / "lab"
    root = create_run(project)
    client, prefix = mount(project, tmp_path, monkeypatch)
    url = prefix + "/runs/forest/evolution/nodes/"
    (project / "source").mkdir(exist_ok=True)
    (project / "source/model.py").write_text(MODEL, encoding="utf-8")
    write(root / "step2/baseline_screen.json", {"dev": {"run_dir": "base"}})
    training(root / "base/data", "epoch,loss\n1,4")
    for i in (1, 2):
        evidence = {"screen": {"dev": {"run_dir": f"test{i}"}}}
        write(root / f"step2/R/i{i}/record.json", {"iteration": i, "evidence": evidence})
        training(root / f"test{i}/data", f"epoch,loss\n1,{i}")
    result = body(client.get(url + "proposal%3AR/visuals"))["data"]
    assert result["focus_candidate_id"] == "R-i2"
    assert len(result["architecture"]["stages"]) == 8
    loss = result["curves"]["series"][0]
    assert loss["baseline"] == [[1, 4]]
    assert [r["active"] for r in loss["runs"]] == [False, True]
    assert [r["points"] for r in loss["runs"]] == [[[1, 1]], [[1, 2]]]
    body(client.get(url + "missing/visuals"), 404)
    assert body(client.get(url + "baseline/visuals"))["data"]["kind"] == "baseline"
    file = root / "step2/R/i2/record.json"
    record = json.loads(file.read_text(encoding="utf-8"))
    record["evidence"].update(
        verify={"dev": {"run_dir": "final"}},
        checks={"architecture_graph": {"stages": [{"id": "override", "visual_kind": "lut"}]}},
    )
    write(file, record)
    write(root / "final/result.json", {"curve": [[1, 9]]})
    verified = visuals(Reader(root), "R-i2")
    assert verified["curves"]["stage"] == "verify"
    assert verified["curves"]["series"][0]["runs"][0]["points"] == [[1, 9]]
    assert verified["architecture"]["stages"][0]["id"] == "override"


def test_container_taps_and_index_arithmetic():
    layers = inspect_model(
        """
class Stack(nn.Module):
    def __init__(self, cfg):
        self.filters = nn.ModuleList([nn.Conv1d(4,4,f['taps']) for f in cfg['banks']])
    def forward(self, x):
        return [layer(x[:,i*width:]) for i,layer in enumerate(self.filters)]
""",
        {"banks": [{"taps": 3}, {"taps": 7}]},
    )
    assert len(layers) == 1
    assert layers[0]["details"]["total_taps"] == 10
    assert layers[0]["visual_kind"] == "fir_taps"


def test_relocated_project_evals_curve_rebases_cleanly(tmp_path):
    project = tmp_path / "intranet_copy"
    root = create_run(project)
    eval_dir = project / "workspace/bindings/abcdef12/evals/cand-1/ddev-n10-s1"
    training(eval_dir / "data", "epoch,loss\n1,3.5\n2,1.25")
    foreign = r"D:\other_pc\old_folder\workspace\bindings\abcdef12\evals\cand-1\ddev-n10-s1"
    assert read_curves(Reader(root), foreign) == {"loss": [[1, 3.5], [2, 1.25]]}
    assert not read_curves(Reader(root), r"D:\other_pc\workspace\bindings\abcdef12\evals\..\secret")
