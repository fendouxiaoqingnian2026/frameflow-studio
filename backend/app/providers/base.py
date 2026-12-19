"""Provider 协议：所有生成能力都通过这四个接口接入，可替换、可降级。"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol, Sequence, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    def chat_json(self, system: str, user: str, schema_hint: str = "") -> dict:
        """要求模型返回严格 JSON，返回已解析的 dict。"""
        ...


@runtime_checkable
class ImageProvider(Protocol):
    name: str

    def txt2img(
        self,
        prompt: str,
        negative: str,
        seed: int,
        width: int,
        height: int,
        out: Path,
        reference_images: Sequence[Path] | None = None,
    ) -> Path:
        ...


@runtime_checkable
class VideoProvider(Protocol):
    name: str

    def img2vid(
        self,
        image: Path,
        prompt: str,
        seed: int,
        seconds: float,
        out: Path,
        motion_scale: float = 0.4,
    ) -> Path:
        ...


@runtime_checkable
class TTSProvider(Protocol):
    name: str

    def speak(self, text: str, out: Path, voice: str = "zh-CN-XiaoxiaoNeural", rate: str = "+0%") -> Path:
        ...
