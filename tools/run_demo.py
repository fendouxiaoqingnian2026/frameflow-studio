"""一键重建 demo 预览片：读 demo/storyboard.json → 跑完六阶段 → 输出 demo/preview.mp4.

  python tools/run_demo.py [--force] [--skip-render] [--no-bgm]

依赖：ffmpeg 在 PATH 上；pip install -r backend/requirements.txt
无 GPU / 无模型也能跑：图像与图生视频会降级为分镜占位板 + 2.5D 推拉。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("FRAMEFLOW_X264_PRESET", "veryfast")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core import storyboard as sb_io  # noqa: E402
from app.providers.registry import build  # noqa: E402
from app.services.pipeline import Pipeline  # noqa: E402
from app.services.store import Store  # noqa: E402

PROJECT = "demo-launch-60s"


def log(msg: str) -> None:
    print(f"\n=== {msg}", flush=True)


def make_bgm(path: Path, seconds: float) -> Path:
    """合成一段极简 A 小调垫音，避免版权问题。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    expr = "0.05*sin(2*PI*220*t)+0.04*sin(2*PI*261.63*t)+0.03*sin(2*PI*329.63*t)"
    argv = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"aevalsrc={expr}:s=48000:d={seconds + 4:.2f}",
        "-af", f"lowpass=f=1600,afade=t=in:st=0:d=3,afade=t=out:st={seconds:.2f}:d=4",
        "-c:a", "libmp3lame", "-b:a", "128k", str(path),
    ]
    subprocess.run(argv, check=True)
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="重建全部中间产物")
    ap.add_argument("--skip-render", action="store_true")
    ap.add_argument("--no-bgm", action="store_true")
    args = ap.parse_args()

    store = Store(ROOT / "projects")
    pipe = Pipeline(build(), store)

    log("1/6 读入分镜")
    sb = sb_io.load(ROOT / "demo" / "storyboard.json")
    store.ensure(PROJECT, sb.project.title)
    d = store.project_dir(PROJECT)
    sb.project.id = PROJECT
    store.save_storyboard(PROJECT, sb)
    print(f"{sb.project.title}：{len(sb.shots)} 镜 / {sb.total_duration:.2f}s / {sb.project.width}×{sb.project.height}")

    if not args.no_bgm:
        log("BGM")
        make_bgm(d / "audio" / "bgm.mp3", sb.total_duration)

    log("2/6 角色基准")
    print(pipe.stage_character(PROJECT, force=args.force).to_dict()["ok"])

    log("3/6 首帧")
    r = pipe.stage_images(PROJECT, force=args.force)
    print(f"ok={r.ok} failed={r.failed}")

    log("4/6 图生视频（2.5D）")
    r = pipe.stage_clips(PROJECT, force=args.force)
    print(f"ok={r.ok} failed={r.failed}")

    log("5/6 配音 + 字幕")
    r = pipe.stage_voice(PROJECT, force=args.force)
    print(f"provider={r.provider} ok={len(r.ok)} failed={r.failed}")
    srt, ass = pipe.stage_subtitles(PROJECT)
    print(f"{srt.name} / {ass.name}")

    if args.skip_render:
        print("\n跳过渲染")
        return 0

    log("6/6 剪辑合成")
    plan = pipe.stage_render(PROJECT)
    final = Path(plan["final"])
    if not final.exists():
        print("渲染未产出成片", file=sys.stderr)
        return 1

    out = ROOT / "demo" / "preview.mp4"
    shutil.copy2(final, out)
    size_mb = out.stat().st_size / 1024 / 1024
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size", "-of", "default=nw=1", str(out)],
        capture_output=True, text=True,
    )
    print(f"\n成片：{out}\n{size_mb:.1f} MB\n{probe.stdout.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
