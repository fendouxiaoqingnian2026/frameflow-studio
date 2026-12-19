"""分镜 JSON 的读取、校验、归一化与 Markdown 导出（零依赖）."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import CharacterBible, ProjectMeta, Shot, Storyboard
from .timing import layout, normalize_durations

REQUIRED_SHOT_FIELDS = ("id", "duration", "prompt")
DEFAULT_NEGATIVE = "文字水印, 乱码, 变形的手, 多余手指, 五官漂移, 过曝, 高饱和"


class StoryboardError(ValueError):
    """分镜数据不合法。"""


def parse(data: dict[str, Any], normalize: bool = True) -> Storyboard:
    if not isinstance(data, dict):
        raise StoryboardError("分镜数据必须是 JSON 对象")

    raw_project = data.get("project") or {}
    project = ProjectMeta(
        id=str(raw_project.get("id") or "untitled"),
        title=str(raw_project.get("title") or "未命名项目"),
        product=str(raw_project.get("product") or ""),
        logline=str(raw_project.get("logline") or ""),
        aspect_ratio=str(raw_project.get("aspect_ratio") or "16:9"),
        width=int(raw_project.get("width") or 1920),
        height=int(raw_project.get("height") or 1080),
        fps=int(raw_project.get("fps") or 30),
        total_duration=float(raw_project.get("total_duration") or 0) or 60.0,
        language=str(raw_project.get("language") or "zh-CN"),
        grade=str(raw_project.get("grade") or ""),
        bgm=raw_project.get("bgm") or {},
    )

    character = None
    raw_char = data.get("character")
    if isinstance(raw_char, dict) and raw_char.get("id"):
        character = CharacterBible(
            id=str(raw_char["id"]),
            name=str(raw_char.get("name") or raw_char["id"]),
            role=str(raw_char.get("role") or ""),
            identity_lock=dict(raw_char.get("identity_lock") or {}),
            wardrobe=str(raw_char.get("wardrobe") or ""),
            props=list(raw_char.get("props") or []),
            palette=list(raw_char.get("palette") or []),
            lens=str(raw_char.get("lens") or ""),
            style=str(raw_char.get("style") or ""),
            seed=int(raw_char.get("seed") or 0),
            negative_prompt=str(raw_char.get("negative_prompt") or ""),
            sheets=list(raw_char.get("sheets") or []),
        )

    raw_shots = data.get("shots")
    if not isinstance(raw_shots, list) or not raw_shots:
        raise StoryboardError("分镜数据缺少 shots 数组或为空")

    shots: list[Shot] = []
    seen: set[str] = set()
    for i, item in enumerate(raw_shots, start=1):
        if not isinstance(item, dict):
            raise StoryboardError(f"第 {i} 个镜头不是对象")
        for key in REQUIRED_SHOT_FIELDS:
            if item.get(key) in (None, ""):
                raise StoryboardError(f"第 {i} 个镜头缺少字段 {key}")
        shot_id = str(item["id"])
        if shot_id in seen:
            raise StoryboardError(f"镜头 id 重复: {shot_id}")
        seen.add(shot_id)
        shots.append(
            Shot(
                id=shot_id,
                index=int(item.get("index") or i),
                duration=float(item["duration"]),
                prompt=str(item["prompt"]),
                scene=str(item.get("scene") or ""),
                shot_size=str(item.get("shot_size") or ""),
                camera=str(item.get("camera") or ""),
                transition_in=str(item.get("transition_in") or "cut"),
                transition_out=str(item.get("transition_out") or "cut"),
                negative_prompt=str(item.get("negative_prompt") or (character.negative_prompt if character else DEFAULT_NEGATIVE)),
                character_state=str(item.get("character_state") or ""),
                vo=str(item.get("vo") or ""),
                subtitle=str(item.get("subtitle") or item.get("vo") or ""),
                sfx=str(item.get("sfx") or ""),
                seed=int(item.get("seed") or (character.seed if character else 0)),
            )
        )

    if normalize:
        total = project.total_duration or sum(s.duration for s in shots)
        durations = normalize_durations(
            [s.duration for s in shots],
            total_seconds=total,
            fps=project.fps,
        )
        for shot, dur in zip(shots, durations):
            shot.duration = dur
        layout(shots, fps=project.fps)

    return Storyboard(
        schema_version=str(data.get("schema_version") or "1.0"),
        project=project,
        character=character,
        shots=shots,
    )


def load(path: str | Path, normalize: bool = True) -> Storyboard:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StoryboardError(f"JSON 解析失败: {exc}") from exc
    return parse(data, normalize=normalize)


def validate(sb: Storyboard, cps: float = 4.2) -> list[dict[str, str]]:
    """返回问题列表（不抛错），用于前端提示与 CI 检查。"""
    issues: list[dict[str, str]] = []
    for shot in sb.shots:
        if not shot.vo and not shot.subtitle:
            issues.append({"level": "warn", "shot": shot.id, "msg": "没有台词/字幕，默片镜头"})
        words = len(shot.subtitle or shot.vo or "")
        if words and shot.duration > 0:
            rate = words / shot.duration
            if rate > cps * 1.35:
                issues.append(
                    {"level": "error", "shot": shot.id, "msg": f"语速过快 {rate:.1f} 字/秒，建议延长镜头或删词"}
                )
            elif rate < cps * 0.45:
                issues.append({"level": "info", "shot": shot.id, "msg": f"语速偏慢 {rate:.1f} 字/秒，留白较多"})
        if not shot.prompt.strip():
            issues.append({"level": "error", "shot": shot.id, "msg": "缺少画面提示词"})
    if sb.character and not sb.character.identity_lock:
        issues.append({"level": "warn", "shot": "*", "msg": "角色基准缺少身份锁，跨镜头一致性无法保证"})
    return issues


def to_markdown(sb: Storyboard) -> str:
    p = sb.project
    lines = [
        f"# {p.title}",
        "",
        f"- 产品：{p.product or '-'}",
        f"- 画幅：{p.aspect_ratio} / {p.width}×{p.height} / {p.fps}fps",
        f"- 总时长：{sb.total_duration:.2f}s（{len(sb.shots)} 个镜头）",
        f"- 语言：{p.language}",
        "",
        "| 镜号 | 时间码 | 时长 | 景别 / 运镜 | 画面 | 旁白 | 转场出 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in sb.shots:
        tc = f"{_mmss(s.start)}–{_mmss(s.end)}"
        lines.append(
            f"| {s.id} | {tc} | {s.duration:.1f}s | {s.shot_size} / {s.camera} | "
            f"{(s.scene or s.prompt)[:38]} | {s.vo} | {s.transition_out} |"
        )
    if sb.character:
        c = sb.character
        lines += [
            "",
            f"## 角色基准 · {c.name}（{c.id}）",
            "",
            f"- 服装：{c.wardrobe}",
            f"- 镜头：{c.lens}",
            f"- 风格：{c.style}",
            f"- seed：{c.seed}",
            f"- 身份锁：{'；'.join(f'{k}={v}' for k, v in c.identity_lock.items())}",
        ]
    return "\n".join(lines) + "\n"


def _mmss(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(int(round(seconds)), 60)
    return f"{m:02d}:{s:02d}"
