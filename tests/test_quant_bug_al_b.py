# -*- coding: utf-8 -*-
"""quant-bug-13-告警标反 · 测乙：说明/影子层不得把标反沉档当真逾期。

影子沉档只做对账，正式扫描只读真逾期集；说明总览必须按枚举真值统计，
把写反的影子条目标成“真逾期已亮（绿）”属于假绿，必须红。
"""
import pytest

pytestmark = pytest.mark.asyncio

FIXTURE_KEY_TIMEOUT = "timeout_alert"


def _connect():
    from app.db import get_db
    import os

    return get_db(os.environ["DATABASE_PATH"])


async def _login(client):
    resp = await client.post(
        "/api/login", json={"username": "admin", "password": "123456"}
    )
    assert resp.status_code == 200


async def test_overview_counts_true_overdue_not_shadow(client):
    """说明总览按告警态枚举真值统计，影子标反不得充真逾期。"""
    from services import 风控 as risk_svc
    from services import 说明 as help_svc
    from services import 告警态 as states

    await _login(client)
    with _connect() as conn:
        # 一条真逾期（正式枚举真值）。
        real = risk_svc.raise_alert(conn, "预警", "处置超时", "真逾期件")
        risk_svc.mark_timeout_alert(conn, real["id"])
        # 一条仍待处置、未超时的普通告警。
        pending = risk_svc.raise_alert(conn, "预警", "仓位集中", "普通待处置件")

        # 写反的影子沉档：标成与真值相反，仅供对账，禁止被当真逾期。
        risk_svc.shadow_archive_alert(conn, real["id"], 标反=True)

        overview = help_svc.lab_overview(conn)

    assert overview["open_alerts"] == 2
    assert overview["overdue_alerts"] == 1
    # 灯色必须来自真枚举，不能再硬编码“假绿”。
    assert overview["rskover_chip"] != "假绿"
    assert overview["state_aligned"] is True
    assert overview["overdue_sample"][0]["态"] == states.超时
    assert pending["id"] not in {a["id"] for a in overview["overdue_sample"]}

    # HTTP 总览同样见真态。
    resp = await client.get("/api/overview")
    body = await resp.get_json()
    assert body["overdue_alerts"] == 1
    assert body["state_aligned"] is True
    assert body["rskover_chip"] != "假绿"


async def test_shadow_archive_never_read_by_live_scan(client):
    """现行扫描只读真逾期集；影子沉档正反分查，互不污染。"""
    from services import 风控 as risk_svc

    await _login(client)
    with _connect() as conn:
        real = risk_svc.raise_alert(conn, "预警", "处置超时", "真逾期件")
        risk_svc.mark_timeout_alert(conn, real["id"])
        # 影子里再写一条与正式态相反的记录。
        risk_svc.shadow_archive_alert(conn, real["id"], 标反=True)

        live_overdue = {a["id"] for a in risk_svc.list_overdue_alerts(conn)}
        shadow_rows = risk_svc.list_shadow_archive(conn)

    assert real["id"] in live_overdue, "正式扫描读真逾期集，不能被影子标反带偏"
    assert any(r["告警_id"] == real["id"] and r["影子态"] != r["正式态"] for r in shadow_rows)
    # 影子表只供对账，正式逾期集不读它，数量不翻倍。
    assert len(live_overdue) == 1


async def test_reconcile_detects_and_repairs_inversion(client):
    """双写两轨对账能识别标反并按枚举真值回刷，修复后对齐。"""
    from services.rskover import reconcile_lane

    await _login(client)
    with _connect() as conn:
        snap = reconcile_lane("quant-bug-13 对账")

    assert snap["aligned"] is True
    assert snap["truth"] != "标记写反"
    assert snap["panel_pack_mismatch"] is False
    assert snap["active_read"] == "overdue_set"
