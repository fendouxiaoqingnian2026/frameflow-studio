"""接口层单测：用临时目录 + Mock provider，不碰真模型."""
from __future__ import annotations

import tempfile
import unittest

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.providers.registry import build

BRIEF = "做一款能把一句话变成成片的免费视频软件，60 秒，8 个镜头。"


class TestApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(root=self.tmp.name, providers=build(force_mock=True)))

    def tearDown(self):
        self.tmp.cleanup()

    def test_health_reports_providers(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["ok"])
        caps = {p["capability"] for p in body["providers"]}
        self.assertEqual(caps, {"llm", "image", "video", "tts"})

    def test_storyboard_then_commands(self):
        self.assertEqual(self.client.post("/api/projects", json={"id": "t1", "title": "测试"}).status_code, 201)
        resp = self.client.post("/api/projects/t1/storyboard", json={"brief": BRIEF, "total_duration": 60, "shot_count": 8})
        self.assertEqual(resp.status_code, 200, resp.text)
        sb = resp.json()["storyboard"]
        self.assertEqual(len(sb["shots"]), 8)
        self.assertAlmostEqual(sum(s["duration"] for s in sb["shots"]), 60.0, places=2)

        cmds = self.client.get("/api/projects/t1/render/commands")
        self.assertEqual(cmds.status_code, 200)
        self.assertFalse(cmds.json()["ready"])

    def test_unknown_project_404(self):
        self.assertEqual(self.client.get("/api/projects/nope").status_code, 404)


if __name__ == "__main__":
    unittest.main()
