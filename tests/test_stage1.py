# -*- coding: utf-8 -*-
"""第1段の道具（読む・整える・記憶・ファイル操作・時間）。"""
import json
import unittest
import zipfile

from helpers import TempBox

from llm_toolbox import config, registry


class Base(unittest.TestCase):
    cfg: dict = {}

    def setUp(self):
        self.box = TempBox(self.cfg).__enter__()
        registry.reload()
        self.ws = config.data_dir("workspace")
        self.ws.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        registry.reload()
        self.box.__exit__()

    def ok(self, tool, args, caller="t"):
        r = registry.call_tool(caller, tool, args)
        self.assertTrue(r["ok"], r)
        return r["result"]

    def ng(self, tool, args):
        r = registry.call_tool("t", tool, args)
        self.assertFalse(r["ok"], r)
        return r["error"]


class FilesTest(Base):
    def test_read_write_list_search(self):
        self.ok("file_write", {"path": "a/メモ.txt", "text": "一行目\nりんごが3個\n三行目"})
        self.assertIn("もうあります", self.ng("file_write", {"path": "a/メモ.txt", "text": "x"}))
        r = self.ok("file_read", {"path": "a/メモ.txt", "start_line": 2, "end_line": 2})
        self.assertEqual((r["text"], r["total_lines"], r["path"]), ("りんごが3個", 3, "workspace:a/メモ.txt"))
        r = self.ok("dir_list", {"path": "a"})
        self.assertEqual([i["path"] for i in r["items"]], ["workspace:a/メモ.txt"])
        r = self.ok("text_search", {"query": "りんご"})
        self.assertEqual((r["count"], r["hits"][0]["line"]), (1, 2))
        self.ok("file_write", {"path": "a/メモ.txt", "text": "\n四行目", "append": True})
        self.assertEqual(self.ok("file_read", {"path": "a/メモ.txt"})["total_lines"], 4)

    def test_cp932_file_is_readable(self):
        (self.ws / "sjis.txt").write_bytes("日本語のファイル".encode("cp932"))
        r = self.ok("file_read", {"path": "sjis.txt"})
        self.assertEqual((r["text"], r["encoding"]), ("日本語のファイル", "cp932"))

    def test_cannot_leave_roots(self):
        for bad in ["../outside.txt", "a/../../x.txt", str(config.data_dir() / "tool_log.jsonl"), "C:/Windows/win.ini"]:
            self.ng("file_read", {"path": bad})
        self.ng("file_write", {"path": "../escape.txt", "text": "x"})

    def test_copy_move(self):
        self.ok("file_write", {"path": "x.txt", "text": "x"})
        self.ok("file_copy", {"src": "x.txt", "dst": "y.txt"})
        self.ng("file_copy", {"src": "x.txt", "dst": "y.txt"})          # 行き先があれば止まる
        self.ok("file_move", {"src": "y.txt", "dst": "sub/z.txt"})
        self.assertTrue((self.ws / "sub/z.txt").exists() and not (self.ws / "y.txt").exists())

    def test_delete_needs_two_steps_and_goes_to_trash(self):
        self.ok("file_write", {"path": "del.txt", "text": "x"})
        r = self.ok("file_delete", {"path": "del.txt"})
        self.assertEqual(r["status"], "needs_confirm")
        self.assertTrue((self.ws / "del.txt").exists())                 # 1回目では消えない
        self.ng("file_delete", {"path": "del.txt", "confirm": "wrong"})
        r2 = self.ok("file_delete", {"path": "del.txt", "confirm": r["confirm"]})
        self.assertEqual(r2["status"], "moved_to_trash")
        self.assertFalse((self.ws / "del.txt").exists())
        self.assertTrue((config.data_dir() / r2["trash"]).exists())     # ごみ箱にある
        self.ng("file_delete", {"path": ":", "confirm": "x"})

    def test_delete_guides_the_model_to_finish_both_steps(self):
        # 試験（2026-12-02）で、小さいモデルが札の所で止まって人に聞き返した。案内の文面を保つ
        from llm_toolbox import registry
        desc = registry.tools()["file_delete"]["description"]
        self.assertIn("聞き直さず", desc)
        self.assertIn("2段階", desc)
        self.ok("file_write", {"path": "g.txt", "text": "x"})
        r = self.ok("file_delete", {"path": "g.txt"})
        self.assertIn("まだ消えていません", r["note"])
        self.assertIn("聞き直さず", r["note"])
        self.assertIn(r["confirm"], r["note"])                          # 使う札そのものが文に入っている
        # 返り値に、そのまま呼べる2回目の形が入っている。それを写して呼べば、消える（札を取り違えない）
        nc = r["next_call"]
        self.assertEqual(nc["tool"], "file_delete")
        self.assertEqual(nc["args"]["confirm"], r["confirm"])
        done = self.ok("file_delete", nc["args"])
        self.assertEqual(done["status"], "moved_to_trash")
        self.assertFalse((self.ws / "g.txt").exists())

    def test_trash_is_one_step_and_verified(self):
        # 試験（2026-12-02, 各10回）で2段階の file_delete は成功 8/40、「消した」と偽る例が8件。1段の file_trash を用意
        from llm_toolbox import picker
        self.ok("file_write", {"path": "t.txt", "text": "x"})
        r = self.ok("file_trash", {"path": "t.txt"})
        self.assertEqual(r["status"], "moved_to_trash")
        self.assertTrue(r["verified_gone"])
        self.assertFalse((self.ws / "t.txt").exists())
        self.assertTrue((config.data_dir() / r["trash"]).exists())      # 戻せる
        self.ng("file_trash", {"path": "nothing.txt"})                  # 無い物はエラー
        self.ng("file_trash", {"path": ":"})                            # 根は不可
        picked = picker.pick("在庫/倉庫B.csv を消してください。")
        self.assertIn("file_trash", picked)                             # 普通の「消して」は1段の道具に当たる
        self.assertNotIn("file_delete", picked)

    def test_zip_and_hash(self):
        self.ok("file_write", {"path": "d/1.txt", "text": "one"})
        self.ok("file_write", {"path": "d/2.txt", "text": "two"})
        self.assertEqual(self.ok("zip_make", {"paths": ["d"], "out": "d.zip"})["files"], 2)
        self.assertEqual(self.ok("zip_list", {"path": "d.zip"})["count"], 2)
        self.assertEqual(self.ok("zip_extract", {"path": "d.zip", "dest": "out"})["files"], 2)
        self.assertEqual((self.ws / "out/d/1.txt").read_text(), "one")
        h = self.ok("file_hash", {"path": "d/1.txt"})["hash"]
        self.assertTrue(self.ok("file_hash", {"path": "d/1.txt", "expected": h.upper()})["match"])
        self.assertFalse(self.ok("file_hash", {"path": "d/1.txt", "expected": "00"})["match"])

    def test_zip_slip_is_refused(self):
        with zipfile.ZipFile(self.ws / "evil.zip", "w") as z:
            z.writestr("../../evil.txt", "x")
        self.assertIn("外へ出る", self.ng("zip_extract", {"path": "evil.zip", "dest": "e"}))


class NamedRootsTest(Base):
    def setUp(self):
        super().setUp()

    def test_named_roots(self):
        with TempBox({"files": {"roots": {"docs": "docs", "notes": "notes"}}}):
            registry.reload()
            self.ok("file_write", {"path": "docs:a.txt", "text": "x"})
            self.assertIn("根の名前", self.ng("file_read", {"path": "a.txt"}))
            self.assertEqual(self.ok("file_read", {"path": "docs:a.txt"})["path"], "docs:a.txt")
            self.ng("file_read", {"path": "notes:../docs/a.txt"})


class TextTest(Base):
    def test_format(self):
        r = self.ok("text_format", {"text": "  ＡＢＣ１２３  \n\n\n\nb\nb", "ops": ["nfkc", "strip", "squeeze_blank_lines", "dedupe_lines"]})
        self.assertEqual(r["text"], "ABC123\n\nb")
        self.ng("text_format", {"text": "x", "ops": ["rm"]})

    def test_convert_roundtrip(self):
        md = self.ok("convert", {"data": "名前,数\nりんご,3\nみかん,5", "from": "csv", "to": "markdown"})["data"]
        self.assertIn("| りんご | 3 |", md)
        js = json.loads(self.ok("convert", {"data": md, "from": "markdown", "to": "json"})["data"])
        self.assertEqual(js, [{"名前": "りんご", "数": "3"}, {"名前": "みかん", "数": "5"}])
        csv_ = self.ok("convert", {"data": json.dumps(js, ensure_ascii=False), "from": "json", "to": "csv"})["data"]
        self.assertEqual(csv_, "名前,数\nりんご,3\nみかん,5\n")
        (self.ws / "t.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.assertIn("| 1 | 2 |", self.ok("convert", {"path": "t.csv", "from": "csv", "to": "markdown"})["data"])

    def test_extract_and_diff(self):
        r = self.ok("text_extract", {"text": "電話 03-1234-5678 と 06-1111-2222", "pattern": r"\d+-\d+-\d+"})
        self.assertEqual(r["items"], ["03-1234-5678", "06-1111-2222"])
        self.assertEqual(self.ok("text_extract", {"text": "a,b,c", "split": ","})["count"], 3)
        d = self.ok("text_diff", {"a": "1\n2\n3", "b": "1\n2x\n3\n4"})
        self.assertEqual((d["added_lines"], d["removed_lines"], d["same"]), (2, 1, False))


class MemoryTest(Base):
    def test_memo_is_per_caller_and_shared(self):
        self.ok("memo_write", {"key": "好物", "text": "りんご", "tags": ["食"]}, caller="a")
        self.assertTrue(self.ok("memo_read", {"key": "好物"}, caller="a")["found"])
        self.assertFalse(self.ok("memo_read", {"key": "好物"}, caller="b")["found"])   # 他の子の物は見えない
        self.ok("memo_write", {"key": "決まり", "text": "削除は確認つき", "shared": True}, caller="a")
        self.assertEqual(self.ok("memo_read", {"key": "決まり"}, caller="b")["text"], "削除は確認つき")
        self.ok("memo_write", {"key": "好物", "text": "みかん"}, caller="a")              # 上書き
        self.assertEqual(self.ok("memo_read", {"key": "好物"}, caller="a")["text"], "みかん")
        self.assertEqual(self.ok("memo_search", {"query": "みかん"}, caller="a")["count"], 1)
        self.ok("memo_write", {"key": "好物", "forget": True}, caller="a")
        self.assertFalse(self.ok("memo_read", {"key": "好物"}, caller="a")["found"])

    def test_log_search(self):
        self.ok("calc", {"expr": "1+1"}, caller="kid")
        self.ng("calc", {"expr": ""})
        r = self.ok("log_search", {"tool": "calc", "ok": False})
        self.assertEqual(r["count"], 1)
        self.assertEqual(self.ok("log_search", {"caller": "kid"})["count"], 1)


class ClockTest(Base):
    def test_now_and_elapsed(self):
        r = self.ok("now", {"utc_offset": "+09:00"})
        self.assertEqual(r["utc_offset"], "+09:00")
        e = self.ok("elapsed", {"from": "2026-11-30 09:00", "to": "2026-12-01 12:10"})
        self.assertEqual((e["seconds"], e["text"]), (27 * 3600 + 600, "1日3時間10分0秒"))
        self.ng("elapsed", {"from": "きのう"})


if __name__ == "__main__":
    unittest.main()
