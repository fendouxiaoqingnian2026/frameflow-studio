"""ComfyUI 图像 / 视频生成（本地免费，跑 Flux Schnell、Wan2.1 等开源模型）.

工作流以 API 格式 JSON 存放（workflows/*.api.json），把里面的 prompt / seed /
尺寸等占位符替换后投给 /prompt，再轮询 /history 拿图。
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Sequence


def _load_workflow(path: str | None) -> dict:
    if not path or not Path(path).exists():
        raise FileNotFoundError(f"找不到 ComfyUI 工作流: {path}")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _fill(obj, mapping: dict[str, object]):
    """递归替换 {"__prompt__"} 这类占位符。"""
    if isinstance(obj, dict):
        if set(obj.keys()) == {"__var__"}:
            key = obj["__var__"]
            return mapping.get(key, "")
        return {k: _fill(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fill(v, mapping) for v in obj]
    return obj


class ComfyUIProvider:
    """同时实现 ImageProvider 与 VideoProvider 的 img2vid。"""

    name = "comfyui"

    def __init__(self, url: str | None = None, image_workflow: str | None = None, video_workflow: str | None = None) -> None:
        self.url = (url or os.environ.get("COMFYUI_URL") or "http://127.0.0.1:8188").rstrip("/")
        self.image_workflow = image_workflow or os.environ.get("COMFYUI_IMAGE_WORKFLOW")
        self.video_workflow = video_workflow or os.environ.get("COMFYUI_VIDEO_WORKFLOW")

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.url}/system_stats", timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    # -- 内部：提交 + 轮询 + 下载
    def _submit(self, workflow: dict, timeout: float = 900.0) -> bytes:
        data = json.dumps({"prompt": workflow}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.url}/prompt", data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            prompt_id = json.loads(resp.read())["prompt_id"]

        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(2.0)
            with urllib.request.urlopen(f"{self.url}/history/{prompt_id}", timeout=30) as resp:
                history = json.loads(resp.read())
            entry = history.get(prompt_id)
            if not entry:
                continue
            outputs = entry.get("outputs") or {}
            for node in outputs.values():
                for item in (node.get("images") or []) + (node.get("gifs") or []):
                    query = urllib.parse.urlencode(
                        {"filename": item["filename"], "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")}
                    )
                    with urllib.request.urlopen(f"{self.url}/view?{query}", timeout=120) as f:
                        return f.read()
            if entry.get("status", {}).get("completed") is False and entry.get("status", {}).get("status_str") == "error":
                raise RuntimeError("ComfyUI 执行出错，请查看 ComfyUI 控制台")
        raise TimeoutError("ComfyUI 生成超时")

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
        workflow = _fill(
            _load_workflow(self.image_workflow),
            {"prompt": prompt, "negative": negative, "seed": seed, "width": width, "height": height},
        )
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(self._submit(workflow))
        return out

    def img2vid(
        self,
        image: Path,
        prompt: str,
        seed: int,
        seconds: float,
        out: Path,
        motion_scale: float = 0.4,
    ) -> Path:
        workflow = _fill(
            _load_workflow(self.video_workflow),
            {"prompt": prompt, "seed": seed, "seconds": seconds, "motion": motion_scale, "image": str(image)},
        )
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(self._submit(workflow))
        return out
