# -*- coding: utf-8 -*-
"""テスト用: 一時フォルダに設定を作り、箱をそこに向ける（モデルも GPU も呼ばない）。"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from llm_toolbox import config  # noqa: E402


class TempBox:
    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or {}

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="toolbox_test_")
        self.dir = Path(self.tmp.name)
        p = self.dir / "toolbox.json"
        p.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        self.old = os.environ.get("TOOLBOX_CONFIG")
        os.environ["TOOLBOX_CONFIG"] = str(p)
        config.load(reload=True)
        return self

    def __exit__(self, *exc):
        if self.old is None:
            os.environ.pop("TOOLBOX_CONFIG", None)
        else:
            os.environ["TOOLBOX_CONFIG"] = self.old
        config.load(reload=True)
        self.tmp.cleanup()
