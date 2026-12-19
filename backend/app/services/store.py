"""项目落盘：一个项目 = 一个目录，所有中间产物都是可读文件。

projects/<id>/
  project.json      # 元信息 + 当前阶段 + provider 报告
  storyboard.json   # 分镜（真值）
  storyboard.md     # 人读版
  script.md         # 旁白稿
  character/        # 角色基准图
  frames/ clips/ voice/ subs/ normalized/ out/ reports/
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from ..core.models import ProjectMeta, Stage, StageReport, Storyboard
from ..core import storyboard as sb_io

DEFAULT_ROOT = os.environ.get("FRAMEFLOW_PROJECTS") or str(Path.cwd() / "projects")


def default_root() -> Path:
    return Path(DEFAULT_ROOT)


def safe_id(pid: str) -> str:
    clean = "".join(c for c in (pid or "") if c.isalnum() or c in "-_")
    if not clean:
        raise ValueError("项目 id 只能包含字母、数字、- 和 _")
    return clean


class Store:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or default_root())
        self.root.mkdir(parents=True, exist_ok=True)

    def project_dir(self, pid: str) -> Path:
        return self.root / safe_id(pid)

    def ensure(self, pid: str, title: str = "") -> Path:
        d = self.project_dir(pid)
        for sub in ("frames", "clips", "voice", "subs", "normalized", "out", "reports", "character"):
            (d / sub).mkdir(parents=True, exist_ok=True)
        meta_path = d / "project.json"
        if not meta_path.exists():
            meta = {
                "id": safe_id(pid),
                "title": title or pid,
                "stage": Stage.CREATED.value,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "providers": [],
                "notes": [],
            }
            _write_json(meta_path, meta)
        return d

    # ---------- meta
    def meta(self, pid: str) -> dict[str, Any]:
        path = self.project_dir(pid) / "project.json"
        if not path.exists():
            raise FileNotFoundError(f"项目不存在: {pid}")
        return json.loads(path.read_text(encoding="utf-8"))

    def update_meta(self, pid: str, **kwargs: Any) -> dict[str, Any]:
        meta = self.meta(pid)
        meta.update(kwargs)
        meta["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _write_json(self.project_dir(pid) / "project.json", meta)
        return meta

    def set_stage(self, pid: str, stage: Stage) -> None:
        meta = self.meta(pid)
        current = Stage(meta.get("stage", Stage.CREATED.value))
        if stage.order >= current.order or stage == current:
            self.update_meta(pid, stage=stage.value)

    # ---------- storyboard
    def storyboard(self, pid: str) -> Storyboard:
        return sb_io.load(self.project_dir(pid) / "storyboard.json")

    def save_storyboard(self, pid: str, sb: Storyboard) -> None:
        d = self.project_dir(pid)
        sb.to_json(d / "storyboard.json")
        (d / "storyboard.md").write_text(sb_io.to_markdown(sb), encoding="utf-8")

    def has_storyboard(self, pid: str) -> bool:
        return (self.project_dir(pid) / "storyboard.json").exists()

    # ---------- reports
    def save_report(self, pid: str, report: StageReport) -> Path:
        path = self.project_dir(pid) / "reports" / f"{report.stage.value}.json"
        _write_json(path, report.to_dict())
        return path

    def report(self, pid: str, stage: Stage) -> dict[str, Any] | None:
        path = self.project_dir(pid) / "reports" / f"{stage.value}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    # ---------- 列表 / 视图
    def list_projects(self) -> list[dict[str, Any]]:
        items = []
        for d in sorted(self.root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            meta_path = d / "project.json"
            if d.is_dir() and meta_path.exists():
                try:
                    items.append(json.loads(meta_path.read_text(encoding="utf-8")))
                except json.JSONDecodeError:
                    continue
        return items

    def view(self, pid: str) -> dict[str, Any]:
        d = self.project_dir(pid)
        meta = self.meta(pid)
        sb = None
        if self.has_storyboard(pid):
            sb = self.storyboard(pid)
        files = {
            "frames": sorted(p.name for p in (d / "frames").glob("*.png")),
            "clips": sorted(p.name for p in (d / "clips").glob("*.mp4")),
            "voice": sorted(p.name for p in (d / "voice").glob("*.*")),
            "subs": sorted(p.name for p in (d / "subs").glob("*.*")),
            "has_final": (d / "out" / "final.mp4").exists(),
        }
        return {
            "meta": meta,
            "storyboard": sb.to_dict() if sb else None,
            "issues": sb_io.validate(sb) if sb else [],
            "files": files,
        }


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
