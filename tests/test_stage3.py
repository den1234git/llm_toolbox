# -*- coding: utf-8 -*-
"""第3段（絵・3D の差し口）。エンジンは偽物の小さな Python で代わりをさせる。"""
import base64
import struct
import sys
import unittest
import zlib

from helpers import TempBox

from llm_toolbox import config, registry


def png(w, h):
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


PNG_B64 = base64.b64encode(png(64, 64)).decode()
FAKE_SD = [sys.executable, "-c",
           "import sys,base64,struct,zlib,pathlib\n"
           "w,h=int(sys.argv[2]),int(sys.argv[3])\n"
           "raw=b''.join(b'\\x00'+b'\\x00\\x00\\x00'*w for _ in range(h))\n"
           "c=lambda t,d: struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))\n"
           "pathlib.Path(sys.argv[1]).write_bytes(b'\\x89PNG\\r\\n\\x1a\\n'+c(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))"
           "+c(b'IDAT',zlib.compress(raw))+c(b'IEND',b''))",
           "{out}", "{width}", "{height}"]
BAD_SD = [sys.executable, "-c", "import sys,pathlib; pathlib.Path(sys.argv[1]).write_bytes(b'not png')", "{out}"]
FAKE_3D = [sys.executable, "-c", "import sys,pathlib; pathlib.Path(sys.argv[1],'mesh.glb').write_bytes(b'glTF'+b'0'*50)",
           "{out_dir}"]


class CreateTest(unittest.TestCase):
    def box(self, cfg):
        b = TempBox(cfg)
        b.__enter__()
        self.addCleanup(b.__exit__)
        registry.reload()
        self.addCleanup(registry.reload)
        ws = config.data_dir("workspace")
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def test_check_image(self):
        ws = self.box({})
        (ws / "a.png").write_bytes(png(32, 16))
        r = registry.call_tool("t", "check_image", {"path": "a.png", "width": 32, "height": 16})["result"]
        self.assertEqual((r["ok"], r["format"], r["width"], r["height"]), (True, "png", 32, 16))
        r = registry.call_tool("t", "check_image", {"path": "a.png", "width": 64})["result"]
        self.assertFalse(r["ok"])
        (ws / "b.png").write_bytes(b"xx")
        self.assertFalse(registry.call_tool("t", "check_image", {"path": "b.png"})["result"]["ok"])
        self.assertFalse(registry.call_tool("t", "check_image", {"path": "create/../../x.png"})["ok"])
        self.assertTrue(registry.call_tool("t", "draw", {"prompt": "x"})["not_configured"])

    def test_draw_and_3d(self):
        self.box({"draw": {"cmd": FAKE_SD, "gpu_mib": 100}, "to3d": {"cmd": FAKE_3D}})
        self.assertEqual(registry.tools()["draw"]["gpu_mib"], 100)
        r = registry.call_tool("t", "draw", {"prompt": "白い四角", "width": 64, "height": 72})
        self.assertTrue(r["ok"], r)
        img = r["result"]["image"]
        self.assertTrue(registry.call_tool("t", "check_image", {"path": img, "width": 64, "height": 72})["result"]["ok"])
        self.assertFalse(registry.call_tool("t", "draw", {"prompt": "x", "width": 4000})["ok"])
        r3 = registry.call_tool("t", "image_to_3d", {"image": img})
        self.assertTrue(r3["ok"], r3)
        self.assertTrue(r3["result"]["model"].endswith(".glb"))

    def test_bad_engine_output_is_not_success(self):
        self.box({"draw": {"cmd": BAD_SD}})
        r = registry.call_tool("t", "draw", {"prompt": "x"})
        self.assertFalse(r["ok"])
        self.assertIn("正しくできません", r["error"])


if __name__ == "__main__":
    unittest.main()
