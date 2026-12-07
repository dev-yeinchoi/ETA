"""판정 모델 호출. 공급자는 LLM_PROVIDER(gemini | claude | openai)로 고른다.

모든 호출은 JSON 하나를 돌려준다. 가능한 곳에서는 temperature 0으로 부른다.
공급자마다 '정해진 형식으로 답하기' 방식이 달라서, 스키마를 감싸는 방법만 다르고 프롬프트는 같다.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Optional, Protocol

from pydantic import TypeAdapter

DEFAULT_MODELS = {
    "gemini": "gemini-3.5-flash",
    "claude": "claude-opus-5-5",
    "openai": "gpt-6.2-astra",
}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
MODEL_ENV = {"gemini": "GEMINI_MODEL", "claude": "CLAUDE_MODEL", "openai": "OPENAI_MODEL"}
DEFAULT_MODEL = DEFAULT_MODELS["gemini"]   # 하위 호환
MAX_TOKENS = 4096


class JSONModel(Protocol):
    model: str

    def json(self, prompt: str, schema: Any = None) -> Any: ...


def _wrapped_schema(schema: Any) -> tuple[dict, bool]:
    """Claude 도구 입력과 OpenAI json_schema는 최상위가 object여야 한다. 아니면 {"result": ...}로 감싼다."""
    if schema is None:
        return {"type": "object", "additionalProperties": True}, False
    js = TypeAdapter(schema).json_schema()
    if js.get("type") == "object":
        return js, False
    defs = js.pop("$defs", None)
    wrapped: dict = {"type": "object", "properties": {"result": js}, "required": ["result"]}
    if defs:
        wrapped["$defs"] = defs
    return wrapped, True


def _retry(fn, label: str):
    last: Exception | None = None
    for attempt in range(3):
        try:
            return fn()
        except Exception as e:  # 일시 오류(429/5xx)는 잠깐 기다렸다 다시 시도
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{label} 호출 실패: {last}")


class GeminiLLM:
    provider = "gemini"

    def __init__(self, api_key: str, model: Optional[str] = None):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model or DEFAULT_MODELS["gemini"]

    def json(self, prompt: str, schema: Any = None) -> Any:
        from google.genai import types

        cfg = types.GenerateContentConfig(temperature=0, response_mime_type="application/json", response_schema=schema)
        return _retry(lambda: json.loads(self.client.models.generate_content(
            model=self.model, contents=prompt, config=cfg).text), "Gemini")


class ClaudeLLM:
    provider = "claude"

    def __init__(self, api_key: str, model: Optional[str] = None):
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model or DEFAULT_MODELS["claude"]

    def json(self, prompt: str, schema: Any = None) -> Any:
        input_schema, wrapped = _wrapped_schema(schema)
        tool = {"name": "answer", "description": "정해진 형식으로 답을 낸다.", "input_schema": input_schema}

        def call():
            msg = self.client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, temperature=0, tools=[tool],
                tool_choice={"type": "tool", "name": "answer"},
                messages=[{"role": "user", "content": prompt}],
            )
            block = next(b for b in msg.content if getattr(b, "type", "") == "tool_use")
            data = block.input
            return data["result"] if wrapped else data

        return _retry(call, "Claude")


class OpenAILLM:
    provider = "openai"

    def __init__(self, api_key: str, model: Optional[str] = None):
        import openai

        self.client = openai.OpenAI(api_key=api_key)
        self.model = model or DEFAULT_MODELS["openai"]
        self._temperature_ok = True

    def json(self, prompt: str, schema: Any = None) -> Any:
        js, wrapped = _wrapped_schema(schema)
        fmt = {"type": "json_schema", "json_schema": {"name": "answer", "schema": js, "strict": False}}

        def call():
            kwargs: dict = dict(model=self.model, messages=[{"role": "user", "content": prompt}], response_format=fmt)
            if self._temperature_ok:
                kwargs["temperature"] = 0
            try:
                resp = self.client.chat.completions.create(**kwargs)
            except Exception as e:  # 추론 모델은 temperature를 받지 않는 경우가 있다
                if self._temperature_ok and "temperature" in str(e).lower():
                    self._temperature_ok = False
                    kwargs.pop("temperature")
                    resp = self.client.chat.completions.create(**kwargs)
                else:
                    raise
            data = json.loads(resp.choices[0].message.content)
            return data["result"] if wrapped else data

        return _retry(call, "OpenAI")


CLASSES = {"gemini": GeminiLLM, "claude": ClaudeLLM, "openai": OpenAILLM}


def provider_name() -> str:
    p = os.environ.get("LLM_PROVIDER", "gemini").strip().lower()
    return p if p in CLASSES else "gemini"


def available_providers() -> list[str]:
    return [p for p, env in KEY_ENV.items() if os.environ.get(env, "").strip()]


def get_llm(provider: Optional[str] = None):
    if os.environ.get("ETA_FAKE_LLM") == "1":  # 로컬 화면 확인용 가짜 모델 (키 없이)
        from tests.fake_llm import FakeLLM
        return FakeLLM()
    p = (provider or provider_name()).lower()
    if p not in CLASSES:
        return None
    key = os.environ.get(KEY_ENV[p], "").strip()
    if not key:
        return None
    model = os.environ.get(MODEL_ENV[p], "").strip() or DEFAULT_MODELS[p]
    return CLASSES[p](key, model)
