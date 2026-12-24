"""Policy-guarded literature search, cached full text and verifiable evidence quotes."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from typing import Any

from mars.model_errors import account_failure

HEADERS = {"User-Agent": "MARS-research/0.1 (mailto:research-tooling@localhost)"}
WEB_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_WEB = "https://arxiv.org/search/"
ARXIV_STOP_WORDS = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "from",
        "using",
        "via",
        "into",
        "that",
        "this",
        "over",
        "under",
        "between",
        "about",
        "are",
        "was",
        "were",
        "has",
        "have",
        "can",
        "its",
        "our",
        "non",
        "all",
        "per",
    ]
)
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCES = {
    "engines": {"arxiv": {}, "openalex": {}, "crossref": {}, "web": {}},
    "fulltext": [],
    "on_unavailable": "continue",
}


class SearchAccountError(RuntimeError):
    """An optional search engine needs billing/account action, not retries."""


def _check_account(error):
    body = None
    if getattr(error, 'code', None) in (402, 403, 429) and hasattr(error, 'read'):
        body = error.read().decode('utf-8', 'replace')
    if account_failure(error, body=body):
        raise SearchAccountError(
            '检索服务账户余额不足、额度已用完或账户已停用：' + str(body or error)[:1000]
        ) from error


def _authorize(operation: str) -> None:
    from mars import jobs
    from mars.tools import ACTIVE, Registry

    registry = ACTIVE.get()
    directory = jobs.current_directory()
    if registry is None and directory:
        registry = Registry(json.loads((directory / 'job.json').read_text(encoding='utf-8'))['project_root'])
    if registry:
        registry.require_external(operation)


def load_sources(path: Path | None = None) -> dict[str, Any]:
    """configs/sources.yaml or MARS_SOURCES_CONFIG; without a file the four public engines are used."""
    import yaml

    path = path or Path(os.environ.get("MARS_SOURCES_CONFIG") or ROOT / "configs/sources.yaml")
    return (
        {**DEFAULT_SOURCES, **(yaml.safe_load(path.read_text(encoding="utf-8")) or {})}
        if path.is_file()
        else DEFAULT_SOURCES
    )


def _ssl_context() -> ssl.SSLContext | None:
    if (
        os.environ.get("MARS_SSL_NO_VERIFY", "").strip().lower() in {"1", "true", "yes"}
        or os.environ.get("NODE_TLS_REJECT_UNAUTHORIZED", "").strip() == "0"
    ):
        return ssl._create_unverified_context()
    return None


def _urlopen(request: urllib.request.Request, timeout: float):
    ctx = _ssl_context()
    proxy = os.environ.get("MARS_RESEARCH_PROXY", "").strip()
    if proxy:
        handlers: list[Any] = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})]
        if ctx is not None:
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        return urllib.request.build_opener(*handlers).open(request, timeout=timeout)
    options = {"context": ctx} if ctx is not None else {}
    return urllib.request.urlopen(request, timeout=timeout, **options)


def _get(url: str, timeout: float = 30, attempts: int = 4, *, authorize=None, headers=None) -> bytes:
    """GET with backoff on rate limits and transient TLS/proxy failures."""
    for attempt in range(attempts):
        (authorize or _authorize)('http_get')
        try:
            request = urllib.request.Request(url, headers=HEADERS if headers is None else headers)
            with _urlopen(request, timeout=timeout) as response:
                return response.read()
        except Exception as error:
            _check_account(error)
            if attempt == attempts - 1 or (getattr(error, "code", None) not in (None, 429, 500, 502, 503, 504)):
                raise
            time.sleep(3 * 2**attempt)
    raise AssertionError("unreachable")


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _arxiv_keywords(query: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-z0-9\-]+", query) if len(w) > 2 and w.lower() not in ARXIV_STOP_WORDS][:4]


def _arxiv_queries(query: str):
    words = _arxiv_keywords(query)
    if words:
        yield words
    for size in range(len(words) - 1, 1, -1):
        yield words[:size]


def arxiv(
    query: str, limit: int = 6, base_url: str = ARXIV_API, mode: str = "auto", *, authorize=None
) -> list[dict[str, Any]]:
    if mode == "web":
        endpoint = ARXIV_WEB if base_url == ARXIV_API else base_url
        return arxiv_web(query, limit=limit, base_url=endpoint, authorize=authorize)
    if mode not in {"api", "auto"}:
        raise ValueError(f"Unknown arXiv mode: {mode}")
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for words in _arxiv_queries(query):
        terms = " AND ".join(f"all:{w}" for w in words)
        params = urllib.parse.urlencode({"search_query": terms, "max_results": limit})
        try:
            data = _get(base_url + "?" + params, authorize=authorize)
        except (PermissionError, SearchAccountError):
            raise
        except (OSError, HTTPException):
            if mode == "api":
                raise
            return arxiv_web(query, limit=limit, authorize=authorize)
        entries = ET.fromstring(data).findall("a:entry", ns)
        if entries:
            break
    else:
        return []
    items = []
    for entry in entries[:limit]:
        link = entry.findtext("a:id", "", ns)
        items.append(
            {
                "source": "arxiv",
                "title": " ".join(entry.findtext("a:title", "", ns).split()),
                "abstract": " ".join(entry.findtext("a:summary", "", ns).split()),
                "year": entry.findtext("a:published", "", ns)[:4],
                "url": link,
                "pdf_url": link.replace("/abs/", "/pdf/"),
            }
        )
    return items


class _ArxivResults(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.item = None
        self.field = ""
        self.span_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "li" and "arxiv-result" in classes:
            self.item = {"source": "arxiv", "title": "", "year": "", "categories": []}
        if self.item is None:
            return
        if tag == "p":
            self.field = next((k for k in ("list-title", "title", "is-size-7") if k in classes), "")
            self.parts = []
        elif tag == "a" and self.field == "list-title":
            match = re.search(r"/abs/([^?#]+)", attrs.get("href") or "")
            if match:
                arxiv_id = re.sub(r"v\d+$", "", match[1].rstrip("/"))
                self.item["url"] = f"https://arxiv.org/abs/{arxiv_id}"
                self.item["pdf_url"] = f"https://arxiv.org/pdf/{arxiv_id}"
        elif self.span_depth and tag in {"a", "button"}:
            self.parts.append(" ")
        elif tag == "span":
            if "tag" in classes and attrs.get("data-tooltip"):
                self.item["categories"].append(attrs["data-tooltip"])
            if self.span_depth:
                self.span_depth += 1
            elif "abstract-full" in classes or "abstract-short" in classes:
                self.field = "abstract-full" if "abstract-full" in classes else "abstract-short"
                self.parts = []
                self.span_depth = 1

    def handle_data(self, data):
        if self.field:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.item is None:
            return
        if tag == "span" and self.span_depth:
            self.span_depth -= 1
            if not self.span_depth:
                text = " ".join("".join(self.parts).split())
                self.item[self.field] = re.sub(r"\s*[△▽]?\s*\b(?:Less|More)$", "", text).strip()
                self.field = ""
        elif tag == "p":
            if self.field == "title":
                self.item["title"] = " ".join("".join(self.parts).split())
            elif self.field == "is-size-7":
                submitted = re.search(r"\bSubmitted\b.*?\b(\d{4})\b", "".join(self.parts), re.DOTALL)
                if submitted:
                    self.item["year"] = submitted[1]
            self.field = ""
        elif tag == "li":
            short = self.item.pop("abstract-short", "")
            self.item["abstract"] = self.item.pop("abstract-full", "") or short
            if self.item.get("url"):
                self.items.append(self.item)
            self.item = None
            self.field = ""


def _fetch_arxiv_abs_meta(arxiv_id: str, *, authorize=None) -> dict[str, str]:
    fields = {
        "citation_title": "title",
        "citation_abstract": "abstract",
        "citation_date": "year",
        "citation_doi": "doi",
    }
    meta = {}

    class CitationParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag == "meta":
                attrs = dict(attrs)
                key = fields.get(attrs.get("name"))
                if key and attrs.get("content"):
                    value = " ".join(attrs["content"].split())
                    meta[key] = value[:4] if key == "year" else value

    data = _get(f"https://arxiv.org/abs/{arxiv_id}", authorize=authorize, headers=WEB_HEADERS)
    parser = CitationParser()
    parser.feed(data.decode("utf-8", "replace"))
    parser.close()
    return meta


def arxiv_web(
    query: str, limit: int = 6, base_url: str = ARXIV_WEB, *, fetch_missing_abs: bool = True, authorize=None
) -> list[dict[str, Any]]:
    for words in _arxiv_queries(query):
        params = urllib.parse.urlencode({"query": " ".join(words), "searchtype": "all", "size": "50"})
        data = _get(base_url + "?" + params, authorize=authorize, headers=WEB_HEADERS)
        parser = _ArxivResults()
        parser.feed(data.decode("utf-8", "replace"))
        parser.close()
        if parser.items:
            break
    else:
        return []
    items = parser.items[:limit]
    for item in items:
        if fetch_missing_abs and not item["abstract"]:
            arxiv_id = item["url"].split("/abs/")[1]
            try:
                meta = _fetch_arxiv_abs_meta(arxiv_id, authorize=authorize)
            except PermissionError:
                raise
            except (OSError, HTTPException):
                continue
            item.update({key: value for key, value in meta.items() if not item.get(key)})
    return items


def _parse_alphaxiv_markdown(text: str) -> list[dict[str, Any]]:
    """Parse numbered Markdown paper entries returned by alphaXiv discover_papers."""
    pattern = re.compile(
        r"(?:^|\n)\s*\d+\.\s+\[ID=([^\]]+)\]\s+\*\*(.+?)\*\*\s+\((https?://[^)\s]+)\)(.*?)(?=(?:\n\s*\d+\.\s+\[ID=)|\Z)",
        re.DOTALL,
    )
    items = []
    for match in pattern.finditer(text):
        paper_id = match[1].strip()
        title = " ".join(match[2].split())
        raw_url = match[3].split("?", 1)[0]
        tail = match[4]
        year_match = re.search(r"\bPublished\s+(\d{4})\b", tail)
        year = year_match[1] if year_match else ""
        abstract = ""
        if ":" in tail:
            abstract = " ".join(tail.split(":", 1)[1].split())
        is_arxiv = bool(re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?", paper_id))
        clean_id = re.sub(r"v\d+$", "", paper_id) if is_arxiv else paper_id
        url = f"https://arxiv.org/abs/{clean_id}" if is_arxiv else raw_url
        pdf_url = f"https://arxiv.org/pdf/{clean_id}" if is_arxiv else ""
        items.append(
            {
                "source": "alphaxiv",
                "title": title,
                "abstract": abstract,
                "year": year,
                "url": url,
                "pdf_url": pdf_url,
            }
        )
    return items


def alphaxiv(
    query: str,
    limit: int = 6,
    base_url: str = "https://api.alphaxiv.org/mcp/v1",
    api_key_env: str = "ALPHAXIV_API_KEY",
    tool: str = "discover_papers",
    difficulty: int = 3,
    *,
    authorize=None,
) -> list[dict[str, Any]]:
    api_key = os.environ.get(api_key_env, "").strip()
    if not api_key:
        raise RuntimeError(f"alphaXiv API key missing in env {api_key_env}")
    keywords = _arxiv_keywords(query) or [w for w in query.split() if w][:4] or [query.strip()]
    arguments: dict[str, Any] = (
        {"keywords": keywords, "question": query, "difficulty": max(1, min(10, int(difficulty)))}
        if tool == "discover_papers"
        else {"query": query, "limit": limit}
    )
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }
    request = urllib.request.Request(
        base_url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": WEB_HEADERS["User-Agent"],
        },
    )
    (authorize or _authorize)("http_post")
    try:
        with _urlopen(request, timeout=60) as response:
            body = response.read().decode("utf-8", "replace").strip()
    except OSError as error:
        _check_account(error)
        raise

    if body.startswith("{"):
        message = json.loads(body)
    else:
        for line in body.splitlines():
            if line.startswith("data:") and line[5:].lstrip().startswith("{"):
                message = json.loads(line[5:])
                if "result" in message or "error" in message:
                    break
        else:
            raise ValueError("Missing alphaXiv MCP response")
    result = message.get("result") or {}
    if message.get("error") or result.get("isError"):
        if account_failure(body=message):
            raise SearchAccountError("alphaXiv account unavailable")
        raise RuntimeError("alphaXiv MCP tool call failed")

    def records(value):
        if isinstance(value, dict):
            value = value.get("papers") or value.get("results") or value.get("items")
        return value if isinstance(value, list) else []

    papers = records(result.get("structuredContent"))
    markdown_items: list[dict[str, Any]] = []
    if not papers:
        for part in result.get("content") or []:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                raw_text = part["text"]
                try:
                    parsed = records(json.loads(raw_text))
                    if parsed:
                        papers.extend(parsed)
                        continue
                except json.JSONDecodeError:
                    pass
                markdown_items.extend(_parse_alphaxiv_markdown(raw_text))
    if not papers and markdown_items:
        return markdown_items[:limit]
    items = []
    for paper in papers:
        if len(items) >= limit:
            break
        if not isinstance(paper, dict) or not isinstance(paper.get("title"), str):
            continue
        arxiv_id = paper.get("arxiv_id")
        items.append(
            {
                "source": "alphaxiv",
                "title": paper["title"],
                "abstract": str(paper.get("abstract") or paper.get("summary") or ""),
                "year": str(paper.get("year") or paper.get("published") or "")[:4],
                "url": paper.get("url") or (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else ""),
                "pdf_url": paper.get("pdf_url") or (f"https://arxiv.org/pdf/{arxiv_id}" if arxiv_id else ""),
            }
        )
    return items


def openalex(
    query: str, limit: int = 6, base_url: str = "https://api.openalex.org/works", *, authorize=None
) -> list[dict[str, Any]]:
    params = {"search": query, "per-page": limit, "mailto": "research-tooling@localhost"}  # polite pool
    data = json.loads(_get(base_url + "?" + urllib.parse.urlencode(params), authorize=authorize))
    items = []
    for work in data.get("results", []):
        inverted = work.get("abstract_inverted_index") or {}
        words = sorted(((pos, word) for word, positions in inverted.items() for pos in positions))
        location = work.get("best_oa_location") or {}
        items.append(
            {
                "source": "openalex",
                "title": work.get("display_name") or "",
                "abstract": " ".join(w for _, w in words),
                "year": str(work.get("publication_year") or ""),
                "url": work.get("doi") or work.get("id"),
                "pdf_url": location.get("pdf_url") or "",
            }
        )
    return items


def crossref(
    query: str, limit: int = 5, base_url: str = "https://api.crossref.org/works", *, authorize=None
) -> list[dict[str, Any]]:
    data = json.loads(
        _get(base_url + "?" + urllib.parse.urlencode({"query": query, "rows": limit}), authorize=authorize)
    )
    items = []
    for item in data["message"]["items"]:
        abstract = re.sub(r"<[^>]+>", " ", item.get("abstract", ""))
        items.append(
            {
                "source": "crossref",
                "title": (item.get("title") or [""])[0],
                "abstract": " ".join(abstract.split()),
                "year": str((item.get("issued", {}).get("date-parts") or [[""]])[0][0]),
                "url": "https://doi.org/" + item["DOI"],
                "pdf_url": "",
            }
        )
    return items


def web(query: str, limit: int = 5, attempts: int = 3, *, authorize=None) -> list[dict[str, Any]]:
    """Scraping-based metasearch; unstable by nature, so retried and treated as supplementary."""
    from ddgs import DDGS

    for attempt in range(attempts):
        (authorize or _authorize)('web_search')
        try:
            results = DDGS(timeout=20).text(query, max_results=limit)
            return [
                {
                    "source": "web",
                    "title": r.get("title", ""),
                    "abstract": r.get("body", ""),
                    "year": "",
                    "url": r.get("href", ""),
                    "pdf_url": "",
                }
                for r in results
            ]
        except Exception as error:
            _check_account(error)
            if attempt == attempts - 1:
                raise
            time.sleep(2 * (attempt + 1))


def json_api(
    query: str, limit: int = 6, *, url: str, items: str, fields: dict[str, str], source: str, authorize=None
) -> list[dict[str, Any]]:
    """Search a configured JSON API using its URL template and dotted field mappings."""

    def pick(record: Any, path: str) -> Any:
        return (
            functools.reduce(lambda v, k: v.get(k) if isinstance(v, dict) else None, path.split("."), record)
            if path
            else record
        )

    data = json.loads(_get(url.format(query=urllib.parse.quote(query), limit=limit), authorize=authorize))
    if isinstance(data, dict) and data.get('error') and account_failure(body=data):
        raise SearchAccountError('检索服务账户不可用：' + json.dumps(data, ensure_ascii=False)[:1000])
    records = pick(data, items) or []
    return [
        {
            "source": source,
            **{
                k: str(pick(r, fields[k]) or "") if k in fields else ""
                for k in ("title", "abstract", "year", "url", "pdf_url")
            },
        }
        for r in records[:limit]
    ]


def _is_valid_pdf(data: bytes) -> bool:
    return len(data) >= 100 and b"%PDF" in data[:1024] and b"startxref" in data and b"%%EOF" in data[-2048:]


class Library:
    """Search, fetch and cache sources for one run."""

    def __init__(self, cache: Path, sources: dict[str, Any] | None = None, *, authorize=None) -> None:
        self.cache = cache
        self.cache.mkdir(parents=True, exist_ok=True)
        self.log: list[dict[str, Any]] = []
        self.sources = sources or load_sources()
        if authorize is None:
            from mars.tools import ACTIVE, Registry

            root = next((p for p in cache.parents if (p / '.mars/project.yaml').is_file()), None)
            run_dir = next((p for p in cache.parents if (p / 'contract.yaml').is_file()), None)
            registry = ACTIVE.get()
            if root and (registry is None or registry.scope.root != root):
                registry = Registry(root, params={'run_id': run_dir.name} if run_dir else None)
            authorize = registry.require_external if registry else None
        self.authorize = authorize or (lambda operation: None)

    def engines(self) -> list[tuple[str, bool, Any]]:
        """(name, is_web, search function) for every enabled engine in the source registry."""
        builtin = {
            "arxiv": arxiv,
            "arxiv_web": arxiv_web,
            "alphaxiv": alphaxiv,
            "openalex": openalex,
            "crossref": crossref,
            "web": web,
        }
        found = []
        for name, spec in self.sources["engines"].items():
            spec = spec or {}
            kind = spec.get("kind", name)
            if not spec.get("enabled", kind != "alphaxiv"):
                continue
            if kind == "json":
                fn = functools.partial(
                    json_api, url=spec["url"], items=spec.get("items", ""), fields=spec["fields"], source=name
                )
            else:
                options = {"arxiv": ("mode",), "alphaxiv": ("api_key_env", "tool", "difficulty")}.get(kind, ())
                kwargs = {key: spec[key] for key in ("base_url", *options) if spec.get(key)}
                fn = functools.partial(builtin[kind], **kwargs)
            found.append((name, kind == "web", functools.partial(fn, authorize=self.authorize)))
        return found

    def search(
        self, paper_queries: list[str], web_queries: list[str], *, per_query: int | None = None
    ) -> list[dict[str, Any]]:
        self.authorize('search_papers')
        failures = {}

        def run(name: str, fn: Any, query: str) -> list[dict[str, Any]]:
            from mars.activity import Action, current

            path = next((p for p in self.cache.parents if (p / 'contract.yaml').is_file()), current())
            activity = Action(
                path,
                {'zh': f'在 {name} 检索 {query}', 'en': f'Searching {name} for {query}'},
                inputs={'query': query, 'engine': name},
                tag='step1.sources',
            )
            try:
                self.authorize(name)
                found = fn(query, limit=min(per_query, 100)) if per_query else fn(query)
                activity.finish(found)
                failures[name] = 0
                self.log.append({"engine": name, "query": query, "hits": len(found)})
                return [{**item, "query": query} for item in found]
            except PermissionError:
                activity.finish(error='外部调研已关闭')
                raise
            except Exception as error:  # noqa: BLE001 - one engine failing must not stop research
                activity.finish(error=str(error))
                account = isinstance(error, SearchAccountError)
                failures[name] = (
                    int(self.sources.get('max_failed_queries', 1)) if account else failures.get(name, 0) + 1
                )
                code = getattr(error, 'code', None)
                self.log.append(
                    {
                        "engine": name,
                        "query": query,
                        "error": f"{type(error).__name__}: {error}"[:300],
                        'cause': 'account_error'
                        if account
                        else 'rate_limit'
                        if code == 429
                        else 'unreachable'
                        if code is None
                        else 'http_error',
                    }
                )
                return []

        def engine_queue(
            engine: tuple[str, bool, Any],
        ) -> list[dict[str, Any]]:  # one engine at a time, politely spaced
            name, is_web, fn = engine
            found = []
            for query in web_queries if is_web else paper_queries:
                if failures.get(name, 0) >= int(self.sources.get('max_failed_queries', 1)):
                    self.log.append(
                        {'engine': name, 'query': query, 'skipped': True, 'reason': '该引擎连续失败，本次检索停用'}
                    )
                    continue
                found += run(name, fn, query)
                if failures.get(name, 0) < int(self.sources.get('max_failed_queries', 1)):
                    time.sleep(1.0)
            return found

        engines = self.engines()
        with ThreadPoolExecutor(max_workers=max(1, len(engines))) as pool:
            results = [item for batch in pool.map(engine_queue, engines) for item in batch]
        unique: dict[str, dict[str, Any]] = {}
        for item in results:
            key = _norm_title(item["title"])
            if key and (key not in unique or len(item.get("abstract", "")) > len(unique[key].get("abstract", ""))):
                unique[key] = item
        items = list(unique.values())
        for index, item in enumerate(items):
            item["id"] = f"S{index:03d}"
        return items

    def fetch(self, item: dict[str, Any], *, require_full_text: bool = False) -> str:
        """Full text when reachable (arXiv/OA PDF or web page); otherwise the abstract only."""
        self.authorize('read_pdf')
        url = item.get("pdf_url") or item.get("url") or ""
        key = hashlib.sha256(url.encode()).hexdigest()[:16]
        cached = self.cache / f"{key}.txt"
        fulltext_marker = cached.with_suffix(".fulltext")
        if cached.exists():
            text = cached.read_text(encoding="utf-8")
            item["full_text"] = len(text) > len(item.get("title", "")) + len(item.get("abstract", "")) + 200
            if require_full_text:
                item["full_text"] = fulltext_marker.is_file()
            if item["full_text"] or not require_full_text:
                return text
        text = ""
        try:
            item["pdf_url"] = item.get("pdf_url") or self.fulltext_url(item)
            if item.get("pdf_url"):
                headers = WEB_HEADERS if "arxiv.org" in item["pdf_url"] else HEADERS
                data = _get(item["pdf_url"], timeout=60, authorize=self.authorize, headers=headers)
                if not _is_valid_pdf(data):
                    raise ValueError(f"invalid PDF response ({len(data)} bytes)")
                import fitz  # PyMuPDF

                with fitz.open(stream=data, filetype="pdf") as doc:
                    text = "\n".join(page.get_text() for page in doc)
            elif item.get("source") == "web" and url:
                import trafilatura

                text = (
                    trafilatura.extract(_get(url, timeout=30, authorize=self.authorize).decode("utf-8", "replace"))
                    or ""
                )
        except PermissionError:
            raise
        except Exception as error:  # noqa: BLE001 - unreachable full text falls back to the abstract
            self.log.append({"fetch": url, "error": f"{type(error).__name__}: {error}"[:300]})
        if len(text) < 500:
            text = f"{item.get('title', '')}\n\n{item.get('abstract', '')}"
            item["full_text"] = False
        else:
            item["full_text"] = True
        cached.write_text(text, encoding="utf-8")
        if item["full_text"]:
            fulltext_marker.touch()
        return text

    def fulltext_url(self, item: dict[str, Any]) -> str:
        """Resolve a DOI to a configured subscription PDF URL using the landing URL's regex groups."""
        self.authorize('fulltext_resolve')
        doi = re.search(r"10\.\d{4,9}/[^\s?#]+", item.get("url") or "")
        for rule in self.sources.get("fulltext") or []:
            if doi and doi.group(0).lower().startswith(rule["doi_prefix"].lower()):
                request = urllib.request.Request(rule["resolve"].format(doi=doi.group(0)), headers=HEADERS)
                self.authorize('fulltext_resolve')
                with _urlopen(request, timeout=30) as response:
                    found = re.search(rule["match"], response.url)
                if found:
                    return rule["pdf_url"].format(*found.groups(), doi=doi.group(0))
        return ""


LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


def _normalize(text: str) -> str:
    """PDF-robust form: NFKC, ligatures expanded, hyphenated line breaks joined, only lowercase letters/digits kept."""
    import unicodedata

    text = unicodedata.normalize("NFKC", text)
    for key, value in LIGATURES.items():
        text = text.replace(key, value)
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text.lower())


def quote_found(quote: str, text: str, coverage: float = 0.9) -> bool:
    """Require a contiguous normalized verbatim match, allowing PDF extraction loss up to 1-coverage."""
    from difflib import SequenceMatcher

    q, t = _normalize(quote), _normalize(text)
    if len(q) < 25:
        return False
    if q in t:
        return True
    match = SequenceMatcher(None, q, t, autojunk=False).find_longest_match(0, len(q), 0, len(t))
    return match.size >= coverage * len(q)
