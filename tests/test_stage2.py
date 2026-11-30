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
NOISY_TTS = [sys.executable, "-c",
             "import sys,pathlib; sys.stderr.buffer.write(bytes([0x85, 0xff, 0x81])+'途中経過'.encode('utf-8')); "
             "pathlib.Path(sys.argv[1]).write_bytes(b'RIFF'+b'0'*200)", "{out}"]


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

    def test_unconfigured_engines_say_so(self):
        self.box({})
        from llm_toolbox import adapter
        for name in ("look_image", "speak", "transcribe"):
            self.assertIn(name, registry.tools())                 # 差し口は残る
            r = registry.call_tool("t", name, {"path": "x", "text": "x"})
            self.assertFalse(r["ok"])
            self.assertTrue(r["not_configured"])
            self.assertIn("未設定", r["error"])
            self.assertIn("docs/engines.md", r["error"])
            self.assertNotIn(name, registry.usable_tools())       # モデルに見せる一覧には出さない
            self.assertNotIn(f"- {name}：", adapter.tools_text())
        mcp = {t["name"]: t for t in registry.list_tools()}
        self.assertTrue(mcp["speak"]["description"].startswith("【未設定】"))

    def test_extension_examples_turn_tools_on(self):
        from pathlib import Path
        ext = Path(__file__).resolve().parents[1] / "examples" / "extensions"
        files = sorted(str(p) for p in ext.glob("*.json"))
        self.assertGreaterEqual(len(files), 5)
        self.box({"include": files})
        for name in ("transcribe", "speak", "look_image", "draw"):
            self.assertIsNone(registry.tools()[name]["setup"], name)
        self.assertEqual(config.load()["translate"]["default_engine"], "cat")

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

    def test_engine_with_odd_bytes_on_stderr(self):
        self.box({"speak": {"kind": "command", "cmd": NOISY_TTS}})
        r = registry.call_tool("t", "speak", {"text": "おはよう"})
        self.assertTrue(r["ok"], r)          # cp932 で読めない出力があっても止まらない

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
