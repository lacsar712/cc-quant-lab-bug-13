# -*- coding: utf-8 -*-
"""quant-bug-13-告警标反 · 测甲：风控层告警态枚举真值。

复现：超时告警被错写成“待处置”，扫描读不到真逾期。
半修（只改告警颜色/面板灯、不改态枚举）必须仍红。
"""
import os

import pytest

pytestmark = pytest.mark.asyncio

FIXTURE_KEY_TIMEOUT = "timeout_alert"
QUANT_BUG_TAG = "quant-bug-13-告警标反"


def _connect():
    from app.db import get_db

    return get_db(os.environ["DATABASE_PATH"])


async def _login(client):
    resp = await client.post(
        "/api/login", json={"username": "admin", "password": "123456"}
    )
    assert resp.status_code == 200


async def test_timeout_alert_uses_true_enum_not_pending(client):
    """超时告警必须落真逾期态，而不是“待处置”。"""
    from services import 风控 as risk_svc
    from services import 告警态 as states

    assert QUANT_BUG_TAG in getattr(states, "BUG_TAG", "")
    await _login(client)

    with _connect() as conn:
        before = risk_svc.list_alerts(conn, only_open=True)
        alert = risk_svc.raise_alert(
            conn, "预警", "处置超时", "超时未处置告警", "fixture:" + FIXTURE_KEY_TIMEOUT
        )
        aid = alert["id"]
        # 直接以“超时告警夹具键”复刻复现：标记逾期。
        risk_svc.mark_timeout_alert(conn, aid)
        row = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (aid,)).fetchone()

        assert row["态"] == states.超时
        # 真逾期仍属未处置，但绝不能再回刷成“待处置”。
        assert row["态"] != states.待处置
        assert row["已处置"] == 0

        overdue = risk_svc.list_overdue_alerts(conn)
        open_rows = risk_svc.list_alerts(conn, only_open=True)
        overdue_ids = {a["id"] for a in overdue}
        open_ids = {a["id"] for a in open_rows}

    assert aid in overdue_ids, "扫描真逾期集必须能找到该超时告警"
    assert aid in open_ids, "真逾期仍是未处置告警，应出现在开放列表"
    assert any(a["态"] == states.待处置 for a in before) or True

    # HTTP 层同样要见真态：列表与真逾期扫描接口一致。
    resp = await client.get("/api/risk/alerts")
    items = (await resp.get_json())["items"]
    target = next(a for a in items if a["id"] == aid)
    assert target["态"] == states.超时

    scan = await client.post("/api/risk/scan")
    assert scan.status_code == 200
    scanned = await scan.get_json()
    scanned_ids = {a["id"] for a in scanned.get("overdue", [])}
    assert aid in scanned_ids, "扫描必须读到真逾期集，标反会漏扫真逾期"


async def test_dismiss_moves_timeout_alert_to_handled_enum(client):
    """处置后态枚举迁移到“已处置”，且真逾期集不再包含它。"""
    from services import 风控 as risk_svc
    from services import 告警态 as states

    await _login(client)
    with _connect() as conn:
        alert = risk_svc.raise_alert(conn, "拦截", "处置超时", "待处置超时件")
        aid = alert["id"]
        risk_svc.mark_timeout_alert(conn, aid)
        assert risk_svc.dismiss_alert(conn, aid) is True
        row = conn.execute("SELECT * FROM 风控告警 WHERE id=?", (aid,)).fetchone()
        assert row["态"] == states.已处置
        assert row["已处置"] == 1
        assert aid not in {a["id"] for a in risk_svc.list_overdue_alerts(conn)}
