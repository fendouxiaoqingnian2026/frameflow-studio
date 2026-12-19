"""核心层单测：不依赖网络、GPU、FastAPI，纯标准库.

  cd backend && python -m unittest discover -s tests -v
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.core import storyboard as sb_io
from app.core import subtitle as sub
from app.core.models import CharacterBible, Shot, Stage
from app.core.render_plan import build_plan, to_shell, transition_durations, xfade_graph, normalize_step
from app.core.timing import layout, normalize_frames, normalize_durations


MINIMAL = {
    "project": {"id": "t", "title": "测试片", "total_duration": 10, "fps": 30},
    "character": {
        "id": "alan",
        "name": "阿岚",
        "identity_lock": {"face": "方形脸", "hair": "黑色短发"},
        "wardrobe": "灰针织衫",
        "seed": 7,
    },
    "shots": [
        {"id": "S01", "duration": 4, "prompt": "夜晚街道，中景，缓推", "vo": "第一句话，长度适中。", "transition_out": "cross_dissolve"},
        {"id": "S02", "duration": 6, "prompt": "室内，特写，固定", "vo": "第二句话。", "transition_in": "cross_dissolve"},
    ],
}


class TestTiming(unittest.TestCase):
    def test_total_frames_exact(self):
        frames = normalize_frames([1, 1, 1, 1, 1, 1], 30.0, 30)
        self.assertEqual(sum(frames), 900)

    def test_min_shot_floor(self):
        frames = normalize_frames([0.1, 10, 10], 15.0, 30, min_shot=2.5)
        self.assertTrue(all(f >= 75 for f in frames), frames)
        self.assertEqual(sum(frames), 450)

    def test_normalize_durations_roundtrip(self):
        durs = normalize_durations([3, 3, 3], 10.0, 30)
        self.assertAlmostEqual(sum(durs), 10.0, places=3)

    def test_layout_contiguous(self):
        shots = layout(
            [Shot(id="S01", index=1, duration=4, prompt="a"),
             Shot(id="S02", index=2, duration=5, prompt="b"),
             Shot(id="S03", index=3, duration=6, prompt="c")],
            fps=30,
        )
        self.assertEqual([s.start for s in shots], [0.0, 4.0, 9.0])
        self.assertEqual(shots[-1].end, 15.0)
        self.assertEqual([s.frames for s in shots], [120, 150, 180])


class TestSubtitle(unittest.TestCase):
    def test_split_max_length(self):
        text = "这是一句非常长的中文台词，用来测试字幕断句是否会把句子切得太长，从而超出安全区域。"
        lines = sub.split_cjk(text, max_chars=14)
        self.assertTrue(lines)
        for line in lines:
            self.assertLessEqual(len(line), 14, line)

    def test_split_keeps_punctuation_only_at_end(self):
        lines = sub.split_cjk("打开软件，导入文案，生成分镜。", max_chars=10)
        self.assertTrue(all(not line.endswith("·") for line in lines))

    def test_cues_within_shot(self):
        long_line = "第一镜的台词比较长，需要分成两到三行，这样才不会超出字幕安全区域，也不会一屏堆满字。"
        shots = layout(
            [Shot(id="S01", index=1, duration=5, prompt="a", subtitle=long_line),
             Shot(id="S02", index=2, duration=5, prompt="b", subtitle="第二镜的台词。")],
            fps=30,
        )
        cues = sub.build_cues(shots)
        self.assertGreaterEqual(len(cues), 3)
        for cue in cues:
            self.assertGreater(cue.end, cue.start)
            self.assertLessEqual(cue.end, 10.0 + 1e-6)
            self.assertLessEqual(len(cue.text), 18)
        self.assertEqual([c.index for c in cues], list(range(1, len(cues) + 1)))
        for prev, nxt in zip(cues, cues[1:]):
            self.assertGreaterEqual(nxt.start, prev.start)

    def test_srt_time_format(self):
        self.assertEqual(sub.format_srt_time(3661.5), "01:01:01,500")
        self.assertEqual(sub.format_srt_time(0), "00:00:00,000")

    def test_ass_header(self):
        cues = [sub.Cue(index=1, start=0.0, end=1.0, text="字幕")]
        text = sub.to_ass(cues, play_res=(1920, 1080))
        self.assertIn("[V4+ Styles]", text)
        self.assertIn("PlayResX: 1920", text)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:01.00", text)


class TestStoryboard(unittest.TestCase):
    def test_parse_normalizes_to_target(self):
        sb = sb_io.parse(MINIMAL)
        self.assertEqual(len(sb.shots), 2)
        self.assertAlmostEqual(sb.total_duration, 10.0, places=3)
        self.assertEqual(sb.shots[0].start, 0.0)
        self.assertAlmostEqual(sb.shots[1].start, sb.shots[0].end, places=4)

    def test_identity_clause_contains_locks(self):
        sb = sb_io.parse(MINIMAL)
        clause = sb.character.identity_clause()
        self.assertIn("阿岚", clause)
        self.assertIn("方形脸", clause)
        self.assertIn("灰针织衫", clause)

    def test_missing_shots_raises(self):
        with self.assertRaises(sb_io.StoryboardError):
            sb_io.parse({"project": {}, "shots": []})

    def test_duplicate_id_raises(self):
        bad = {"project": {}, "shots": [
            {"id": "S01", "duration": 3, "prompt": "a"},
            {"id": "S01", "duration": 3, "prompt": "b"},
        ]}
        with self.assertRaises(sb_io.StoryboardError):
            sb_io.parse(bad)

    def test_validate_flags_fast_speech(self):
        shot = Shot(id="S01", index=1, duration=2.0, prompt="a", subtitle="一字" * 30)
        shot.start, shot.end, shot.frames = 0.0, 2.0, 60
        sb = sb_io.Storyboard(schema_version="1.0", project=sb_io.parse(MINIMAL).project, character=None, shots=[shot])
        issues = sb_io.validate(sb)
        self.assertTrue(any(i["level"] == "error" and "语速" in i["msg"] for i in issues))


class TestRenderPlan(unittest.TestCase):
    def _sb(self):
        return sb_io.parse(MINIMAL)

    def test_transition_first_is_zero(self):
        sb = self._sb()
        tds = transition_durations(sb.shots, 0.5)
        self.assertEqual(tds[0], 0.0)
        self.assertGreater(tds[1], 0.0)

    def test_xfade_total_equals_timeline(self):
        sb = self._sb()
        tds = transition_durations(sb.shots, 0.5)
        graph, last, total = xfade_graph(sb.shots, tds)
        self.assertIn("xfade=transition=dissolve", graph)
        self.assertAlmostEqual(total, sb.shots[-1].end, places=3)
        self.assertEqual(last, "x1")

    def test_build_plan_with_assets(self):
        sb = self._sb()
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "frames").mkdir()
            for shot in sb.shots:
                (d / "frames" / f"{shot.id}.png").write_bytes(b"x")
            plan = build_plan(sb, d, burn_subtitles=True, bgm_rel=None)
            self.assertTrue(plan["ready"])
            self.assertAlmostEqual(plan["duration"], sb.shots[-1].end, places=3)
            names = [s["name"] for s in plan["steps"]]
            self.assertEqual(names, ["normalize_S01", "normalize_S02", "concat_xfade", "burn_and_mix"])
            self.assertIn("-frames:v", plan["steps"][0]["argv"])
            self.assertIn("-vf", plan["steps"][3]["argv"])

    def test_build_plan_without_assets_not_ready(self):
        sb = self._sb()
        with tempfile.TemporaryDirectory() as tmp:
            plan = build_plan(sb, tmp, bgm_rel=None)
            self.assertFalse(plan["ready"])
            self.assertEqual(sorted(plan["missing"]), ["S01", "S02"])

    def test_to_shell_quotes_spaces(self):
        self.assertEqual(to_shell(["ffmpeg", "-vf", "a b"]), "ffmpeg -vf 'a b'")

    def test_still_uses_single_frame_input(self):
        shot = Shot(id="S01", index=1, duration=2, prompt="a")
        shot.frames, shot.start, shot.end = 60, 0.0, 2.0
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "S01.png"
            src.write_bytes(b"x")
            step = normalize_step(shot, src, Path(tmp) / "o.mp4", 1920, 1080, 30)
            self.assertEqual(step["argv"][1], "-y")
            self.assertNotIn("-loop", step["argv"])
            self.assertIn("-frames:v", step["argv"])


class TestStage(unittest.TestCase):
    def test_stage_order(self):
        self.assertTrue(Stage.RENDERED.at_least(Stage.STORYBOARD_READY))
        self.assertFalse(Stage.CREATED.at_least(Stage.VOICE_READY))


if __name__ == "__main__":
    unittest.main()
