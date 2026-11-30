# -*- coding: utf-8 -*-
"""箱に最初から入っている道具。家の道具は設定の "plugins" で足す。"""


def register_builtin(registry) -> None:
    from . import basic, browser, clock, create, files, memory, pdf, senses, text, translate
    basic.register(registry)        # 計算・日付・数える
    clock.register(registry)        # 時間
    text.register(registry)         # 整える・変える・抜き出す・比べる
    files.register(registry)        # 読む・探す・書く・ファイル操作（files.roots の中だけ）
    memory.register(registry)       # 長期メモ・記録の検索
    translate.register(registry)
    senses.register(registry)       # 見る・聞く・話す（設定にエンジンがあるときだけ）
    create.register(registry)       # 絵・3D（設定にエンジンがあるときだけ。check_image は常に）
    browser.register(registry)      # 画面を見て操作（playwright が入っているときだけ）
    pdf.register(registry)          # acroforge が入っているときだけ登録される
