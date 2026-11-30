# -*- coding: utf-8 -*-
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempBox

from llm_toolbox import registry
from llm_toolbox.tools import translate as tr

CFG = {"llm": {"default_model": "m1", "models": {"m1": "model-one:latest"}},
       "translate": {"max_chars": 50}}


class TranslateArgsTest(unittest.TestCase):
    def setUp(self):
        self.box = TempBox(CFG).__enter__()

    def tearDown(self):
        self.box.__exit__()

    def raises(self, args):
        try:
            tr.check_args(args)
            return False
        except ValueError:
            return True

    def test_args(self):
        self.assertTrue(self.raises({"text": "  "}))
        self.assertTrue(self.raises({"text": "あ" * 51}))            # 上限を超えたら切らずに弾く
        self.assertTrue(self.raises({"text": "x", "src": "fr", "tgt": "en"}))
        self.assertTrue(self.raises({"text": "x", "src": "en", "tgt": "en"}))
        self.assertTrue(self.raises({"text": "x", "engine": "rm -rf"}))
        self.assertFalse(self.raises({"text": "x", "engine": "m1"}))
        self.assertFalse(self.raises({"text": "x"}))                  # 既定は llm.default_model

    def test_save_stays_inside(self):
        p = Path(tr.save("../../evil", {"x": 1}))
        self.assertIn(tr.out_dir().resolve(), p.resolve().parents)

    def test_translate_via_registry_with_fake_llm(self):
        with mock.patch("llm_toolbox.llm.call", return_value="Hello world") as m:
            r = registry.call_tool("t", "translate", {"text": "こんにちは世界"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["result"]["translation"], "Hello world")
        self.assertEqual(m.call_args[0][0], "model-one:latest")

    def test_loop_fixes_first_attempt(self):
        replies = iter(["Hello せかい", "Hello world"])
        with mock.patch("llm_toolbox.llm.call", side_effect=lambda *a, **k: next(replies)):
            r = tr.run_translate_loop({"text": "こんにちは世界"})
        self.assertEqual((r["status"], r["artifact"]), ("passed", "Hello world"))


class MechanicalCheckTest(unittest.TestCase):
    def test_checks(self):
        mp = tr.mechanical_problems
        self.assertEqual(mp("バスが3台来た。", "3 buses came.", "en"), [])
        self.assertEqual(mp("本日11月30日、バスが3台出発しました。",
                            "Today, November 30th, three buses departed.", "en"), [])
        self.assertTrue(any("「3」" in x for x in mp("3台と13台", "13 and some", "en")))
        self.assertTrue(any("金曜" in x for x in mp("Submit by Friday.", "フリデイまでに提出", "ja")))
        self.assertEqual(mp("Submit by Friday.", "金曜日までに提出してください。", "ja"), [])
        self.assertTrue(any("数字" in x for x in mp("2026年11月30日", "Today", "en")))
        self.assertTrue(any("ひらがな" in x for x in mp("こんにちは世界", "Hello せかい", "en")))
        self.assertTrue(any("日本語" in x for x in mp("Hello world", "Hello world", "ja")))
        self.assertEqual(mp("abc", "  ", "ja"), ["訳が空です"])


if __name__ == "__main__":
    unittest.main()
