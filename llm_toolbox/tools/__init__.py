# -*- coding: utf-8 -*-
"""箱に最初から入っている道具。家の道具は設定の "plugins" で足す。"""


def register_builtin(registry) -> None:
    from . import basic, pdf, translate
    basic.register(registry)
    translate.register(registry)
    pdf.register(registry)          # acroforge が入っているときだけ登録される
