"""渲染计划：把分镜 + 素材编译成显式的 FFmpeg 命令（零依赖）.

设计原则：不生成黑盒脚本，而是生成 `render_plan.json`，
每条命令都是参数数组（subprocess shell=False 可直接执行，也可贴到别处跑）。
"""
from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import Any, Sequence

from .models import Shot, Storyboard

X264_PRESET = os.environ.get("FRAMEFLOW_X264_PRESET", "medium")
TRANSITION_MAP = {
    "cross_dissolve": "dissolve",
    "fade_from_black": "fadeblack",
    "fade_to_black": "fadeblack",
    "slide_left": "slideleft",
    "whip_pan": "wipeleft",
    "cut": "fade",  # 用一帧的极短叠化模拟硬切，保证单一 filter graph
}

VIDEO_CODEC = ["-c:v", "libx264", "-preset", X264_PRESET, "-crf", "18", "-pix_fmt", "yuv420p"]
STILL_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _scale_chain(width: int, height: int, fps: int) -> str:
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={fps}"
    )


def zoompan_chain(width: int, height: int, fps: int, frames: int, motion: float = 0.06) -> str:
    """静帧 2.5D：极缓推入，避免纯静态画面。"""
    motion = max(motion, 0.001)
    step = motion / max(frames, 1)
    return (
        f"zoompan=z='min(zoom+{step:.6f},{1 + motion:.4f})'"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={width}x{height}:fps={fps}"
    )


def normalize_step(
    shot: Shot,
    src: Path,
    out: Path,
    width: int,
    height: int,
    fps: int,
    extra_frames: int = 0,
) -> dict[str, Any]:
    """把任意来源（视频/静帧）统一成同分辨率、同帧率、同像素格式。

    extra_frames：转场是「叠」出来的，所以每段素材要比时间线槽位多出转场时长，
    这样成片总时长才等于分镜表算出来的总时长，字幕也不会漂。
    """
    frames = shot.frames + extra_frames
    seconds = frames / fps
    argv = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if src.suffix.lower() in STILL_SUFFIXES:
        # 单帧输入 + zoompan d=N 才是一次性生成 N 帧；
        # 若用 -loop 1 -t 再配 d=N，会生成 N×N 帧，慢到不可用。
        argv += ["-i", str(src)]
        vf = f"{_scale_chain(width, height, fps)},{zoompan_chain(width, height, fps, frames)}"
        argv += ["-vf", vf, "-frames:v", str(frames), "-an", *VIDEO_CODEC, str(out)]
        return {"name": f"normalize_{shot.id}", "argv": argv, "note": f"{shot.id} 静帧 2.5D（{frames} 帧）"}

    argv += ["-i", str(src)]
    vf = (
        f"{_scale_chain(width, height, fps)},"
        f"tpad=stop_mode=clone:stop_duration={extra_frames / fps:.3f},"
        f"trim=duration={seconds:.3f},setpts=PTS-STARTPTS"
    )
    argv += ["-vf", vf, "-an", *VIDEO_CODEC, str(out)]
    return {"name": f"normalize_{shot.id}", "argv": argv, "note": f"{shot.id} 统一规格（{frames} 帧）"}


def transition_durations(shots: Sequence[Shot], transition_duration: float) -> list[float]:
    """第 i 个镜头入场转场时长；cut 用一帧的极短叠化模拟硬切。"""
    tds = [0.0]
    for i in range(1, len(shots)):
        td = 0.04 if shots[i].transition_in == "cut" else transition_duration
        tds.append(min(td, shots[i - 1].duration * 0.5, shots[i].duration * 0.5))
    return tds


def xfade_graph(shots: Sequence[Shot], tds: Sequence[float]) -> tuple[str, str, float]:
    """构建 xfade 链，返回 (filter_complex, 输出标签, 成片总时长)。

    offset = 该镜头在时间线上的起点 - 转场时长，因此转场正好落在镜头交界处，
    成片总时长 == sum(shot.duration)。
    """
    parts = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[v{i}]" for i in range(len(shots))]
    prev = "v0"
    for i in range(1, len(shots)):
        td = tds[i]
        parts.append(
            f"[{prev}][v{i}]xfade=transition={TRANSITION_MAP.get(shots[i].transition_in, 'dissolve')}"
            f":duration={td:.3f}:offset={max(0.0, shots[i].start - td):.3f}[x{i}]"
        )
        prev = f"x{i}"
    return ";".join(parts), prev, shots[-1].end


def build_plan(
    sb: Storyboard,
    project_dir: str | Path,
    *,
    transition_duration: float = 0.5,
    burn_subtitles: bool = True,
    srt_rel: str = "subs/full.srt",
    bgm_rel: str | None = "audio/bgm.mp3",
    bgm_gain: float = 0.18,
) -> dict[str, Any]:
    project_dir = Path(project_dir)
    width, height, fps = sb.project.width, sb.project.height, sb.project.fps
    steps: list[dict[str, Any]] = []

    # 1) 逐镜头统一规格（视频优先，否则用静帧做 2.5D）
    sources: list[tuple[Shot, Path]] = []
    for shot in sb.shots:
        clip = project_dir / "clips" / f"{shot.id}.mp4"
        still = project_dir / "frames" / f"{shot.id}.png"
        src = clip if clip.exists() else still
        if src.exists():
            sources.append((shot, src))

    used_shots = [s for s, _ in sources]
    missing = [s.id for s in sb.shots if s not in used_shots]
    tds = transition_durations(used_shots, transition_duration)
    for i, (shot, src) in enumerate(sources):
        out = project_dir / "normalized" / f"{shot.id}.mp4"
        extra = int(round(tds[i] * fps))
        steps.append(normalize_step(shot, src, out, width, height, fps, extra_frames=extra))

    if missing:
        steps.append({"name": "waiting_for_assets", "argv": [], "note": f"缺少素材，跳过：{', '.join(missing)}"})
    if not used_shots:
        return {
            "steps": steps,
            "final": str(project_dir / "out" / "final.mp4"),
            "duration": 0.0,
            "ready": False,
            "missing": missing,
        }

    # 2) 拼接（xfade 链）
    graph, last, total = xfade_graph(used_shots, tds)
    concat_out = project_dir / "out" / "timeline.mp4"
    argv = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for shot in used_shots:
        argv += ["-i", str(project_dir / "normalized" / f"{shot.id}.mp4")]
    argv += ["-filter_complex", graph, "-map", f"[{last}]", "-r", str(fps), *VIDEO_CODEC, str(concat_out)]
    steps.append(
        {
            "name": "concat_xfade",
            "argv": argv,
            "note": f"{len(used_shots)} 段拼接，{len(used_shots) - 1} 个转场，成片 {total:.2f}s",
        }
    )

    # 3) 音频：配音按镜头起点对齐 + BGM + 响度归一
    audio_inputs: list[str] = []
    audio_filters: list[str] = []
    mix_labels: list[str] = []
    for i, shot in enumerate(used_shots):
        voice = None
        for suffix in (".mp3", ".wav", ".m4a"):
            cand = project_dir / "voice" / f"{shot.id}{suffix}"
            if cand.exists():
                voice = cand
                break
        if voice is None:
            continue
        audio_inputs.append(str(voice))
        # 输出命令里第 0 个输入是 concat 出来的时间线，音轨从 1 开始编号
        idx = len(audio_inputs)
        ms = int(round(shot.start * 1000))
        audio_filters.append(f"[{idx}:a]aresample=48000,adelay={ms}|{ms},volume=1.0[v{i}]")
        mix_labels.append(f"[v{i}]")

    bgm_path = project_dir / bgm_rel if bgm_rel else None
    if bgm_path and bgm_path.exists():
        audio_inputs.append(str(bgm_path))
        idx = len(audio_inputs)
        audio_filters.append(f"[{idx}:a]aresample=48000,volume={bgm_gain},atrim=0:{total:.3f},asetpts=N/SR/TB[bgm]")
        mix_labels.append("[bgm]")

    if mix_labels:
        audio_filters.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0,"
            f"loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
        )
        audio_args = ["-filter_complex", ";".join(audio_filters), "-map", "0:v", "-map", "[aout]"]
    else:
        audio_args = []

    # 4) 烧字幕 + 输出
    final_out = project_dir / "out" / "final.mp4"
    argv = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(concat_out)]
    for extra in audio_inputs:
        argv += ["-i", extra]
    if burn_subtitles:
        style = "FontName=Microsoft YaHei,FontSize=20,Outline=2,MarginV=46"
        argv += ["-vf", f"subtitles={srt_rel}:force_style='{style}'"]
    if audio_args:
        argv += audio_args
    argv += [*VIDEO_CODEC, "-c:a", "aac", "-b:a", "192k", "-shortest", str(final_out)]
    steps.append({"name": "burn_and_mix", "argv": argv, "note": "烧字幕 + 混音 + 响度归一"})

    return {
        "steps": steps,
        "final": str(final_out),
        "duration": round(total, 3),
        "ready": not missing,
        "missing": missing,
    }


def to_shell(argv: Sequence[str]) -> str:
    """仅用于展示/复制，不作为执行入口。"""
    return " ".join(shlex.quote(a) if (" " in a or "'" in a) else a for a in argv)
