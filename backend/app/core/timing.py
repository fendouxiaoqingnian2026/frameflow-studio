"""时长归一化与时间轴布局.

LLM 给出的镜头时长几乎不会正好等于目标时长；这里用「按帧最大余数法 + 边界夹取」
把每个镜头落到整数帧，并保证总和精确等于目标总帧数。
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

from .models import Shot


def normalize_frames(
    durations: Sequence[float],
    total_seconds: float,
    fps: int = 30,
    min_shot: float = 2.5,
    max_shot: float = 15.0,
) -> list[int]:
    """把任意权重换算成整数帧，总和 == round(total_seconds * fps)。"""
    n = len(durations)
    if n == 0:
        raise ValueError("至少需要一个镜头")
    if fps <= 0:
        raise ValueError("fps 必须为正数")

    total = int(round(total_seconds * fps))
    lo = max(1, int(round(min_shot * fps)))
    hi = max(lo, int(round(max_shot * fps)))
    # 目标本身不可行时，放宽边界而不是抛错——流程比完美更重要
    if total < lo * n:
        lo = max(1, total // n)
    if total > hi * n:
        hi = int(math.ceil(total / n))

    weights = [max(float(d), 0.01) for d in durations]
    weight_sum = sum(weights)
    ideal = [w / weight_sum * total for w in weights]
    frames = [min(max(int(round(x)), lo), hi) for x in ideal]

    for _ in range(4096):
        diff = total - sum(frames)
        if diff == 0:
            break
        if diff > 0:
            cands = [i for i in range(n) if frames[i] < hi]
            if not cands:
                break
            cands.sort(key=lambda i: (ideal[i] - frames[i], weights[i]), reverse=True)
            share = max(1, diff // len(cands))
            for i in cands:
                if diff <= 0:
                    break
                add = min(share, hi - frames[i], diff)
                frames[i] += add
                diff -= add
        else:
            cands = [i for i in range(n) if frames[i] > lo]
            if not cands:
                break
            cands.sort(key=lambda i: (frames[i] - ideal[i], weights[i]), reverse=True)
            share = max(1, (-diff) // len(cands))
            for i in cands:
                if diff >= 0:
                    break
                cut = min(share, frames[i] - lo, -diff)
                frames[i] -= cut
                diff += cut

    if sum(frames) != total:  # 理论上到不了这里
        raise ValueError(f"时长归一化失败: {sum(frames)} != {total}")
    return frames


def normalize_durations(
    durations: Sequence[float],
    total_seconds: float,
    fps: int = 30,
    min_shot: float = 2.5,
    max_shot: float = 15.0,
) -> list[float]:
    frames = normalize_frames(durations, total_seconds, fps, min_shot, max_shot)
    return [round(f / fps, 4) for f in frames]


def layout(shots: Iterable[Shot], fps: int = 30) -> list[Shot]:
    """按顺序回填每镜头的 start / end / frames。"""
    cursor_frames = 0
    shot_list = list(shots)
    for shot in shot_list:
        frames = max(1, int(round(shot.duration * fps)))
        shot.start = round(cursor_frames / fps, 4)
        shot.end = round((cursor_frames + frames) / fps, 4)
        shot.frames = frames
        cursor_frames += frames
    return shot_list


def timeline_summary(shots: Sequence[Shot]) -> list[dict]:
    return [
        {
            "id": s.id,
            "start": s.start,
            "end": s.end,
            "duration": round(s.end - s.start, 4),
            "frames": s.frames,
            "shot_size": s.shot_size,
            "camera": s.camera,
        }
        for s in shots
    ]
