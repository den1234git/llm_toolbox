# -*- coding: utf-8 -*-
"""
picker.py — 問いから、見せる道具を絞る（小さいモデル向け）。

試験で分かったこと（2026-11-30）: 3B 級のモデルは、道具が30近く並ぶと1つも使わなくなる。
同じモデルでも、課題に合う道具を2〜3個だけ見せると、計算・日付・ファイル読み・メモが通る。

決まり:
  - 道具ごとの手がかりの言葉（登録の keywords、無ければ下の DEFAULT_KEYWORDS、設定 picker.keywords で上書き）が
    問いに含まれていれば、その道具を候補にする。数が多ければ、当たった言葉の多い順に max_tools 個まで
  - 1つも当たらなければ空を返す（道具なしで答えさせる）
  - 言葉の照合だけの素朴な仕組み。モデルに選ばせないのは、選ぶ段で小さいモデルが迷うため
"""
from __future__ import annotations

from . import config
from .registry import usable_tools as tools

DEFAULT_KEYWORDS: dict[str, list[str]] = {
    "calc": ["計算", "円", "%", "％", "合計", "足す", "引く", "掛け", "割", "倍", "税", "平均", "何個", "calculate", "sum", "total"],
    "date_calc": ["何日", "曜日", "日後", "日前", "日数", "date", "weekday"],
    "now": ["今日", "今の時刻", "現在", "何時", "いま", "now", "today"],
    "elapsed": ["経過", "何時間", "何分", "時間", "elapsed", "duration"],
    "count_text": ["文字数", "何文字", "数えて", "行数", "単語数", "count", "characters"],
    "translate": ["英語に", "日本語に", "訳", "翻訳", "translate", "English", "Japanese"],
    "file_read": ["読んで", "読む", "中身", ".txt", ".csv", ".md", ".json", "ファイル", "read", "file"],
    "dir_list": ["一覧", "フォルダ", "ファイル", "どんなファイル", "list", "folder"],
    "text_search": ["探して", "検索", "書いてある", "含む", "search", "find", "grep"],
    "file_write": ["書いて保存", "保存して", "ファイルに書", "書き出", "write", "save"],
    "file_copy": ["コピー", "複製", "copy"],
    "file_move": ["移動", "移して", "名前を変え", "move", "rename"],
    # 普通の「消して」は1回で済む file_trash に当てる。2段階の file_delete は、確認つきを頼まれた時だけ
    "file_trash": ["消して", "削除", "消す", "捨て", "delete", "remove", "trash"],
    "file_delete": ["確認つきで消", "確認してから消", "2段階で消", "二段階で消"],
    "zip_make": ["zip", "ZIP", "圧縮", "まとめて"],
    "zip_list": ["zip", "ZIP"],
    "zip_extract": ["展開", "解凍", "unzip", "extract"],
    "file_hash": ["ハッシュ", "sha", "SHA", "照合", "hash", "checksum"],
    "text_format": ["整形", "整えて", "空白", "全角", "半角", "重複", "並べ替え", "format", "sort"],
    "convert": ["表に", "表を", "Markdown", "markdown", "CSV", "csv", "JSON", "json", "変換", "convert", "table"],
    "text_extract": ["抜き出", "取り出", "電話番号", "メール", "extract"],
    "text_diff": ["違い", "差分", "比べて", "diff", "compare"],
    "memo_write": ["メモ", "覚えて", "記録して", "残して", "remember", "note"],
    "memo_read": ["メモ", "覚えて", "思い出", "recall"],
    "memo_search": ["メモ", "前に", "思い出", "recall"],
    "log_search": ["記録", "履歴", "ログ", "log", "history"],
    "pdf_detect": ["PDF", "pdf", "記入欄"],
    "pdf_read_fields": ["PDF", "pdf", "フィールド"],
    "pdf_fill": ["PDF", "pdf", "記入", "埋めて"],
    "pdf_build": ["PDF", "pdf", "入力欄を作"],
    "pdf_flatten": ["PDF", "pdf", "確定", "焼き込"],
}


def keywords_for(name: str, t: dict) -> list[str]:
    over = ((config.load().get("picker") or {}).get("keywords") or {}).get(name)
    return list(over or t.get("keywords") or DEFAULT_KEYWORDS.get(name, []))


def pick(question: str, max_tools: int | None = None) -> list[str]:
    """問いに合いそうな道具の名前を返す（当たった言葉の多い順）。"""
    cap = int(max_tools or (config.load().get("picker") or {}).get("max_tools", 4))
    q = question or ""
    scored = []
    for i, (name, t) in enumerate(tools().items()):
        n = sum(1 for k in keywords_for(name, t) if k and k in q)
        if n:
            scored.append((-n, i, name))
    return [name for _, _, name in sorted(scored)[:cap]]
