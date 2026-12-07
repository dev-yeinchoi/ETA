"""Gemini 호출. 모든 호출은 temperature 0, JSON 출력."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Optional, Protocol

DEFAULT_MODEL = "gemini-3.5-flash"


class JSONModel(Protocol):
    model: str

    def json(self, prompt: str, schema: Any = None) -> Any: ...


class GeminiLLM:
    def __init__(self, api_key: str, model: Optional[str] = None):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model or DEFAULT_MODEL

    def json(self, prompt: str, schema: Any = None) -> Any:
        from google.genai import types

        cfg = types.GenerateContentConfig(temperature=0, response_mime_type="application/json",
                                          response_schema=schema)
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=prompt, config=cfg)
                return json.loads(resp.text)
            except Exception as e:  # 일시 오류(429/503)는 잠깐 기다렸다 다시 시도
                last_err = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"Gemini 호출 실패: {last_err}")


def get_llm():
    if os.environ.get("ETA_FAKE_LLM") == "1":  # 로컬 화면 확인용 가짜 모델 (키 없이)
        from tests.fake_llm import FakeLLM
        return FakeLLM()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    return GeminiLLM(key, os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL)
