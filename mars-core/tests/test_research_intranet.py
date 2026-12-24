"""Offline protocol tests for corporate proxies and literature sources."""

import json
import ssl
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import fitz
import pytest
from mars import research

RESULT = """
<li class="arxiv-result">
  <p class="list-title is-inline-block"><a href="/abs/2403.01234v2">arXiv:2403.01234v2</a>
    <a href="/pdf/2403.01234">pdf</a></p>
  <span class="tag is-small" data-tooltip="Signal Processing">eess.SP</span>
  <p class="title is-5">Multi<span class="search-hit">modal</span> &amp; robust models</p>
  <p class="abstract">
    <span class="abstract-short has-text-grey">Short text<button>More</button></span>
    <span class="abstract-full has-text-grey">
      We use <span class="search-hit">neural <span>networks</span></span>
      for <span class="search-hit">signal</span> recovery. <a><span>△ Less</span></a>
    </span>
  </p>
  <p class="is-size-7"><span>Submitted</span> 7 March 2024; revised 2025</p>
</li>
"""
META = b"""
<meta content="Full &amp; complete" name="citation_title">
<meta name="citation_abstract" content="More   details.">
<meta name="citation_date" content="2023/10/12"/>
<meta name="citation_doi" content="10.1234/example">
"""


@pytest.mark.parametrize(
    "mars,node,bypass",
    [
        ("", "", False),
        ("false", "1", False),
        ("1", "", True),
        (" True ", "", True),
        ("YES", "", True),
        ("", " 0 ", True),
    ],
)
def test_get_tls_is_opt_in(monkeypatch, mars, node, bypass):
    monkeypatch.setenv("MARS_SSL_NO_VERIFY", mars)
    monkeypatch.setenv("NODE_TLS_REJECT_UNAUTHORIZED", node)
    opener = Mock(return_value=BytesIO(b"ok"))
    monkeypatch.setattr(research.urllib.request, "urlopen", opener)
    authorize = Mock()
    headers = research.WEB_HEADERS if bypass else None
    assert research._get("https://example.invalid", headers=headers, authorize=authorize) == b"ok"
    authorize.assert_called_once_with("http_get")
    request = opener.call_args.args[0]
    assert request.get_header("User-agent") == (headers or research.HEADERS)["User-Agent"]
    if bypass:
        assert opener.call_args.kwargs["context"].verify_mode == ssl.CERT_NONE
    else:
        assert "context" not in opener.call_args.kwargs


def test_keywords_keep_technical_words_and_skip_empty_queries(monkeypatch):
    assert research._arxiv_keywords("The AI neural network and model for time-series using extra") == [
        "neural",
        "network",
        "model",
        "time-series",
    ]
    assert research._arxiv_keywords("from graph to signal") == ["graph", "signal"]
    get = Mock()
    monkeypatch.setattr(research, "_get", get)
    assert research.arxiv("the and AI") == research.arxiv_web("the and AI") == []
    get.assert_not_called()


@pytest.mark.parametrize("mode", ["api", "web"])
@pytest.mark.parametrize("hits_after", [0, 1, 2, None])
def test_query_relaxation_only_on_zero_hits(monkeypatch, mode, hits_after):
    searches = []

    def get(url, **kwargs):
        params = parse_qs(urlsplit(url).query)
        hit = len(searches) == hits_after
        if mode == "web":
            assert params["searchtype"] == ["all"] and params["size"] == ["50"]
            searches.append(params["query"][0])
            return RESULT.encode() if hit else b"<ol></ol>"
        assert params["max_results"] == ["1"]
        searches.append(params["search_query"][0])
        entry = "<entry><title>Graph</title><id>https://arxiv.org/abs/1234.56789</id></entry>" if hit else ""
        return f'<feed xmlns="http://www.w3.org/2005/Atom">{entry}</feed>'.encode()

    monkeypatch.setattr(research, "_get", get)
    items = research.arxiv("graph and signal recovery algorithms extra", limit=1, mode=mode)
    assert len(items) == int(hits_after is not None)
    words = ["graph", "signal", "recovery", "algorithms"]
    expected = [
        " ".join(words[:n]) if mode == "web" else " AND ".join("all:" + w for w in words[:n]) for n in (4, 3, 2)
    ]
    assert searches == expected[: 3 if hits_after is None else hits_after + 1]


def test_nested_spans_categories_and_limit(monkeypatch):
    short = RESULT.replace("abstract-full", "hidden").replace("2403.01234", "hep-th/9901001")
    get = Mock(return_value=(RESULT + short + RESULT).encode())
    monkeypatch.setattr(research, "_get", get)
    first, second = research.arxiv_web("signal recovery", limit=2)
    assert first == {
        "title": "Multimodal & robust models",
        "abstract": "We use neural networks for signal recovery.",
        "year": "2024",
        "source": "arxiv",
        "categories": ["Signal Processing"],
        "url": "https://arxiv.org/abs/2403.01234",
        "pdf_url": "https://arxiv.org/pdf/2403.01234",
    }
    assert second["abstract"] == "Short text"
    assert second["url"].endswith("/abs/hep-th/9901001")
    assert get.call_args.kwargs["headers"]["User-Agent"].startswith("Mozilla/5.0")
    assert get.call_args.kwargs["headers"]["Accept-Language"] == "en-US,en;q=0.9"


def test_citation_meta_and_missing_abstract(monkeypatch):
    page = RESULT.replace("abstract-", "unused-").encode()
    get = Mock(side_effect=[META, page, META, page])
    monkeypatch.setattr(research, "_get", get)
    authorize = Mock()
    meta = research._fetch_arxiv_abs_meta("2403.01234", authorize=authorize)
    assert meta == {"title": "Full & complete", "abstract": "More details.", "year": "2023", "doi": "10.1234/example"}
    item = research.arxiv_web("signal", authorize=authorize)[0]
    assert item["abstract"] == meta["abstract"] and item["doi"] == meta["doi"]
    assert item["year"] == "2024"
    assert get.call_args.args == (item["url"],)
    assert get.call_args.kwargs == {"headers": research.WEB_HEADERS, "authorize": authorize}
    assert research.arxiv_web("signal", fetch_missing_abs=False)[0]["abstract"] == ""
    assert get.call_count == 4


@pytest.mark.parametrize(
    "error", [HTTPError("https://example.invalid", 403, "blocked", {}, None), URLError("blocked"), TimeoutError()]
)
def test_auto_switches_to_web_on_network_errors(monkeypatch, error):
    get = Mock(side_effect=[error, RESULT.encode()])
    monkeypatch.setattr(research, "_get", get)
    authorize = Mock()
    assert research.arxiv("signal recovery", authorize=authorize)[0]["year"] == "2024"
    assert [urlsplit(call.args[0]).hostname for call in get.call_args_list] == ["export.arxiv.org", "arxiv.org"]
    assert all(call.kwargs["authorize"] is authorize for call in get.call_args_list)


@pytest.mark.parametrize(
    "mode,error", [("auto", PermissionError()), ("auto", research.SearchAccountError()), ("api", URLError("blocked"))]
)
def test_no_fallback_for_policy_account_or_api_only(monkeypatch, mode, error):
    get = Mock(side_effect=error)
    monkeypatch.setattr(research, "_get", get)
    with pytest.raises(type(error)):
        research.arxiv("graph search", mode=mode)
    get.assert_called_once()


def test_engine_configuration_skips_api(monkeypatch, tmp_path):
    get = Mock(return_value=RESULT.encode())
    monkeypatch.setattr(research, "_get", get)
    engines = {"arxiv": {"mode": "web"}, "arxiv_web": {"base_url": "https://mirror.invalid/search/"}}
    for _, is_web, search in research.Library(tmp_path, {"engines": engines}, authorize=Mock()).engines():
        assert not is_web
        assert search("signal")
    assert [call.args[0].split("?")[0] for call in get.call_args_list] == [
        "https://arxiv.org/search/",
        "https://mirror.invalid/search/",
    ]


def test_pdf_integrity_and_marker_boundaries():
    with fitz.open() as doc:
        doc.new_page()
        data = doc.tobytes()
    assert research._is_valid_pdf(data)
    assert not research._is_valid_pdf(b"<html>Proxy blocked</html>" * 10)
    assert not research._is_valid_pdf(b"%PDF startxref %%EOF")
    assert not research._is_valid_pdf(b" " * 1024 + data)
    assert not research._is_valid_pdf(data.replace(b"startxref", b""))
    assert not research._is_valid_pdf(data + b" " * 2048)


@pytest.mark.parametrize("host,headers", [("arxiv.org", research.WEB_HEADERS), ("example.invalid", research.HEADERS)])
def test_blocked_pdf_logs_and_caches_only_abstract(monkeypatch, tmp_path, host, headers):
    data = b"<html>Access denied</html>" * 10
    get = Mock(return_value=data)
    monkeypatch.setattr(research, "_get", get)
    monkeypatch.setattr(fitz, "open", Mock())
    library = research.Library(tmp_path, research.DEFAULT_SOURCES, authorize=Mock())
    url = f"https://{host}/pdf/2403.01234"
    item = {"title": "Title", "abstract": "Abstract", "pdf_url": url}
    assert library.fetch(item) == "Title\n\nAbstract"
    assert item["full_text"] is False
    assert library.log == [{"fetch": url, "error": f"ValueError: invalid PDF response ({len(data)} bytes)"}]
    get.assert_called_once_with(url, timeout=60, authorize=library.authorize, headers=headers)
    fitz.open.assert_not_called()
    assert not list(tmp_path.glob("*.fulltext"))
    assert next(tmp_path.glob("*.txt")).read_text(encoding="utf-8") == "Title\n\nAbstract"


def test_alpha_requires_explicit_config_and_key(monkeypatch, tmp_path):
    assert set(research.DEFAULT_SOURCES["engines"]) == {"arxiv", "openalex", "crossref", "web"}
    sources = {"engines": {"alphaxiv": {}, "other": {"kind": "alphaxiv", "enabled": False}}}
    assert research.Library(tmp_path, sources, authorize=Mock()).engines() == []
    monkeypatch.setenv("ALPHAXIV_API_KEY", " ")
    with pytest.raises(RuntimeError, match="alphaXiv API key missing in env ALPHAXIV_API_KEY"):
        research.alphaxiv("query")


@pytest.mark.parametrize("sse", [False, True])
@pytest.mark.parametrize("key", ["papers", "items", "results", None])
def test_alpha_mcp_protocol_and_registry(monkeypatch, tmp_path, sse, key):
    papers = [
        None,
        {"title": "Paper", "summary": "Text", "published": "2025-01-01", "arxiv_id": "2501.01234"},
        {"title": "Other", "abstract": "Details", "year": 2024, "url": "https://example.invalid", "pdf_url": "pdf"},
        {"title": "Extra"},
    ]
    payload = {key: papers} if key else papers
    result = (
        {"content": [{"text": "preface"}, {"type": "text", "text": json.dumps(payload)}]}
        if sse
        else {"structuredContent": payload}
    )
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result})
    if sse:
        body = 'event: message\ndata: {"method":"notifications/progress"}\n\ndata: ' + body + "\n\ndata: [DONE]\n"
    opener = Mock(return_value=BytesIO(body.encode()))
    monkeypatch.setattr(research.urllib.request, "urlopen", opener)
    monkeypatch.setenv("TEST_ALPHA_KEY", " test-key ")
    authorize = Mock()
    spec = {
        "enabled": True,
        "api_key_env": "TEST_ALPHA_KEY",
        "tool": "search",
        "base_url": "https://example.invalid/mcp",
    }
    library = research.Library(tmp_path, {"engines": {"alphaxiv": spec}}, authorize=authorize)
    name, is_web, search = library.engines()[0]
    assert name == "alphaxiv" and not is_web
    first, second = search("the original query", limit=2)
    authorize.assert_called_once_with("http_post")
    request = opener.call_args.args[0]
    assert request.get_method() == "POST" and request.full_url == spec["base_url"]
    assert request.get_header("Authorization") == "Bearer test-key"
    assert request.get_header("Accept") == "application/json, text/event-stream"
    assert request.get_header("Content-type") == "application/json"
    assert request.get_header("User-agent") == research.WEB_HEADERS["User-Agent"]
    assert json.loads(request.data) == {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "search", "arguments": {"query": "the original query", "limit": 2}},
    }
    assert first == {
        "source": "alphaxiv",
        "title": "Paper",
        "abstract": "Text",
        "year": "2025",
        "url": "https://arxiv.org/abs/2501.01234",
        "pdf_url": "https://arxiv.org/pdf/2501.01234",
    }
    assert second == {**papers[2], "source": "alphaxiv", "year": "2024"}


def test_alpha_discover_papers_markdown_sse(monkeypatch):
    md = (
        "1. [ID=2509.19382] **Neural Network Framework for PIM** "
        "(https://www.alphaxiv.org/abs/2509.19382?utm_source=alphaxiv-mcp). "
        "Published 2025-09-21 by Lab · 2 votes: First paper abstract.\n"
        "2. [ID=2407.21135v2] **External PIM Modelling** "
        "(https://www.alphaxiv.org/abs/2407.21135v2). "
        "Published 2024-07-30 · 5 votes: Second paper abstract."
    )
    body = "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": md}]}})
    opener = Mock(return_value=BytesIO(body.encode()))
    monkeypatch.setattr(research.urllib.request, "urlopen", opener)
    monkeypatch.setenv("ALPHAXIV_API_KEY", "test-key")
    items = research.alphaxiv("passive intermodulation cancellation MIMO", limit=2, authorize=Mock())
    req = opener.call_args.args[0]
    sent = json.loads(req.data)
    assert sent["params"]["name"] == "discover_papers"
    assert sent["params"]["arguments"]["keywords"] == ["passive", "intermodulation", "cancellation", "MIMO"]
    assert items == [
        {
            "source": "alphaxiv",
            "title": "Neural Network Framework for PIM",
            "abstract": "First paper abstract.",
            "year": "2025",
            "url": "https://arxiv.org/abs/2509.19382",
            "pdf_url": "https://arxiv.org/pdf/2509.19382",
        },
        {
            "source": "alphaxiv",
            "title": "External PIM Modelling",
            "abstract": "Second paper abstract.",
            "year": "2024",
            "url": "https://arxiv.org/abs/2407.21135",
            "pdf_url": "https://arxiv.org/pdf/2407.21135",
        },
    ]
