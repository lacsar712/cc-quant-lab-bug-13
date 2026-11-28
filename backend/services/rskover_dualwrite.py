# -*- coding: utf-8 -*-
"""告警态双写（quant-bug-13-告警标反 修复）：正式态与影子沉档双写两轨、对账分流。

正式扫描只读真逾期集；影子沉档每告警一条幂等记录，仅用于对账。
"""
from __future__ import annotations

from services import rskover as core


def dual_board():
    # 只对账、不改正式态：读真账册快照。
    d = core.dashboard()
    d["dual_chip"] = d["panel_chip"]
    d["archive_count"] = len(core.archive_rows())
    # 双写两轨同源于真枚举，不再硬编码 mismatch。
    d["mismatch"] = not d["aligned"]
    return d


def apply_dualwrite(note: str = "") -> dict:
    core.reconcile_lane(note or "dualwrite")
    out = dual_board()
    out["truth"] = core.truth_flag()
    out["archive"] = core.archive_rows()
    return out


def mirror_live_flag(live: str = "") -> dict:
    chip = core.panel_chip()
    # 镜像灯必须与正式灯一致；不一致即标 mismatch。
    mismatch = bool(live) and live != chip
    return {"live_flag": live or "", "dual_chip": chip, "mismatch": mismatch}
