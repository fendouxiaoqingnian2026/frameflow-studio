"""流水线：文案 → 分镜 → 角色基准 → 图生视频 → 配音字幕 → 剪辑合成.

每个 stage 都可单独重跑（force），只重建受影响的产物；中间产物全部落盘，
所以任何一步都能人工接替、单改、回滚。
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from ..core import storyboard as sb_io
from ..core import subtitle as sub
from ..core import render_plan
from ..core.models import Stage, StageReport, Storyboard
from ..providers.registry import Providers
from .store import Store

SYSTEM_PROMPT = """你是资深广告导演兼分镜师。把一句产品文案扩成可执行的分镜表。
要求：
1. 每个镜头只承载一个视觉信息，频道 3-8 秒；
2. 画面提示词要具体到景别、光线、构图、情绪，避免空词；
3. 台词口语化，一句不超过 18 字，符合 4.2 字/秒的语速；
4. 角色只写一个主角，并给出可锁定的身份特征；
5. 只输出 JSON，不要任何解释文字。"""

SCHEMA_HINT = """{
  "project": {"title": "...", "logline": "...", "total_duration": 60, "aspect_ratio": "16:9", "width": 1920, "height": 1080, "fps": 30, "language": "zh-CN"},
  "character": {"id": "alan", "name": "阿岚", "role": "主角", "identity_lock": {"age": "", "face": "", "hair": "", "skin": ""}, "wardrobe": "", "props": [], "palette": [], "lens": "", "style": "", "seed": 20260101, "negative_prompt": ""},
  "shots": [{"id": "S01", "duration": 6, "shot_size": "中景", "camera": "缓推", "scene": "", "prompt": "", "vo": "", "subtitle": "", "transition_in": "cut", "transition_out": "cut", "character_state": ""}]
}"""


class Pipeline:
    def __init__(self, providers: Providers, store: Store | None = None) -> None:
        self.p = providers
        self.store = store or Store()

    # ---------------------------------------------------------- 1 文案→分镜
    def stage_storyboard(
        self,
        pid: str,
        brief: str,
        total_duration: float = 60.0,
        shot_count: int = 8,
        overwrite: bool = False,
    ) -> Storyboard:
        d = self.store.ensure(pid, title=pid)
        if self.store.has_storyboard(pid) and not overwrite:
            return self.store.storyboard(pid)

        t0 = time.time()
        user = (
            f"产品文案：{brief}\n"
            f"总时长：{total_duration} 秒；镜头数：{shot_count} 个。\n"
            f"请输出 {shot_count} 个镜头，总时长严格等于 {total_duration} 秒。"
        )
        raw = self.p.llm.chat_json(SYSTEM_PROMPT, user, SCHEMA_HINT)
        sb = sb_io.parse(raw, normalize=True)
        sb.project.id = pid
        self.store.save_storyboard(pid, sb)

        # 人读版文案稿
        script_lines = [f"# {sb.project.title} · 旁白稿", ""]
        for s in sb.shots:
            script_lines.append(f"[{_tc(s.start)} – {_tc(s.end)}] {s.vo}")
        (d / "script.md").write_text("\n".join(script_lines) + "\n", encoding="utf-8")

        self.store.set_stage(pid, Stage.STORYBOARD_READY)
        self._note(pid, "storyboard", getattr(self.p.llm, "name", "mock"), t0, ok=[s.id for s in sb.shots])
        return sb

    # ---------------------------------------------------------- 2 角色基准
    def stage_character(self, pid: str, force: bool = False) -> StageReport:
        sb = self.store.storyboard(pid)
        d = self.store.project_dir(pid)
        t0 = time.time()
        report = StageReport(stage=Stage.CHARACTER_READY, provider=getattr(self.p.image, "name", "mock"), elapsed_ms=0)
        if not sb.character:
            report.failed.append({"shot": "*", "msg": "分镜未定义角色基准"})
            return report

        out = d / "character" / f"{sb.character.id}_sheet.png"
        if force or not out.exists():
            prompt = f"{sb.character.identity_clause()}，角色定妆照，正面半身，{sb.character.lens}，{sb.character.style}，中性背景"
            self.p.image.txt2img(
                prompt=prompt,
                negative=sb.character.negative_prompt,
                seed=sb.character.seed,
                width=sb.project.width,
                height=sb.project.height,
                out=out,
            )
        report.ok.append(str(out)) if out.exists() else report.failed.append({"shot": "*", "msg": "基准图未生成"})
        report.elapsed_ms = int((time.time() - t0) * 1000)
        self.store.save_report(pid, report)
        self.store.set_stage(pid, Stage.CHARACTER_READY)
        return report

    # ---------------------------------------------------------- 3 图生图（首帧）
    def stage_images(self, pid: str, force: bool = False) -> StageReport:
        sb = self.store.storyboard(pid)
        d = self.store.project_dir(pid)
        t0 = time.time()
        report = StageReport(stage=Stage.IMAGES_READY, provider=getattr(self.p.image, "name", "mock"), elapsed_ms=0)
        refs = []
        if sb.character:
            sheet = d / "character" / f"{sb.character.id}_sheet.png"
            if sheet.exists():
                refs = [sheet]

        for shot in sb.shots:
            out = d / "frames" / f"{shot.id}.png"
            if out.exists() and not force:
                report.ok.append(shot.id)
                continue
            identity = sb.character.identity_clause() if sb.character else ""
            prompt = "，".join(x for x in [shot.prompt, shot.character_state, identity] if x)
            try:
                self.p.image.txt2img(
                    prompt=prompt,
                    negative=shot.negative_prompt,
                    seed=shot.seed,
                    width=sb.project.width,
                    height=sb.project.height,
                    out=out,
                    reference_images=refs or None,
                )
                report.ok.append(shot.id)
            except Exception as exc:  # noqa: BLE001
                report.failed.append({"shot": shot.id, "msg": f"{type(exc).__name__}: {exc}"})
        report.elapsed_ms = int((time.time() - t0) * 1000)
        self.store.save_report(pid, report)
        if not report.failed:
            self.store.set_stage(pid, Stage.IMAGES_READY)
        return report

    # ---------------------------------------------------------- 4 图生视频
    def stage_clips(self, pid: str, force: bool = False) -> StageReport:
        sb = self.store.storyboard(pid)
        d = self.store.project_dir(pid)
        t0 = time.time()
        report = StageReport(stage=Stage.CLIPS_READY, provider=getattr(self.p.video, "name", "mock"), elapsed_ms=0)
        for shot in sb.shots:
            frame = d / "frames" / f"{shot.id}.png"
            out = d / "clips" / f"{shot.id}.mp4"
            if out.exists() and not force:
                report.ok.append(shot.id)
                continue
            if not frame.exists():
                report.failed.append({"shot": shot.id, "msg": "缺少首帧，先跑 stage_images"})
                continue
            try:
                self.p.video.img2vid(
                    image=frame,
                    prompt=shot.prompt,
                    seed=shot.seed,
                    seconds=shot.duration,
                    out=out,
                    motion_scale=0.4 + min(0.6, len(shot.camera) / 10),
                )
                report.ok.append(shot.id)
            except Exception as exc:  # noqa: BLE001
                report.failed.append({"shot": shot.id, "msg": f"{type(exc).__name__}: {exc}"})
        report.elapsed_ms = int((time.time() - t0) * 1000)
        self.store.save_report(pid, report)
        if not report.failed:
            self.store.set_stage(pid, Stage.CLIPS_READY)
        return report

    # ---------------------------------------------------------- 5 配音
    def stage_voice(self, pid: str, force: bool = False) -> StageReport:
        sb = self.store.storyboard(pid)
        d = self.store.project_dir(pid)
        t0 = time.time()
        report = StageReport(stage=Stage.VOICE_READY, provider=getattr(self.p.tts, "name", "mock"), elapsed_ms=0)
        for shot in sb.shots:
            if not shot.vo.strip():
                continue
            out = d / "voice" / f"{shot.id}.mp3"
            if out.exists() and not force:
                report.ok.append(shot.id)
                continue
            try:
                self.p.tts.speak(shot.vo, out)
                report.ok.append(shot.id)
            except Exception as exc:  # noqa: BLE001
                report.failed.append({"shot": shot.id, "msg": f"{type(exc).__name__}: {exc}"})
        report.provider = getattr(self.p.tts, "name", "mock")
        report.elapsed_ms = int((time.time() - t0) * 1000)
        self.store.save_report(pid, report)
        self.store.set_stage(pid, Stage.VOICE_READY)
        return report

    # ---------------------------------------------------------- 6 字幕
    def stage_subtitles(self, pid: str) -> tuple[Path, Path]:
        sb = self.store.storyboard(pid)
        d = self.store.project_dir(pid)
        cues = sub.build_cues(sb.shots)
        srt_path = d / "subs" / "full.srt"
        ass_path = d / "subs" / "full.ass"
        srt_path.write_text(sub.to_srt(cues), encoding="utf-8")
        ass_path.write_text(sub.to_ass(cues, play_res=(sb.project.width, sb.project.height)), encoding="utf-8")
        return srt_path, ass_path

    # ---------------------------------------------------------- 7 剪辑合成
    def stage_render(self, pid: str, burn_subtitles: bool = True, bgm: bool = True) -> dict[str, Any]:
        sb = self.store.storyboard(pid)
        d = self.store.project_dir(pid)
        self.stage_subtitles(pid)
        t0 = time.time()
        plan = render_plan.build_plan(
            sb,
            d,
            burn_subtitles=burn_subtitles,
            bgm_rel="audio/bgm.mp3" if bgm else None,
        )
        (d / "render_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        if not plan["ready"]:
            return plan

        log: list[str] = []
        for step in plan["steps"]:
            if not step["argv"]:
                continue
            proc = subprocess.run(step["argv"], capture_output=True, text=True)
            log.append(f"[{step['name']}] rc={proc.returncode}")
            if proc.returncode != 0:
                raise RuntimeError(f"{step['name']} 失败:\n{proc.stderr[-2000:]}")
        (d / "out" / "render.log").write_text("\n".join(log) + "\n", encoding="utf-8")

        self.store.set_stage(pid, Stage.RENDERED)
        self._note(pid, "render", "ffmpeg", t0, ok=[plan["final"]])
        return plan

    # ---------------------------------------------------------- 一键
    def run_all(
        self,
        pid: str,
        brief: str,
        total_duration: float = 60.0,
        shot_count: int = 8,
        force: bool = False,
        progress: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        def say(stage: str, detail: str = "") -> None:
            if progress:
                progress(stage, detail)

        say("storyboard", "解析文案")
        self.stage_storyboard(pid, brief, total_duration, shot_count, overwrite=force)
        say("character", "生成角色基准")
        self.stage_character(pid, force=force)
        say("images", "生成首帧")
        self.stage_images(pid, force=force)
        say("clips", "图生视频")
        self.stage_clips(pid, force=force)
        say("voice", "配音")
        self.stage_voice(pid, force=force)
        say("subtitles", "切字幕")
        self.stage_subtitles(pid)
        say("render", "剪辑合成")
        plan = self.stage_render(pid)
        say("done", plan.get("final", ""))
        return plan

    # ---------------------------------------------------------- 内部
    def _note(self, pid: str, stage: str, provider: str, t0: float, ok: list[str]) -> None:
        report = StageReport(stage=Stage(stage) if stage in Stage._value2member_map_ else Stage.CREATED, provider=provider, elapsed_ms=int((time.time() - t0) * 1000), ok=ok)
        self.store.save_report(pid, report)
        meta = self.store.meta(pid)
        notes = list(meta.get("notes") or [])
        notes.append({"stage": stage, "provider": provider, "ms": report.elapsed_ms, "at": time.strftime("%H:%M:%S")})
        self.store.update_meta(pid, notes=notes[-40:], providers=self.p.report())


def _tc(seconds: float) -> str:
    m, s = divmod(int(round(max(0.0, seconds))), 60)
    return f"{m:02d}:{s:02d}"
