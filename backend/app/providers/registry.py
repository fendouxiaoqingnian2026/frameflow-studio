"""Provider 装配：按环境变量选择实现，探不通就降级，并如实上报模式。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from .comfyui import ComfyUIProvider
from .mock import MockImageProvider, MockLLMProvider, MockTTSProvider, MockVideoProvider
from .ollama import OllamaLLM
from .tts import SafeTTS


@dataclass
class Providers:
    llm: object
    image: object
    video: object
    tts: object
    status: list[dict] = field(default_factory=list)

    def report(self) -> list[dict]:
        return list(self.status)


def build(llm: str | None = None, force_mock: bool = False) -> Providers:
    """llm: auto|mock|ollama|comfyui（auto 时不探活，保持轻量）."""
    llm = (llm or os.environ.get("FRAMEFLOW_LLM") or "auto").lower()
    image_mode = (os.environ.get("FRAMEFLOW_IMAGE") or "auto").lower()
    video_mode = (os.environ.get("FRAMEFLOW_VIDEO") or "auto").lower()
    status: list[dict] = []

    if force_mock:
        llm = image_mode = video_mode = "mock"

    # LLM
    llm_provider = MockLLMProvider()
    if llm in {"auto", "ollama"}:
        cand = OllamaLLM()
        if cand.health():
            llm_provider = cand
            status.append({"capability": "llm", "provider": "ollama", "model": cand.model, "mode": "real"})
        else:
            status.append(
                {"capability": "llm", "provider": "mock", "mode": "demo", "reason": f"Ollama 未响应 {cand.url}"}
            )
    else:
        status.append({"capability": "llm", "provider": "mock", "mode": "demo", "reason": "强制 mock"})

    # Image / Video
    comfy = ComfyUIProvider()
    comfy_ok = False if force_mock else comfy.health()
    image_provider = comfy if (image_mode in {"auto", "comfyui"} and comfy_ok) else MockImageProvider()
    video_provider = comfy if (video_mode in {"auto", "comfyui"} and comfy_ok) else MockVideoProvider()
    status.append(
        {
            "capability": "image",
            "provider": "comfyui" if image_provider is comfy else "mock",
            "mode": "real" if image_provider is comfy else "demo",
            "reason": "" if image_provider is comfy else "ComfyUI 未响应，产出分镜占位板",
        }
    )
    status.append(
        {
            "capability": "video",
            "provider": "comfyui" if video_provider is comfy else "mock",
            "mode": "real" if video_provider is comfy else "demo",
            "reason": "" if video_provider is comfy else "无图生视频模型，使用 2.5D 推拉镜头",
        }
    )

    # TTS
    tts_mode = (os.environ.get("FRAMEFLOW_TTS") or "edge").lower()
    tts_provider = MockTTSProvider() if (force_mock or tts_mode == "mock") else SafeTTS()
    status.append(
        {
            "capability": "tts",
            "provider": "edge-tts" if tts_mode != "mock" else "mock",
            "mode": "real" if tts_mode != "mock" else "demo",
        }
    )

    return Providers(llm=llm_provider, image=image_provider, video=video_provider, tts=tts_provider, status=status)
