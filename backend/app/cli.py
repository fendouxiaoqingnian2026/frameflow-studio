"""命令行：不想开浏览器也能跑完整链路.

  python -m app.cli init <id> --brief "..." [--duration 60] [--shots 8]
  python -m app.cli run <id> [--to images|clips|voice|render] [--force]
  python -m app.cli render <id>
  python -m app.cli status <id>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core.models import Stage
from .providers.registry import build
from .services.pipeline import Pipeline
from .services.store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser("frameflow", description="FrameFlow Studio 命令行")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="建项目并生成分镜")
    p_init.add_argument("pid")
    p_init.add_argument("--brief", required=True)
    p_init.add_argument("--duration", type=float, default=60.0)
    p_init.add_argument("--shots", type=int, default=8)
    p_init.add_argument("--force", action="store_true")

    p_run = sub.add_parser("run", help="执行阶段")
    p_run.add_argument("pid")
    p_run.add_argument("--to", default="render", choices=["character", "images", "clips", "voice", "render"])
    p_run.add_argument("--force", action="store_true")

    p_render = sub.add_parser("render", help="重新剪辑合成")
    p_render.add_argument("pid")

    p_status = sub.add_parser("status", help="看项目状态")
    p_status.add_argument("pid")

    args = parser.parse_args(argv)
    store = Store()
    pipe = Pipeline(build(), store)

    if args.cmd == "init":
        sb = pipe.stage_storyboard(args.pid, args.brief, args.duration, args.shots, overwrite=args.force)
        print(f"分镜完成：{len(sb.shots)} 个镜头，总时长 {sb.total_duration:.2f}s")
        print(f"目录：{store.project_dir(args.pid)}")
        return 0

    if args.cmd == "run":
        if not store.has_storyboard(args.pid):
            print("没有分镜，先跑 init", file=sys.stderr)
            return 2
        order = ["character", "images", "clips", "voice", "render"]
        for stage in order[: order.index(args.to) + 1]:
            print(f"== {stage}")
            if stage == "render":
                pipe.stage_render(args.pid)
            else:
                report = getattr(pipe, f"stage_{stage}")(args.pid, force=args.force)
                print(f"   ok={len(report.ok)} failed={len(report.failed)}")
        print("完成")
        return 0

    if args.cmd == "render":
        plan = pipe.stage_render(args.pid)
        print(json.dumps({k: plan[k] for k in ("final", "duration", "ready", "missing")}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "status":
        view = store.view(args.pid)
        meta = view["meta"]
        print(f"项目：{meta['title']}（{meta['id']}）  阶段：{meta['stage']}")
        if view["storyboard"]:
            sb = view["storyboard"]
            print(f"镜头：{len(sb['shots'])}  总时长：{sum(s['duration'] for s in sb['shots']):.2f}s")
        print(f"首帧 {len(view['files']['frames'])} / 片段 {len(view['files']['clips'])} / 配音 {len(view['files']['voice'])} / 成片 {view['files']['has_final']}")
        for issue in view["issues"]:
            print(f"  [{issue['level']}] {issue['shot']}: {issue['msg']}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
