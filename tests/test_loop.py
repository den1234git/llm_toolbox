# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from helpers import TempBox

from llm_toolbox import loop
from llm_toolbox.loop import run_loop


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.box = TempBox().__enter__()

    def tearDown(self):
        self.box.__exit__()

    def test_pass_on_second_round(self):
        r = run_loop("t1", make=lambda t: "draft",
                     check=lambda a, t: {"ok": a == "fixed", "problems": [] if a == "fixed" else ["未修正"]},
                     fix=lambda a, p, t: "fixed", save=False)
        self.assertEqual((r["status"], r["rounds_used"]), ("passed", 2))

    def test_gives_up_at_cap(self):
        r = run_loop("t2", make=lambda t: "x", check=lambda a, t: {"ok": False, "problems": ["常に不合格"]},
                     fix=lambda a, p, t: a + "x", max_rounds=3, save=False)
        self.assertEqual((r["status"], r["rounds_used"]), ("gave_up", 3))

    def test_hard_cap_is_5(self):
        r = run_loop("t3", make=lambda t: "x", check=lambda a, t: {"ok": False, "problems": ["NG"]},
                     fix=lambda a, p, t: a + "x", max_rounds=99, save=False)
        self.assertEqual((r["rounds_used"], r["rounds_cap"]), (5, 5))

    def test_make_error_is_failed(self):
        def boom(t):
            raise RuntimeError("壊れた")
        r = run_loop("t4", make=boom, check=lambda a, t: {"ok": True}, fix=lambda a, p, t: a, save=False)
        self.assertEqual(r["status"], "failed")

    def test_check_error_counts_as_problem(self):
        calls = {"n": 0}

        def flaky(a, t):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ValueError("一時的な失敗")
            return {"ok": True, "problems": []}
        r = run_loop("t5", make=lambda t: "x", check=flaky, fix=lambda a, p, t: "y", save=False)
        self.assertEqual((r["status"], r["rounds_used"]), ("passed", 2))

    def test_empty_fix_stops(self):
        r = run_loop("t6", make=lambda t: "x", check=lambda a, t: {"ok": False, "problems": ["NG"]},
                     fix=lambda a, p, t: "", save=False)
        self.assertEqual(r["status"], "gave_up")
        self.assertIn("直す段", r["reason"])

    def test_bad_check_shape_is_not_pass(self):
        r = run_loop("t7", make=lambda t: "x", check=lambda a, t: "ok", fix=lambda a, p, t: "y",
                     max_rounds=1, save=False)
        self.assertEqual(r["status"], "gave_up")

    def test_save_stays_inside_data_dir(self):
        r = run_loop("t8", make=lambda t: "x", check=lambda a, t: {"ok": True}, fix=lambda a, p, t: a,
                     name="x/../../evil", save=True)
        p = Path(r["saved_to"])
        self.assertTrue(p.exists())
        self.assertIn(loop.result_dir().resolve(), p.resolve().parents)


if __name__ == "__main__":
    unittest.main()
