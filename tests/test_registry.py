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
