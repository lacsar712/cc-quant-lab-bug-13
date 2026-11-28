# -*- coding: utf-8 -*-
"""告警态枚举真值（quant-bug-13-告警标反）。

修复“告警标态写反”：超时告警必须落真逾期态，而不是被回刷成“待处置”。
全链路（风控写库、扫描读集、说明总览、切流/双写、前端三页）只认这套枚举真值。
"""
from __future__ import annotations

from enum import Enum

#: 骨签：quant-bug-13-告警标反
BUG_TAG = "quant-bug-13-告警标反"


class 告警态(str, Enum):
    """告警生命周期三态，字符串值即落库真值。"""

    待处置 = "待处置"
    超时 = "超时"
    已处置 = "已处置"


# 便捷别名，供 SQL 直接绑定，避免各处写字面量再写反。
待处置 = 告警态.待处置.value
超时 = 告警态.超时.value
已处置 = 告警态.已处置.value

#: 仍属“开放/未处置”的态（待处置 + 真逾期）。
开放态 = (待处置, 超时)


def is_open(态: str) -> bool:
    return 态 in 开放态


def is_overdue(态: str) -> bool:
    return 态 == 超时


def is_handled(态: str) -> bool:
    return 态 == 已处置
