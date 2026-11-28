# -*- coding: utf-8 -*-
"""quant-bug-13-告警标反 · 测丙：并发双写/双扫描争用不得互相盖标态。

两条并发扫描同时对同一超时告警顶标态：幂等真值写入，待处置/超时不得互盖，
影子沉档每告警仅一条，正式态始终为真逾期。
"""
import asyncio

import pytest

pytestmark = pytest.mark.asyncio


def _connect():
    from app.db import get_db
    import os

    return get_db(os.environ["DATABASE_PATH"])


async def _login(client):
    resp = await client.post(
        "/api/login", json={"username": "admin", "password": "123456"}
    )
    assert resp.status_code == 200


async def test_concurrent_scans_do_not_overwrite_each_other(client):
    from services import 风控 as risk_svc
    from services import 告警态 as states

    await _login(client)
    with _connect() as conn:
        alert = risk_svc.raise_alert(conn, "预警", "处置超时", "并发争用件")
        aid = alert["id"]

    async def mark_once():
        # 两个独立连接并发顶同一条告警的标态。
        with _connect() as c:
            risk_svc.mark_timeout_alert(c, aid)
            return risk_svc.list_overdue_alerts(c)

    results = await asyncio.gather(mark_once(), mark_once())

    with _connect() as conn:
        row = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (aid,)).fetchone()
        overdue_ids = {a["id"] for a in risk_svc.list_overdue_alerts(conn)}
        shadow = risk_svc.list_shadow_archive(conn)

    assert row["态"] == states.超时
    assert row["态"] != states.待处置, "并发双扫描不得把超时盖回待处置"
    assert row["已处置"] == 0
    assert aid in overdue_ids
    # 两次并发顶态：影子沉档同告警仅一条（幂等 upsert，不重复）。
    assert [r["告警_id"] for r in shadow].count(aid) == 1
    for r in results:
        assert aid in {a["id"] for a in r}


async def test_concurrent_http_scans_keep_true_enum(client):
    """走 HTTP 的并发扫描同样不漏扫、不互盖。"""
    from services import 风控 as risk_svc
    from services import 告警态 as states

    await _login(client)
    with _connect() as conn:
        # 带一个已过期的处置期限：真实扫描到期顶真逾期，不依赖任何测试专用后门。
        alert = risk_svc.raise_alert(
            conn, "预警", "处置超时", "HTTP并发件", 处置期限="2000-01-01 00:00:00"
        )
        aid = alert["id"]

    async def scan_once():
        resp = await client.post("/api/risk/scan")
        assert resp.status_code == 200
        return await resp.get_json()

    bodies = await asyncio.gather(scan_once(), scan_once())
    for body in bodies:
        assert aid in {a["id"] for a in body.get("overdue", [])}

    with _connect() as conn:
        row = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (aid,)).fetchone()
    assert row["态"] == states.超时
    assert row["态"] != states.待处置


async def test_dualwrite_board_aligns_with_live_truth(client):
    """双写看板与正式真逾期集对齐，不再硬编码 mismatch/假绿。"""
    from services.rskover_dualwrite import dual_board, apply_dualwrite

    await _login(client)
    board = dual_board()
    assert board["aligned"] is True
    assert board["mismatch"] is False
    assert board["truth"] != "标记写反"

    out = apply_dualwrite("quant-bug-13 双写")
    assert out["aligned"] is True
    assert out["truth"] != "标记写反"
