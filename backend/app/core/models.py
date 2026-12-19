"""FrameFlow Studio · 领域模型（零第三方依赖）.

所有中间产物都是可读的普通数据结构，方便落盘、手改、diff、单测。
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Stage(str, Enum):
    """流水线状态机。顺序即依赖顺序。"""

    CREATED = "created"
    SCRIPT_READY = "script_ready"
    STORYBOARD_READY = "storyboard_ready"
    CHARACTER_READY = "character_ready"
    IMAGES_READY = "images_ready"
    CLIPS_READY = "clips_ready"
    VOICE_READY = "voice_ready"
    RENDERED = "rendered"

    @property
    def order(self) -> int:
        return _STAGE_ORDER[self]

    def at_least(self, other: "Stage") -> bool:
        return self.order >= other.order


_STAGE_ORDER = {s: i for i, s in enumerate(Stage)}


class Transition(str, Enum):
    CUT = "cut"
    CROSS_DISSOLVE = "cross_dissolve"
    FADE_FROM_BLACK = "fade_from_black"
    FADE_TO_BLACK = "fade_to_black"
    SLIDE_LEFT = "slide_left"
    WHIP_PAN = "whip_pan"


@dataclass
class CharacterBible:
    """角色基准：不只存参考图，而是存一组跨镜头锁死的参数。"""

    id: str
    name: str
    role: str = ""
    identity_lock: dict[str, str] = field(default_factory=dict)
    wardrobe: str = ""
    props: list[str] = field(default_factory=list)
    palette: list[str] = field(default_factory=list)
    lens: str = ""
    style: str = ""
    seed: int = 0
    negative_prompt: str = ""
    sheets: list[dict[str, str]] = field(default_factory=list)

    def identity_clause(self) -> str:
        """拼成提示词里的「身份段」。所有镜头必须原样复用这一段。"""
        parts = [self.name]
        for key in ("age", "face", "hair", "skin", "body", "distinguish"):
            if self.identity_lock.get(key):
                parts.append(self.identity_lock[key])
        if self.wardrobe:
            parts.append(self.wardrobe)
        return "，".join(p for p in parts if p)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Shot:
    id: str
    index: int
    duration: float
    prompt: str
    scene: str = ""
    shot_size: str = ""
    camera: str = ""
    transition_in: str = Transition.CUT.value
    transition_out: str = Transition.CUT.value
    negative_prompt: str = ""
    character_state: str = ""
    vo: str = ""
    subtitle: str = ""
    sfx: str = ""
    seed: int = 0
    # 由 timing 计算填充
    start: float = 0.0
    end: float = 0.0
    frames: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectMeta:
    id: str
    title: str
    product: str = ""
    logline: str = ""
    aspect_ratio: str = "16:9"
    width: int = 1920
    height: int = 1080
    fps: int = 30
    total_duration: float = 60.0
    language: str = "zh-CN"
    grade: str = ""
    bgm: dict[str, Any] = field(default_factory=dict)


@dataclass
class Storyboard:
    schema_version: str
    project: ProjectMeta
    character: CharacterBible | None
    shots: list[Shot]

    @property
    def total_duration(self) -> float:
        return round(sum(s.duration for s in self.shots), 3)

    def shot(self, shot_id: str) -> Shot:
        for s in self.shots:
            if s.id == shot_id:
                return s
        raise KeyError(shot_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project": asdict(self.project),
            "character": self.character.to_dict() if self.character else None,
            "shots": [s.to_dict() for s in self.shots],
        }

    def to_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path


@dataclass
class Cue:
    """一条字幕。"""

    index: int
    start: float
    end: float
    text: str


@dataclass
class StageReport:
    stage: Stage
    provider: str
    elapsed_ms: int
    ok: list[str] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage.value,
            "provider": self.provider,
            "elapsed_ms": self.elapsed_ms,
            "ok": self.ok,
            "failed": self.failed,
        }
