# -*- coding: utf-8 -*-
"""
browser.py — 画面を見て操作する道具（playtest 型。第2段）。Playwright を使う（任意の依存、Apache-2.0）。

  pip install playwright && playwright install chromium

画面は画像ではなく文で返す（LLM 向け）。押せる物には番号をつけて返し、番号で押す。
  browser_open        ページを開く（files.roots の中のファイル、または設定で許した宛先だけ）
  browser_state       今の画面: 題名・見えている文・押せる物／入力欄の番号つき一覧
  browser_click       番号か、見えている文字で押す
  browser_type        番号の入力欄に文字を入れる（enter: true で確定）
  browser_screenshot  画面を画像で workspace に保存する（look_image で見られる）
  browser_close       閉じる

決まり:
  - 開ける宛先: files.roots の中のファイル（file://）と、設定 browser.allow_hosts の宛先だけ（既定 localhost, 127.0.0.1）
    外のサイトには出ない（ページの中のリンクで外へ出た場合も、次の操作で止める）
  - 画面は1つだけ。同じ処理の中で続けて使う（コマンドで1回ずつ呼ぶと、毎回閉じる）
  - 文の長さ・押せる物の数に上限
"""
from __future__ import annotations

import datetime
import importlib.util
from pathlib import Path
from urllib.parse import urlparse

from .. import config
from ..loop import safe_name
from ._paths import inside_roots, resolve, roots, show

_S: dict = {}
MAX_TEXT = 4000
MAX_ITEMS = 60

_JS_ITEMS = """
() => {
  const sel = 'a, button, input, select, textarea, [role=button], [onclick], canvas';
  const out = [];
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    el.setAttribute('data-tb-id', String(++n));
    const tag = el.tagName.toLowerCase();
    const label = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder')
                   || el.getAttribute('title') || el.name || '').trim().slice(0, 60);
    out.push({id: n, tag, type: el.type || null, label, disabled: !!el.disabled,
              box: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]});
  }
  return out;
}
"""


def _allowed(url: str) -> bool:
    u = urlparse(url)
    if u.scheme == "file":
        p = Path(u.path.lstrip("/") if len(u.path) > 2 and u.path[2] == ":" else u.path)
        return inside_roots(p)
    if u.scheme in ("http", "https"):
        hosts = (config.load().get("browser") or {}).get("allow_hosts") or ["localhost", "127.0.0.1"]
        return (u.hostname or "") in hosts
    return u.scheme == "about"


def _page():
    p = _S.get("page")
    if p is None:
        raise RuntimeError("画面が開いていません。先に browser_open を使ってください")
    if not _allowed(p.url):
        raise PermissionError(f"許されていない宛先に移っています: {p.url}。browser_open で開き直してください")
    return p


def browser_open(args):
    target = str(args.get("url") or args.get("path") or "")
    if not target:
        raise ValueError("url か path を渡してください")
    if "://" not in target:
        url = resolve(target, must_exist=True).as_uri()
    else:
        url = target
    if not _allowed(url):
        raise PermissionError(f"開けない宛先です: {target}（files.roots の中のファイルか、browser.allow_hosts の宛先だけ）")
    if "page" not in _S:
        from playwright.sync_api import sync_playwright
        _S["pw"] = sync_playwright().start()
        _S["browser"] = _S["pw"].chromium.launch(headless=True)
        _S["page"] = _S["browser"].new_page(viewport={"width": 1280, "height": 800})
    _S["page"].goto(url, timeout=30000)
    return browser_state({})


def browser_state(args):
    p = _page()
    p.wait_for_timeout(int(args.get("wait_ms", 200)))
    items = p.evaluate(_JS_ITEMS)
    text = p.inner_text("body") if p.query_selector("body") else ""
    text = " ".join(text.split())
    return {"title": p.title(), "url": p.url if not p.url.startswith("file:") else "(ファイル)",
            "text": text[:MAX_TEXT], "text_truncated": len(text) > MAX_TEXT,
            "items": items[:MAX_ITEMS], "items_more": len(items) > MAX_ITEMS}


def _locate(p, args):
    if args.get("id") is not None:
        loc = p.locator(f"[data-tb-id='{int(args['id'])}']")
        if loc.count() == 0:
            raise ValueError(f"番号 {args['id']} が見つかりません。browser_state で番号を取り直してください")
        return loc.first
    if args.get("text"):
        loc = p.get_by_text(str(args["text"]), exact=False)
        if loc.count() == 0:
            raise ValueError(f"「{args['text']}」が見つかりません")
        return loc.first
    raise ValueError("id（browser_state の番号）か text を渡してください")


def browser_click(args):
    p = _page()
    _locate(p, args).click(timeout=5000)
    return browser_state({"wait_ms": args.get("wait_ms", 300)})


def browser_type(args):
    p = _page()
    loc = _locate(p, args)
    loc.fill(str(args.get("value", ""))[:2000], timeout=5000)
    if args.get("enter"):
        loc.press("Enter")
    return browser_state({"wait_ms": args.get("wait_ms", 300)})


def browser_screenshot(args):
    p = _page()
    d = resolve(next(iter(roots())) + ":screenshots")
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{safe_name(args.get('name') or 'screen', 'screen')}.png"
    p.screenshot(path=str(out))
    return {"path": show(out), "note": "look_image にこの path を渡すと、画面を見て答えられます"}


def browser_close(args):
    for k in ("browser", "pw"):
        obj = _S.pop(k, None)
        try:
            if obj is not None:
                obj.close() if k == "browser" else obj.stop()
        except Exception:
            pass
    _S.pop("page", None)
    return {"closed": True}


def available() -> bool:
    return importlib.util.find_spec("playwright") is not None


def register(registry) -> None:
    setup = None if available() else ("画面の道具は Playwright が要ります。pip install \"llm_toolbox[browser]\" と "
                                      "playwright install chromium で使えます。")
    S, I, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
    kw = ["画面", "ページ", "ブラウザ", "ゲーム", "ボタン", "押して", "クリック", "開いて", "browser", "click", ".html"]
    r = lambda *a, **k: registry.register(*a, setup=setup, **k)  # noqa: E731
    r("browser_open", browser_open, "ページを開いて、画面の様子を文で返す。args: url か path(.html)",
      input_schema={"type": "object", "properties": {"url": S, "path": S}}, example={"path": "開くファイル.html"},
      keywords=kw)
    r("browser_state", browser_state, "今の画面の様子（文と、押せる物の番号つき一覧）。args: なし",
      input_schema={"type": "object", "properties": {}}, example={}, keywords=kw)
    r("browser_click", browser_click, "番号か文字で押す。args: id(番号) か text",
      input_schema={"type": "object", "properties": {"id": I, "text": S}}, example={"id": 1}, keywords=kw)
    r("browser_type", browser_type, "番号の入力欄に文字を入れる。args: id, value, enter(任意)",
      input_schema={"type": "object", "properties": {"id": I, "value": S, "enter": B}, "required": ["id", "value"]},
      example={"id": 2, "value": "入れる文字"}, keywords=kw)
    r("browser_screenshot", browser_screenshot, "画面を画像で保存する（look_image で見られる）。args: name(任意)",
      input_schema={"type": "object", "properties": {"name": S}}, example={}, keywords=["スクリーンショット", "画面の画像"])
    r("browser_close", browser_close, "画面を閉じる。args: なし",
      input_schema={"type": "object", "properties": {}}, example={}, keywords=["閉じて"])
