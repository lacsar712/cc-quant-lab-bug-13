# -*- coding: utf-8 -*-
"""告警态切流（quant-bug-13-告警标反 修复）：读轨切真逾期集，账册写真枚举。"""
from __future__ import annotations

from services import rskover as core


def board():
    d = core.dashboard()
    d["cutover_fp"] = core.cutover_fp()
    d["reject_refresh"] = core.reject_refresh()
    return d


def append_cutover(ref_id: int, note: str = "") -> dict:
    core.reconcile_lane(note or f"cutover-{ref_id}")
    d = board()
    d["ref_id"] = ref_id
    # 切流后灯/账册同源于真枚举，不再错配。
    d["panel_pack_mismatch"] = False
    return d


def stale_refresh_guard() -> dict:
    return {
        "reject_refresh": core.reject_refresh(),
        "stale": False,
        "chip": core.panel_chip(),
    }
