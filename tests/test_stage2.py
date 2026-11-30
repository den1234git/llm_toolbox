# -*- coding: utf-8 -*-
"""第2段（見る・聞く・話す）。エンジンは偽物（小さな Python）で代わりをさせる。"""
import base64
import sys
import unittest
from unittest import mock

from helpers import TempBox

from llm_toolbox import config, registry

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

FAKE_TTS = [sys.executable, "-c",
            "import sys,pathlib; t=pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'); "
            "pathlib.Path(sys.argv[2]).write_bytes(b'RIFF'+b'0'*200)", "{text_file}", "{out}"]
FAKE_STT = [sys.executable, "-c",
            "import sys,pathlib; pathlib.Path(sys.argv[1]+'.txt').write_text('こんにちは', encoding='utf-8')", "{out}"]
FAIL_CMD = [sys.executable, "-c", "import sys; sys.exit(3)"]


class SensesTest(unittest.TestCase):
    def box(self, cfg):
        b = TempBox(cfg)
        b.__enter__()
        self.addCleanup(b.__exit__)
        registry.reload()
        self.addCleanup(registry.reload)
        ws = config.data_dir("workspace")
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def test_not_registered_without_engine(self):
        self.box({})
        names = set(registry.tools())
        self.assertFalse({"look_image", "speak", "transcribe"} & names)

    def test_look_image(self):
        ws = self.box({"vision": {"url": "http://127.0.0.1:1"}})
        (ws / "a.png").write_bytes(PNG)
        fake = mock.Mock()
        fake.json.return_value = {"choices": [{"message": {"content": "白い点です"}}]}
        fake.raise_for_status.return_value = None
        with mock.patch("requests.post", return_value=fake) as m:
            r = registry.call_tool("t", "look_image", {"path": "a.png", "question": "何？"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["result"]["answer"], "白い点です")
        content = m.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/png;base64,"))
        (ws / "a.txt").write_text("x")
        self.assertFalse(registry.call_tool("t", "look_image", {"path": "a.txt"})["ok"])
        self.assertFalse(registry.call_tool("t", "look_image", {"path": "../x.png"})["ok"])

    def test_speak_with_command(self):
        self.box({"speak": {"kind": "command", "cmd": FAKE_TTS, "voices": ["v1"], "voice": "v1"}})
        r = registry.call_tool("t", "speak", {"text": "おはよう", "name": "../../evil"})
        self.assertTrue(r["ok"], r)
        out = config.data_dir() / r["result"]["audio"]
        self.assertTrue(out.exists())
        self.assertIn(config.data_dir("audio").resolve(), out.resolve().parents)
        self.assertFalse(registry.call_tool("t", "speak", {"text": "x", "voice": "rm -rf /"})["ok"])
        self.assertFalse(registry.call_tool("t", "speak", {"text": "あ" * 3000})["ok"])

    def test_transcribe_with_command(self):
        ws = self.box({"transcribe": {"kind": "command", "cmd": FAKE_STT}})
        (ws / "r.wav").write_bytes(b"RIFF" + b"0" * 100)
        r = registry.call_tool("t", "transcribe", {"path": "r.wav"})
        self.assertEqual(r["result"]["text"], "こんにちは")

    def test_engine_failure_is_reported(self):
        ws = self.box({"transcribe": {"kind": "command", "cmd": FAIL_CMD}})
        (ws / "r.wav").write_bytes(b"RIFF")
        r = registry.call_tool("t", "transcribe", {"path": "r.wav"})
        self.assertFalse(r["ok"])
        self.assertIn("終了コード 3", r["error"])


HTML = """<html><head><title>テスト</title></head><body>
<p id=c>押した回数 0</p>
<button onclick="n=(window.n||0)+1; document.getElementById('c').innerText='押した回数 '+n">押す</button>
<input id=t placeholder="名前"><a href="https://example.com/">外へ</a></body></html>"""


@unittest.skipUnless(__import__("importlib").util.find_spec("playwright"), "playwright なし")
class BrowserTest(unittest.TestCase):
    def test_open_click_type_and_stay_inside(self):
        b = TempBox({})
        b.__enter__()
        self.addCleanup(b.__exit__)
        registry.reload()
        self.addCleanup(registry.reload)
        ws = config.data_dir("workspace")
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "g.html").write_text(HTML, encoding="utf-8")
        call = lambda tool, args: registry.call_tool("t", tool, args)  # noqa: E731
        try:
            r = call("browser_open", {"path": "g.html"})
            if not r["ok"] and "Executable" in r["error"]:
                self.skipTest("chromium が入っていない")
            self.assertTrue(r["ok"], r)
            st = r["result"]
            self.assertEqual(st["title"], "テスト")
            btn = next(i for i in st["items"] if i["label"] == "押す")
            st = call("browser_click", {"id": btn["id"]})["result"]
            self.assertIn("押した回数 1", st["text"])
            inp = next(i for i in st["items"] if i["tag"] == "input")
            self.assertTrue(call("browser_type", {"id": inp["id"], "value": "太郎"})["ok"])
            self.assertTrue(call("browser_screenshot", {})["ok"])
            self.assertFalse(call("browser_open", {"url": "https://example.com/"})["ok"])   # 外へは出ない
            self.assertFalse(call("browser_open", {"path": "../x.html"})["ok"])
        finally:
            call("browser_close", {})


if __name__ == "__main__":
    unittest.main()
