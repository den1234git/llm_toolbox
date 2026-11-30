# -*- coding: utf-8 -*-
"""
clock.py — 時間の道具（依存なし）。

  now      今の日時（設定の time.utc_offset、または args の utc_offset "+09:00" で時差を決める。無ければこの機械の時刻）
  elapsed  2つの日時の間、または ある日時から今までの経過
"""
from __future__ import annotations

import datetime
import re

from .. import config

_WEEK_JA = "月火水木金土日"


def _tz(s: str | None):
    s = s or (config.load().get("time") or {}).get("utc_offset")
    if not s:
        return None
    m = re.fullmatch(r"([+-])(\d{1,2}):?(\d{2})?", str(s).strip())
    if not m:
        raise ValueError(f"utc_offset は +09:00 の形で書いてください: {s}")
    sign = 1 if m[1] == "+" else -1
    return datetime.timezone(sign * datetime.timedelta(hours=int(m[2]), minutes=int(m[3] or 0)))


def _now(tz):
    return datetime.datetime.now(tz) if tz else datetime.datetime.now().astimezone()


def _info(d: datetime.datetime) -> dict:
    return {"iso": d.isoformat(timespec="seconds"), "date": d.date().isoformat(),
            "time": d.strftime("%H:%M:%S"), "weekday": d.strftime("%A"), "weekday_ja": _WEEK_JA[d.weekday()],
            "utc_offset": d.strftime("%z")[:3] + ":" + d.strftime("%z")[3:]}


def now(args):
    return _info(_now(_tz(args.get("utc_offset"))))


def _parse(s: str, tz) -> datetime.datetime:
    s = str(s).strip().replace("/", "-").replace("年", "-").replace("月", "-").replace("日", "")
    try:
        d = datetime.datetime.fromisoformat(s)
    except ValueError:
        raise ValueError(f"日時は 2026-11-30 12:10 や 2026-11-30T12:10:00 の形で渡してください: {s}")
    if d.tzinfo is None:
        d = d.replace(tzinfo=tz or _now(None).tzinfo)
    return d


def elapsed(args):
    tz = _tz(args.get("utc_offset"))
    a = _parse(args["from"], tz) if args.get("from") else None
    if a is None:
        raise ValueError("from が空です")
    b = _parse(args["to"], tz) if args.get("to") else _now(tz)
    sec = (b - a).total_seconds()
    s = abs(int(sec))
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m, s2 = divmod(rem, 60)
    text = (f"{d}日" if d else "") + (f"{h}時間" if h or d else "") + f"{m}分{s2}秒"
    return {"from": _info(a), "to": _info(b), "seconds": int(sec), "minutes": round(sec / 60, 1),
            "hours": round(sec / 3600, 2), "text": ("" if sec >= 0 else "マイナス ") + text}


def register(registry) -> None:
    S = {"type": "string"}
    registry.register("now", now, "今の日時と曜日を返す。args: utc_offset(任意 例 +09:00)",
                      input_schema={"type": "object", "properties": {"utc_offset": S}}, example={})
    registry.register("elapsed", elapsed, "経過時間を出す。args: from(日時), to(任意。無ければ今)",
                      input_schema={"type": "object", "properties": {"from": S, "to": S, "utc_offset": S},
                                    "required": ["from"]},
                      example={"from": "2026-11-30 09:00", "to": "2026-11-30 12:10"})
