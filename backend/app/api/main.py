"""HTTP 接口：把流水线、分镜、产物目录暴露给前端工作室."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..core import storyboard as sb_io
from ..core import render_plan
from ..core.models import Stage
from ..providers.registry import Providers, build as build_providers
from ..services.pipeline import Pipeline
from ..services.store import Store


class NewProject(BaseModel):
    id: str
    title: str = ""


class BriefIn(BaseModel):
    brief: str
    total_duration: float = 60.0
    shot_count: int = 8
    overwrite: bool = False


class RunIn(BaseModel):
    stage: str = "all"
    force: bool = False


class StoryboardIn(BaseModel):
    data: dict[str, Any]


def create_app(root: str | Path | None = None, providers: Providers | None = None) -> FastAPI:
    store = Store(root)
    prov = providers or build_providers()
    pipe = Pipeline(prov, store)

    app = FastAPI(title="FrameFlow Studio API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": "0.1.0", "providers": prov.report()}

    @app.get("/api/projects")
    def list_projects() -> list[dict[str, Any]]:
        return store.list_projects()

    @app.post("/api/projects", status_code=201)
    def create_project(body: NewProject) -> dict[str, Any]:
        try:
            store.ensure(body.id, title=body.title or body.id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return store.meta(body.id)

    @app.get("/api/projects/{pid}")
    def get_project(pid: str) -> dict[str, Any]:
        try:
            return store.view(pid)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/projects/{pid}/storyboard")
    def make_storyboard(pid: str, body: BriefIn) -> dict[str, Any]:
        try:
            sb = pipe.stage_storyboard(
                pid, body.brief, body.total_duration, body.shot_count, overwrite=body.overwrite
            )
        except sb_io.StoryboardError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"storyboard": sb.to_dict(), "issues": sb_io.validate(sb)}

    @app.put("/api/projects/{pid}/storyboard")
    def put_storyboard(pid: str, body: StoryboardIn) -> dict[str, Any]:
        """手改分镜：前端改动直接写回，重新归一化时间码。"""
        try:
            sb = sb_io.parse(body.data, normalize=True)
            sb.project.id = pid
            store.save_storyboard(pid, sb)
        except sb_io.StoryboardError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        store.set_stage(pid, Stage.STORYBOARD_READY)
        return {"storyboard": sb.to_dict(), "issues": sb_io.validate(sb)}

    @app.get("/api/projects/{pid}/storyboard")
    def get_storyboard(pid: str) -> dict[str, Any]:
        try:
            sb = store.storyboard(pid)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="尚未生成分镜") from exc
        return {"storyboard": sb.to_dict(), "issues": sb_io.validate(sb)}

    @app.post("/api/projects/{pid}/run")
    def run_stage(pid: str, body: RunIn) -> dict[str, Any]:
        stage = body.stage.lower()
        if not store.has_storyboard(pid) and stage != "all":
            raise HTTPException(status_code=409, detail="先跑 storyboard")
        mapping = {
            "character": pipe.stage_character,
            "images": pipe.stage_images,
            "clips": pipe.stage_clips,
            "voice": pipe.stage_voice,
        }
        if stage in mapping:
            report = mapping[stage](pid, force=body.force)
            return report.to_dict()
        if stage == "subtitles":
            srt, ass = pipe.stage_subtitles(pid)
            return {"ok": True, "srt": str(srt), "ass": str(ass)}
        if stage == "render":
            return pipe.stage_render(pid)
        if stage == "all":
            if not store.has_storyboard(pid):
                raise HTTPException(status_code=409, detail="先调 /storyboard")
            return pipe.stage_render(pid)
        raise HTTPException(status_code=400, detail=f"未知阶段: {stage}")

    @app.get("/api/projects/{pid}/render/commands")
    def render_commands(pid: str) -> dict[str, Any]:
        try:
            sb = store.storyboard(pid)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="尚未生成分镜") from exc
        plan = render_plan.build_plan(sb, store.project_dir(pid))
        return {
            "ready": plan["ready"],
            "missing": plan["missing"],
            "duration": plan["duration"],
            "steps": [
                {"name": s["name"], "note": s["note"], "shell": render_plan.to_shell(s["argv"]) if s["argv"] else ""}
                for s in plan["steps"]
            ],
        }

    @app.get("/api/projects/{pid}/files/{rel:path}")
    def get_file(pid: str, rel: str) -> FileResponse:
        base = store.project_dir(pid).resolve()
        target = (base / rel).resolve()
        if not str(target).startswith(str(base)) or not target.exists():
            raise HTTPException(status_code=404, detail="文件不存在")
        return FileResponse(target)

    @app.get("/api/plan")
    def plan_of_project(pid: str) -> dict[str, Any]:
        plan_file = store.project_dir(pid) / "render_plan.json"
        if not plan_file.exists():
            raise HTTPException(status_code=404, detail="尚未生成渲染计划")
        return json.loads(plan_file.read_text(encoding="utf-8"))

    return app


app = create_app()
