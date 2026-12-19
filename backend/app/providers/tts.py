"""配音：优先 edge-tts（微软语音合成服务免费，无需 Key），失败降级 mock."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from .mock import MockTTSProvider

DEFAULT_VOICE = os.environ.get("FRAMEFLOW_VOICE", "zh-CN-XiaoxiaoNeural")


class EdgeTTSProvider:
    name = "edge-tts"

    def speak(self, text: str, out: Path, voice: str = DEFAULT_VOICE, rate: str = "+0%") -> Path:
        import edge_tts

        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)

        async def _go() -> None:
            communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
            await communicate.save(str(out))

        asyncio.run(_go())
        if out.exists() and out.stat().st_size > 0:
            return out
        raise RuntimeError("edge-tts 未产出音频")


class SafeTTS:
    """先用 edge-tts，抛错就落回 mock，并在 note 里如实上报。"""

    def __init__(self) -> None:
        self.primary = EdgeTTSProvider()
        self.fallback = MockTTSProvider()
        self.name = "edge-tts"
        self.notes: list[str] = []

    def speak(self, text: str, out: Path, voice: str = DEFAULT_VOICE, rate: str = "+0%") -> Path:
        try:
            return self.primary.speak(text, out, voice=voice, rate=rate)
        except Exception as exc:  # noqa: BLE001
            self.name = "mock"
            self.notes.append(f"edge-tts 失败（{type(exc).__name__}），已降级静音轨")
            return self.fallback.speak(text, out, voice=voice, rate=rate)
