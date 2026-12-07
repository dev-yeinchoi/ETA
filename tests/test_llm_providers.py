"""공급자 선택과 응답 형식 맞추기 (네트워크 없이 가짜 클라이언트로)."""
import json
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from eta import llm as L
from eta.schema import LLMJudgment


class _Pick(BaseModel):
    openalex_id: str
    why: str


def test_wrapped_schema():
    js, wrapped = L._wrapped_schema(LLMJudgment)
    assert js["type"] == "object" and not wrapped
    js, wrapped = L._wrapped_schema(list[str])
    assert wrapped and js["properties"]["result"]["type"] == "array"
    js, wrapped = L._wrapped_schema(list[_Pick])
    assert wrapped and "$defs" in js and js["properties"]["result"]["items"]["$ref"].startswith("#/$defs/")


def test_get_llm_picks_provider_and_needs_key(monkeypatch):
    for env in list(L.KEY_ENV.values()) + ["LLM_PROVIDER", "ETA_FAKE_LLM"]:
        monkeypatch.delenv(env, raising=False)
    assert L.get_llm() is None
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    assert L.get_llm() is None                       # Claude 키 없음
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    m = L.get_llm()
    assert isinstance(m, L.ClaudeLLM) and m.model == L.DEFAULT_MODELS["claude"]
    monkeypatch.setenv("LLM_PROVIDER", "nonsense")
    assert L.provider_name() == "gemini"
    assert L.available_providers() == ["claude"]


def test_claude_unwraps_tool_input(monkeypatch):
    m = L.ClaudeLLM.__new__(L.ClaudeLLM)
    m.model = "claude-test"
    seen = {}

    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input={"result": ["a", "b"]})])

    m.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    assert m.json("q", list[str]) == ["a", "b"]
    assert seen["temperature"] == 0 and seen["tool_choice"]["name"] == "answer"


def test_openai_drops_temperature_when_rejected():
    m = L.OpenAILLM.__new__(L.OpenAILLM)
    m.model, m._temperature_ok = "gpt-test", True
    calls = []

    def create(**kw):
        calls.append(kw)
        if "temperature" in kw:
            raise ValueError("Unsupported parameter: 'temperature'")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"verdict": "x"})))])

    m.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    assert m.json("q", None) == {"verdict": "x"}
    assert "temperature" in calls[0] and "temperature" not in calls[1]
    assert m._temperature_ok is False
