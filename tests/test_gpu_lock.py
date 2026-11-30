# -*- coding: utf-8 -*-
"""gpu_lock の順番の決まり（一時フォルダだけを使う。GPU・モデルには触らない）。"""
import os
import unittest

from helpers import TempBox

from llm_toolbox import gpu_lock


class GpuLockTest(unittest.TestCase):
    def test_selftest(self):
        old = os.environ.get("GPU_LOCK_DIR")
        try:
            with TempBox():
                self.assertEqual(gpu_lock.selftest(), 0)
        finally:
            if old is None:
                os.environ.pop("GPU_LOCK_DIR", None)
            else:
                os.environ["GPU_LOCK_DIR"] = old


if __name__ == "__main__":
    unittest.main()
