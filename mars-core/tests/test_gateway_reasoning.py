"""Reasoning replay for coding clients that strip fields from assistant tool turns."""

from types import SimpleNamespace
from unittest.mock import Mock

import httpx
from mars.gateway import LocalGateway


def _assistant(*ids, **fields):
    return {
        "role": "assistant",
        "tool_calls": [{"id": key, "type": "function", "function": {"name": "Read", "arguments": "{}"}} for key in ids],
        **fields,
    }


def test_gateway_restores_all_stripped_turns_and_preserves_client_reasoning(tmp_path):
    replies = [
        _assistant("a", "b", reasoning_content="first plan"),
        _assistant("c", "d", reasoning="second plan"),
        {"role": "assistant", "content": "done"},
    ]
    chat = Mock(side_effect=[{"choices": [{"message": message}]} for message in replies])
    llm = SimpleNamespace(roles={"coder": {"model": "local"}}, deployment=Mock(), chat=chat)
    with (
        LocalGateway(llm, "coder", tmp_path) as gateway,
        httpx.Client(headers={"Authorization": "Bearer " + gateway.token}, trust_env=False) as client,
    ):
        url = gateway.endpoint + "/chat/completions"
        messages = [{"role": "user", "content": "Read the files"}]
        client.post(url, json={"messages": messages, "stream": True}).raise_for_status()
        messages.append(_assistant("b", "a"))
        messages.extend({"role": "tool", "tool_call_id": key, "content": key} for key in ("b", "a"))
        client.post(url, json={"messages": messages}).raise_for_status()
        assert chat.call_args.args[1][1]["reasoning_content"] == "first plan"

        messages.extend(
            [
                _assistant("c", reasoning_content=""),
                {"role": "tool", "tool_call_id": "c", "content": "C"},
                _assistant("d", reasoning_content="client plan"),
                {"role": "tool", "tool_call_id": "d", "content": "D"},
            ]
        )
        client.post(url, json={"messages": messages}).raise_for_status()
        sent = chat.call_args.args[1]
        assert [m["reasoning_content"] for m in sent if m["role"] == "assistant"] == [
            "first plan",
            "second plan",
            "client plan",
        ]
    assert "plan" not in (tmp_path / "gateway.log").read_text(encoding="utf-8")


def test_gateway_reasoning_cache_prefers_full_match_and_evicts_fifo(tmp_path, monkeypatch):
    monkeypatch.setattr("mars.gateway._REASONING_LIMIT", 3)
    gateway = LocalGateway(Mock(), "coder", tmp_path)
    gateway._remember_reasoning(_assistant("a", "b", reasoning_content="pair"))
    gateway._remember_reasoning(_assistant("a", reasoning_content="newer"))
    gateway._remember_reasoning(_assistant("c", reasoning_content="third"))
    original = _assistant("a", "b")
    messages = [original]
    gateway._restore_reasoning(messages)
    assert messages[0]["reasoning_content"] == "pair" and "reasoning_content" not in original

    gateway._remember_reasoning(_assistant("d", reasoning_content="fourth"))
    messages = [_assistant("b"), _assistant("a", "unknown"), _assistant("c"), _assistant("d")]
    gateway._restore_reasoning(messages)
    assert [m.get("reasoning_content") for m in messages] == [None, "newer", "third", "fourth"]


def test_gateway_reasoning_is_scoped_to_assistant_tool_calls_in_one_session(tmp_path):
    gateway = LocalGateway(Mock(), "coder", tmp_path)
    gateway._remember_reasoning(_assistant("a", reasoning_content="plan"))
    gateway._remember_reasoning(_assistant("a", reasoning_content=None))
    gateway._remember_reasoning(_assistant("", reasoning_content="missing ID"))
    request = [_assistant("a"), _assistant(""), _assistant("a", role="user"), _assistant()]
    LocalGateway(Mock(), "coder", tmp_path)._restore_reasoning(request)
    assert all("reasoning_content" not in m for m in request)
    gateway._restore_reasoning(request)
    assert [m.get("reasoning_content") for m in request] == ["plan", None, None, None]
