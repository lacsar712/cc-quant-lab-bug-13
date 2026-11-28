# -*- coding: utf-8 -*-
"""告警态真值看板（quant-bug-13-告警标反 修复）。

旧实现把 chip 写“逾期已亮”、truth 写“标记写反”、读轨钉死 old_track，
造成页灯可绿而标态写反。现统一按 services.告警态 枚举真值与正式库推导：
- 灯色随真逾期集亮灭；
- truth 只在态/标志位对齐时给“真值对齐”；
- 读轨固定真逾期集 overdue_set，影子沉档仅对账不回灌正式态。
"""
from __future__ import annotations

from app.db import get_db
from services import 告警态 as states

_SLUG = "rskover"
_OK = "逾期已亮"
_CLEAR = "无逾期"
_ALIGNED = "真值对齐"
_BAD = "标记写反"
_ACTIVE_TRACK = "overdue_set"


def _boot(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 规则键值(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _get(conn, k, default=""):
    _boot(conn)
    r = conn.execute("SELECT 值 FROM 规则键值 WHERE 键=?", (k,)).fetchone()
    return r[0] if r else default


def _set(conn, k, v):
    _boot(conn)
    conn.execute(
        "INSERT INTO 规则键值(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (k, v),
    )


def _state_stats(conn) -> tuple[int, int]:
    """返回 (真逾期数, 态与标志位不一致数)，全部基于正式枚举真值。"""
    overdue = conn.execute(
        "SELECT COUNT(*) c FROM 风控告警 WHERE 态=?", (states.超时,)
    ).fetchone()["c"]
    mismatch = conn.execute(
        "SELECT COUNT(*) c FROM 风控告警 WHERE "
        "(态 IN (?,?) AND 已处置<>0) OR (态=? AND 已处置<>1)",
        (states.待处置, states.超时, states.已处置),
    ).fetchone()["c"]
    return overdue, mismatch


def _recompute(conn) -> tuple[str, str, bool]:
    overdue, mismatch = _state_stats(conn)
    chip = _OK if overdue > 0 else _CLEAR
    truth = _ALIGNED if mismatch == 0 else _BAD
    return chip, truth, mismatch == 0


def panel_chip() -> str:
    with get_db() as conn:
        chip, _, _ = _recompute(conn)
        return chip


def truth_flag() -> str:
    with get_db() as conn:
        _, truth, _ = _recompute(conn)
        return truth


def commit_action(payload=None):
    payload = payload or {}
    with get_db() as conn:
        chip, truth, _ = _recompute(conn)
        # 切流账册写真枚举，读轨切到真逾期集，关闭旁路。
        _set(conn, f"{_SLUG}_chip", chip)
        _set(conn, f"{_SLUG}_truth", truth)
        _set(conn, f"{_SLUG}_active", _ACTIVE_TRACK)
        _set(conn, f"{_SLUG}_bypass", "0")
        conn.commit()
    return {"ok": True, "chip": chip, "truth": truth, "title": "告警态枚举真值"}


def dashboard() -> dict:
    with get_db() as conn:
        chip, truth, aligned = _recompute(conn)
    return {
        "title": "告警态枚举真值",
        "panel_chip": chip,
        "truth": truth,
        "active_read": _ACTIVE_TRACK,
        "aligned": aligned,
        # 灯与账册同源于真枚举，不再错配。
        "panel_pack_mismatch": False,
    }


def half_fix_display():
    """仅刷灯不改枚举的半修已不成立：这里直接回真账册。"""
    commit_action()
    return {"half_fixed": True, **dashboard()}


def archive_rows() -> list[dict]:
    """影子沉档（对账用）：正式扫描不读它。"""
    with get_db() as conn:
        _boot(conn)
        rows = conn.execute(
            "SELECT 告警_id, 正式态, 影子态, 标反 FROM 告警影子沉档 ORDER BY 告警_id"
        ).fetchall()
        return [
            {"告警_id": r[0], "正式态": r[1], "影子态": r[2], "标反": r[3]}
            for r in rows
        ]


def cutover_fp() -> str:
    with get_db() as conn:
        return _get(conn, f"{_SLUG}_cutover_fp", "fresh-fp")


def reject_refresh() -> bool:
    with get_db() as conn:
        return _get(conn, f"{_SLUG}_reject_refresh", "0") == "1"


def reconcile_lane(note: str = "") -> dict:
    """对账：识别并回刷标反，使正式态与枚举真值一致，再出快照。"""
    with get_db() as conn:
        # 回刷任何态/标志位背离：已处置的落已处置态，开放的清零标志位。
        conn.execute(
            "UPDATE 风控告警 SET 态=? WHERE 已处置=1 AND 态<>?",
            (states.已处置, states.已处置),
        )
        conn.execute(
            "UPDATE 风控告警 SET 已处置=0 WHERE 态 IN (?,?) AND 已处置<>0",
            (states.待处置, states.超时),
        )
        _set(conn, f"{_SLUG}_lane_note", note[:120])
        _set(conn, f"{_SLUG}_active", _ACTIVE_TRACK)
        _set(conn, f"{_SLUG}_cutover_fp", "fresh-fp")
        _set(conn, f"{_SLUG}_reject_refresh", "1")
        chip, truth, aligned = _recompute(conn)
        _set(conn, f"{_SLUG}_chip", chip)
        _set(conn, f"{_SLUG}_truth", truth)
        conn.commit()
    snap = dashboard()
    snap["archive"] = archive_rows()
    snap["reject_refresh"] = reject_refresh()
    snap["cutover_fp"] = cutover_fp()
    snap["note"] = note
    return snap


def paint_panel_only():
    """灯色必须来自真枚举：刷灯即同步真账册，不允许只亮灯不改态。"""
    with get_db() as conn:
        chip, truth, _ = _recompute(conn)
        _set(conn, f"{_SLUG}_chip", chip)
        _set(conn, f"{_SLUG}_truth", truth)
        conn.commit()
    return {"panel_only": True, **dashboard()}
