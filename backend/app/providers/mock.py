"""Mock providers：无 GPU、无网络、无 API Key 也能跑完整流水线。

原则：Mock 不是假成功——它产出真实可播的占位素材（分镜板、2.5D 推拉、静音或 TTS），
并在报告里明确标记 provider=mock，前端会显示「演示模式」。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

FPS = 30


def _run(argv: Sequence[str]) -> None:
    subprocess.run(list(argv), check=True, shell=False, capture_output=True)


def _find_font() -> str | None:
    env = os.environ.get("FRAMEFLOW_FONT")
    if env and Path(env).exists():
        return env
    for cand in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/PingFang.ttc",
    ):
        if Path(cand).exists():
            return cand
    return None


def _esc_path(p: str) -> str:
    return p.replace("\\", "/").replace(":", "\\:")


# ---------------------------------------------------------------- LLM
BEATS = [
    ("开场钩子", "一个漆黑的房间，一束冷光从左侧扫过，主角背对镜头站在画面中间偏右", "特写", "缓慢推镜",
     "你有没有想过，一条片子从一句话开始？"),
    ("痛点呈现", "主角面前摊着七八个软件窗口，时间轴乱成一团，屏幕反光映在脸上", "中景", "手持微抖",
     "文案、分镜、配音、剪辑，四套工具来回切。"),
    ("产品登场", "主角打开笔记本，屏幕上出现一块干净的时间线面板，光线变暖", "中近景", "固定",
     "现在，它们在同一条时间轴上。"),
    ("核心机制", "双手在键盘上敲下文字，画面右侧同步长出一条分镜板网格", "特写", "侧向跟移",
     "你写一句，它拆成镜头，每一步都能改。"),
    ("细节特写", "屏幕上角色基准面板展开，同一张脸出现在三个不同镜头里", "特写", "缓慢推镜",
     "同一张脸，八个镜头，不会跑偏。"),
    ("使用场景", "主角靠在椅背上看着屏幕，画面里进度条跑完，出现预览窗口", "中景", "缓慢拉开",
     "图生视频、配音字幕，都是本地跑。"),
    ("对比", "分屏：左边一堆付费订阅弹窗，右边一个干净界面显示零成本", "中景", "固定",
     "没有订阅，没有授权费。"),
    ("收尾", "主角转向镜头，微微点头，画面下方浮出一行白色字幕", "近景", "缓慢推镜",
     "一句文案，一条能播的片子。"),
]


class MockLLMProvider:
    name = "mock"

    def chat_json(self, system: str, user: str, schema_hint: str = "") -> dict:
        total = 60.0
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:秒|s\b|seconds)", user, re.I)
        if m:
            total = float(m.group(1))
        shot_count = 6
        m = re.search(r"(\d+)\s*(?:个)?\s*(?:镜头|分镜|shots?)", user, re.I)
        if m:
            shot_count = max(3, min(24, int(m.group(1))))

        count = max(3, min(len(BEATS) * 2, shot_count))
        chosen = [BEATS[i % len(BEATS)] for i in range(count)]
        per = round(total / count, 3)

        shots = []
        for i, (label, scene, size, camera, vo) in enumerate(chosen, start=1):
            shots.append(
                {
                    "id": f"S{i:02d}",
                    "duration": per,
                    "shot_size": size,
                    "camera": camera,
                    "scene": scene,
                    "prompt": f"{scene}，{size}，{camera}，电影质感，自然光，浅景深",
                    "vo": vo,
                    "subtitle": vo,
                    "transition_in": "cut" if i == 1 else ("cross_dissolve" if i % 2 else "fade_from_black"),
                    "transition_out": "cut",
                    "character_state": label,
                }
            )

        return {
            "project": {
                "id": "mock-project",
                "title": "Mock 演示片",
                "logline": "无模型环境下生成的占位分镜",
                "total_duration": total,
                "aspect_ratio": "16:9",
                "width": 1920,
                "height": 1080,
                "fps": FPS,
                "language": "zh-CN",
            },
            "character": {
                "id": "alan",
                "name": "阿岚",
                "role": "主角",
                "identity_lock": {"age": "28 岁", "face": "方形脸轮廓清晰", "hair": "黑色短发略乱", "skin": "暖白"},
                "wardrobe": "深灰针织衫，领口略微变形",
                "lens": "50mm 定焦，f/2.0",
                "style": "低位暖光写实电影感",
                "seed": 20260101,
                "negative_prompt": "变形的手, 多余手指, 五官漂移, 文字水印",
            },
            "shots": shots,
        }


# ---------------------------------------------------------------- Image
class MockImageProvider:
    name = "mock"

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
        """用 ffmpeg 画一张分镜占位板：渐变底 + 场景描达 + 身份小字。"""
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        w = min(width, 1920)
        h = int(round(w * height / width / 2) * 2) or 1080
        h = h if h % 2 == 0 else h + 1

        segs = [s.strip() for s in re.split(r"[，,。]", prompt) if s.strip()]
        title = segs[-1] if segs else prompt.strip()[:24]
        note = segs[0] if len(segs) > 1 else "Mock 占位板"
        title = title[:22]
        note = note[:30]
        size = 64 if len(title) <= 10 else (50 if len(title) <= 16 else 40)

        argv = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi",
            "-i", f"gradients=s={w}x{h}:c0=0x0f172a:c1=0x1e293b:x0=0:y0=0:x1={w}:y1={h}:d=1",
            "-frames:v", "1",
        ]
        font = _find_font()
        vf = []
        if font:
            td = Path(tempfile.gettempdir()) / "frameflow_text"
            td.mkdir(exist_ok=True)
            t_path = td / "title.txt"
            n_path = td / "note.txt"
            t_path.write_text(title, encoding="utf-8")
            n_path.write_text(note, encoding="utf-8")
            ff = _esc_path(str(font))
            vf.append(
                f"drawtext=fontfile='{ff}':textfile='{_esc_path(str(t_path))}':"
                f"fontcolor=white:fontsize={size}:x=(w-text_w)/2:y=h*0.42"
            )
            vf.append(
                f"drawtext=fontfile='{ff}':textfile='{_esc_path(str(n_path))}':"
                f"fontcolor=0x94a3b8:fontsize=26:x=(w-text_w)/2:y=h*0.42+{size + 30}"
            )
        if vf:
            argv += ["-vf", ",".join(vf)]
        argv += [str(out)]
        _run(argv)
        return out


# ---------------------------------------------------------------- Video
class MockVideoProvider:
    name = "mock"

    def img2vid(
        self,
        image: Path,
        prompt: str,
        seed: int,
        seconds: float,
        out: Path,
        motion_scale: float = 0.4,
    ) -> Path:
        """静帧 → 缓推（2.5D）。单帧输入 + -frames:v，避免 zoompan 帧数爆炸。"""
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        frames = max(1, int(round(seconds * FPS)))
        motion = max(0.02, min(0.16, 0.05 + 0.1 * motion_scale))
        step = motion / frames
        vf = (
            f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,"
            f"zoompan=z='min(zoom+{step:.6f},{1 + motion:.3f})'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps={FPS}"
        )
        argv = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(image),
            "-vf", vf,
            "-frames:v", str(frames),
            "-an", "-c:v", "libx264", "-preset", os.environ.get("FRAMEFLOW_X264_PRESET", "medium"),
            "-crf", "20", "-pix_fmt", "yuv420p", str(out),
        ]
        _run(argv)
        return out


# ---------------------------------------------------------------- TTS
class MockTTSProvider:
    name = "mock"

    def speak(self, text: str, out: Path, voice: str = "zh-CN-XiaoxiaoNeural", rate: str = "+0%") -> Path:
        """生成与实际语速相近的噪声底，保证时间轴可对齐。"""
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        seconds = max(1.2, len(text) / 4.4)
        argv = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono",
            "-t", f"{seconds:.3f}", "-c:a", "libmp3lame", "-b:a", "96k", str(out),
        ]
        _run(argv)
        return out


def dump_json(obj: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
