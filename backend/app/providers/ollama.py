"""Ollama 本地大模型（免费、本地推理）.

只要本机跑着 `ollama serve` 并有任意一个对话模型，就能把 Mock 分镜换成真分镜。
探不通就自动降级 mock，不静默假装成功。
"""
from __future__ import annotations

import json
import os
import re


class OllamaLLM:
    name = "ollama"

    def __init__(self, url: str | None = None, model: str | None = None, timeout: float = 120.0) -> None:
        self.url = (url or os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or os.environ.get("OLLAMA_MODEL") or "qwen2.5:7b"
        self.timeout = timeout

    def health(self) -> bool:
        import httpx

        try:
            resp = httpx.get(f"{self.url}/api/tags", timeout=3.0)
            return resp.status_code == 200
        except Exception:
            return False

    def chat_json(self, system: str, user: str, schema_hint: str = "") -> dict:
        import httpx

        prompt = user if not schema_hint else f"{user}\n\n只输出 JSON，结构如下：\n{schema_hint}"
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.7},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        resp = httpx.post(f"{self.url}/api/chat", json=payload, timeout=self.timeout)
        resp.raise_for_status()
        content = resp.json()["message"]["content"]
        return _loads_lenient(content)


def _loads_lenient(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise
