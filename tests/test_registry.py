# -*- coding: utf-8 -*-
import json
import sys
import unittest
from pathlib import Path

from helpers import TempBox

from llm_toolbox import adapter, config, registry


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.box = TempBox().__enter__()

    def tearDown(self):
        self.box.__exit__()

    def test_unknown_tool(self):
        r = registry.call_tool("t", "no_such_tool", {})
        self.assertFalse(r["ok"])

    def test_args_must_be_object(self):
        r = registry.call_tool("t", "count_text", ["x"])
        self.assertFalse(r["ok"])

    def test_error_becomes_ok_false_and_is_logged_without_body(self):
        r = registry.call_tool("t", "count_text", {"text": 123, "secret": "本文は残さない"})
        self.assertFalse(r["ok"])
        log = (config.data_dir() / "tool_log.jsonl").read_text(encoding="utf-8")
        self.assertIn('"tool": "count_text"', log)
        self.assertNotIn("本文は残さない", log)

    def test_list_tools_mcp_shape(self):
        items = registry.list_tools()
        names = {t["name"] for t in items}
        self.assertTrue({"calc", "date_calc", "count_text", "translate"} <= names)
        for t in items:
            self.assertEqual(set(t), {"name", "description", "inputSchema"})

    def test_duplicate_name_is_refused(self):
        registry.tools()
        with self.assertRaises(ValueError):
            registry.register("calc", lambda a: 1, "dup")

    def test_adapter_runs_tool_from_model_text(self):
        text = '計算します。\n```json\n{"tool": "calc", "args": {"expr": "2*(3+4)"}}\n```'
        out = adapter.run_tool_request("t", text)
        self.assertIn('"value": 14', out)
        self.assertIsNone(adapter.run_tool_request("t", "道具は使いません"))

    def test_tools_text_shows_examples(self):
        text = adapter.tools_text()
        self.assertIn('{"tool": "calc", "args": {"expr":', text)
        self.assertIn("道具を使わずに", text)

    def test_error_shows_correct_example(self):
        out = adapter.run_tool_request("t", '{"tool": "calc", "args": {"value": 1}}')
        self.assertIn("正しい呼び方の見本", out)
        self.assertIn('"expr"', out)

    def test_repeated_call_is_not_rerun_and_only_limits_tools(self):
        prompts = []
        replies = iter(['{"tool": "calc", "args": {"expr": "2+3"}}', '{"tool": "calc", "args": {"expr": "2+3"}}', "5です"])

        def ask(p):
            prompts.append(p)
            return next(replies)
        final = adapter.chat_with_tools("t", ask, "2たす3は？", only=["calc"])
        self.assertEqual(final, "5です")
        self.assertIn("同じ引数でもう一度", prompts[2])
        self.assertNotIn("count_text", prompts[0])
        out = adapter.run_tool_request("t", '{"tool": "count_text", "args": {"text": "x"}}', only=["calc"])
        self.assertIn("今は使えません", out)

    def test_picker(self):
        from llm_toolbox.picker import pick
        self.assertEqual(pick("1個1,280円の品を37個買った合計は？")[0], "calc")
        self.assertIn("count_text", pick("この文は何文字ですか"))
        self.assertIn("file_read", pick("議事録.txt を読んで"))
        self.assertEqual(pick("日本の首都はどこですか"), [])
        prompts = []
        final = adapter.chat_with_tools("t", lambda p: prompts.append(p) or "東京です", "日本の首都は？", only="auto")
        self.assertEqual(final, "東京です")
        self.assertNotIn("使える道具", prompts[0])

    def test_require_tool_rejects_answer_without_tool_once(self):
        prompts = []
        replies = iter(["クリア", '{"tool": "calc", "args": {"expr": "1+1"}}', "2です"])
        final = adapter.chat_with_tools("t", lambda p: prompts.append(p) or next(replies), "1+1は？",
                                        only=["calc"], require_tool=True)
        self.assertEqual(final, "2です")
        self.assertIn("まだ道具を1度も使っていません", prompts[1])

    def test_followup_keeps_original_question(self):
        prompts = []
        replies = iter(['{"tool": "calc", "args": {"expr": "2+3"}}', "答えは5です"])

        def ask(p):
            prompts.append(p)
            return next(replies)
        final = adapter.chat_with_tools("t", ask, "2たす3は？")
        self.assertEqual(final, "答えは5です")
        self.assertIn("2たす3は？", prompts[1])
        self.assertIn('"value": 5', prompts[1])


class PluginTest(unittest.TestCase):
    def test_plugin_module_registers_tool(self):
        plug_dir = Path(__file__).resolve().parent / "_plugin_tmp"
        plug_dir.mkdir(exist_ok=True)
        (plug_dir / "home_tools_example.py").write_text(
            "def register(r):\n    r.register('echo_home', lambda a: {'echo': a.get('x')}, 'echo', replace=True)\n",
            encoding="utf-8")
        sys.path.insert(0, str(plug_dir))
        try:
            with TempBox({"plugins": ["home_tools_example"]}):
                registry.reload()
                r = registry.call_tool("t", "echo_home", {"x": 1})
                self.assertEqual(r, {"ok": True, "result": {"echo": 1}})
        finally:
            sys.path.remove(str(plug_dir))
            registry.reload()
            for p in plug_dir.glob("*"):
                if p.is_file():
                    p.unlink()
            import shutil
            shutil.rmtree(plug_dir, ignore_errors=True)


class BasicToolsTest(unittest.TestCase):
    def setUp(self):
        self.box = TempBox().__enter__()

    def tearDown(self):
        self.box.__exit__()

    def call(self, tool, args):
        return registry.call_tool("t", tool, args)

    def test_calc(self):
        self.assertEqual(self.call("calc", {"expr": "１２×３＋1"})["result"]["value"], 37)
        self.assertEqual(self.call("calc", {"expr": "round(10/3, 2)"})["result"]["value"], 3.33)
        self.assertEqual(self.call("calc", {"expr": "1,000 * 3"})["result"]["value"], 3000)
        self.assertEqual(self.call("calc", {"expr": "1280 * 37 * 1.1"})["result"]["value"], 52096)

    def test_calc_refuses_code(self):
        for bad in ["__import__('os')", "open('x')", "(1).__class__", "9**9**9", "a"]:
            self.assertFalse(self.call("calc", {"expr": bad})["ok"], bad)

    def test_date_calc(self):
        r = self.call("date_calc", {"from": "2026-11-30", "to": "2026-12-25"})["result"]
        self.assertEqual(r["days"], 25)
        r = self.call("date_calc", {"from": "2026年11月30日", "add_days": 1})["result"]
        self.assertEqual(r["result"]["date"], "2026-12-01")
        self.assertEqual(r["from"]["weekday_ja"], "月")

    def test_count_text(self):
        r = self.call("count_text", {"text": "あい う\nえお"})["result"]
        self.assertEqual((r["chars"], r["lines"], r["chars_no_space"]), (7, 2, 5))


if __name__ == "__main__":
    unittest.main()
