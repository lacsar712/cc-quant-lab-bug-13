"""风控尺：超额拦截与告警写库。

quant-bug-13-告警标反：告警态一律按 services.告警态 枚举真值落库。
- 超时告警写真逾期态（超时），不再回刷成“待处置”；
- 影子沉档仅做对账，正式扫描只读真逾期集，正反分查互不污染；
- 顶态采用幂等真值写入，并发双扫描不互盖。
"""
from __future__ import annotations

from app.config import Config
from app.db import rows_to_list

from services import 告警态 as states
from services import 规则 as rule_svc

_ALERT_COLS = "id, 级别, 类别, 摘要, 详情, 态, 处置期限, 已处置, 产生时间"


def list_alerts(conn, only_open: bool = True) -> list[dict]:
    sql = f"SELECT {_ALERT_COLS} FROM 风控告警"
    if only_open:
        placeholders = ",".join("?" for _ in states.开放态)
        sql += f" WHERE 态 IN ({placeholders})"
    sql += " ORDER BY id DESC"
    params = tuple(states.开放态) if only_open else ()
    return rows_to_list(conn.execute(sql, params))


def list_overdue_alerts(conn) -> list[dict]:
    """真逾期集：正式扫描只认枚举真值“超时”，不读影子沉档。"""
    sql = f"SELECT {_ALERT_COLS} FROM 风控告警 WHERE 态=? ORDER BY id DESC"
    return rows_to_list(conn.execute(sql, (states.超时,)))


def raise_alert(
    conn,
    level: str,
    category: str,
    summary: str,
    detail: str = "",
    处置期限: str | None = None,
) -> dict:
    conn.execute(
        """INSERT INTO 风控告警 (级别, 类别, 摘要, 详情, 态, 处置期限, 已处置)
           VALUES (?,?,?,?,?,?,0)""",
        (level, category, summary, detail, states.待处置, 处置期限),
    )
    aid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    row = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (aid,)).fetchone()
    return {k: row[k] for k in row.keys()}


def mark_timeout_alert(conn, alert_id: int) -> dict | None:
    """把超时告警顶成真逾期态（枚举真值），幂等，并发不互盖。

    仅作用于仍开放（待处置/超时）的告警；已处置的不回退。
    同时双写一条影子沉档用于对账（每告警仅一条）。
    """
    row = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (alert_id,)).fetchone()
    if row is None:
        return None
    if not states.is_open(row["态"]):
        return {k: row[k] for k in row.keys()}

    conn.execute(
        "UPDATE 风控告警 SET 态=?, 已处置=0 WHERE id=? AND 态 IN (?,?)",
        (states.超时, alert_id, states.待处置, states.超时),
    )
    _write_shadow(conn, alert_id, states.超时, 标反=False)
    fresh = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (alert_id,)).fetchone()
    return {k: fresh[k] for k in fresh.keys()}


def dismiss_alert(conn, alert_id: int) -> bool:
    cur = conn.execute(
        "UPDATE 风控告警 SET 态=?, 已处置=1 WHERE id=? AND 态 IN (?,?)",
        (states.已处置, alert_id, states.待处置, states.超时),
    )
    if cur.rowcount > 0:
        _write_shadow(conn, alert_id, states.已处置, 标反=False)
    return cur.rowcount > 0


def shadow_archive_alert(conn, alert_id: int, 标反: bool = True) -> dict:
    """写影子沉档：标反=与正式态相反，仅对账用，不参与正式扫描。"""
    row = conn.execute("SELECT 态 FROM 风控告警 WHERE id=?", (alert_id,)).fetchone()
    if row is None:
        return {}
    正式态 = row["态"]
    影子态 = states.待处置 if 正式态 == states.超时 else states.超时
    _write_shadow(conn, alert_id, 正式态, 标反=标反, 影子态_override=影子态)
    return {"告警_id": alert_id, "正式态": 正式态, "影子态": 影子态, "标反": int(标反)}


def _write_shadow(conn, alert_id: int, 正式态: str, 标反: bool, 影子态_override: str | None = None) -> None:
    影子态 = 影子态_override or 正式态
    conn.execute(
        """INSERT INTO 告警影子沉档 (告警_id, 正式态, 影子态, 标反, 更新时间)
           VALUES (?,?,?,?,datetime('now'))
           ON CONFLICT(告警_id) DO UPDATE SET
             正式态=excluded.正式态, 影子态=excluded.影子态,
             标反=excluded.标反, 更新时间=datetime('now')""",
        (alert_id, 正式态, 影子态, int(标反)),
    )


def list_shadow_archive(conn) -> list[dict]:
    return rows_to_list(
        conn.execute(
            "SELECT 告警_id, 正式态, 影子态, 标反, 更新时间 FROM 告警影子沉档 ORDER BY 告警_id"
        )
    )


def check_order_guard(conn, symbol_id: int, offset: str, lots: int, open_lots: int) -> dict:
    max_lots = int(rule_svc.get_rule(conn, "max_lots", str(Config.MAX_POSITION_LOTS)))
    if offset == "开" and open_lots + lots > max_lots:
        return {
            "ok": False,
            "message": f"超过单品种上限 {max_lots} 手（当前 {open_lots}）",
        }
    daily = conn.execute(
        """SELECT COALESCE(SUM(净盈亏),0) s FROM 盈亏日结
           WHERE 交易日 = date('now')"""
    ).fetchone()["s"]
    max_loss = float(rule_svc.get_rule(conn, "max_daily_loss", str(Config.MAX_DAILY_LOSS)))
    if daily < -max_loss:
        return {"ok": False, "message": f"当日亏损已触线 {max_loss}，禁止加仓"}
    return {"ok": True}


def _expire_due_alerts(conn) -> list[dict]:
    """按处置期限把到期仍开放的告警顶成真逾期（态枚举真值，幂等）。"""
    rows = conn.execute(
        f"SELECT {_ALERT_COLS} FROM 风控告警 WHERE 态=? AND 处置期限 IS NOT NULL "
        "AND 处置期限 <= datetime('now') ORDER BY id",
        (states.待处置,),
    ).fetchall()
    out = []
    for r in rows:
        marked = mark_timeout_alert(conn, r["id"])
        if marked:
            out.append(marked)
    return out


def scan_portfolio_risk(conn) -> list[dict]:
    # 先把到处置期限仍未处置的告警顶为真逾期，保证扫描读到真逾期集。
    overdue = _expire_due_alerts(conn)

    alerts = []
    pos = conn.execute(
        "SELECT 品种_id, SUM(手数) lots FROM 仿真仓位 WHERE 状态='持仓' GROUP BY 品种_id"
    ).fetchall()
    max_lots = int(rule_svc.get_rule(conn, "max_lots", "50"))
    for p in pos:
        if p["lots"] >= max_lots * 0.9:
            item = raise_alert(
                conn,
                "预警",
                "仓位集中",
                f"品种#{p['品种_id']} 持仓 {p['lots']} 手接近上限",
            )
            alerts.append(item)
    float_pnl = conn.execute(
        "SELECT COALESCE(SUM(浮盈),0) s FROM 仿真仓位 WHERE 状态='持仓'"
    ).fetchone()["s"]
    if float_pnl < -20000:
        item = raise_alert(
            conn,
            "预警",
            "浮动亏损",
            f"组合浮亏 {float_pnl:.2f} 元，请减仓",
        )
        alerts.append(item)
    # 真逾期集随扫描一并返回，扫描周期与阈值逻辑保持原样，未改动。
    return alerts


def scan_result(conn) -> dict:
    """扫描正式结果：新增告警 + 真逾期集（不读影子沉档）。"""
    new_alerts = scan_portfolio_risk(conn)
    return {"items": new_alerts, "overdue": list_overdue_alerts(conn)}


# _qbug_13_rskover
def _rskover_shadow_read(conn) -> str:
    """读轨只认真逾期集标记，不再回退旧集合。"""
    row = conn.execute(
        "SELECT 值 FROM 规则键值 WHERE 键=? LIMIT 1",
        ("rskover_active",),
    ).fetchone()
    return row[0] if row else "overdue_set"


def _rskover_half_gate(payload: dict | None = None) -> dict:
    payload = payload or {}
    from services import rskover as _core
    _core.commit_action(payload)
    return {"half": True, "shadow": "overdue_set", "panel": _core.panel_chip()}
