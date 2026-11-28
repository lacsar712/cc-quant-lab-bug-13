"""夹具 JSON 读取与导入辅助。"""
from __future__ import annotations

import json
from pathlib import Path

from app.config import Config

from services import 告警态 as states


#: 超时告警夹具键（quant-bug-13-告警标反 复现入口）。
TIMEOUT_ALERT_KEY = "timeout_alert"


def list_fixtures() -> list[dict]:
    folder = Config.fixtures_dir()
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.glob("*.json")):
        out.append({"name": p.name, "bytes": p.stat().st_size})
    return out


def read_fixture(name: str) -> dict:
    path = Config.fixtures_dir() / name
    if not path.is_file() or ".." in name:
        return {"ok": False, "error": "文件不存在"}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"ok": True, "name": name, "data": data}


def symbol_catalog_fixture() -> dict:
    path = Config.fixtures_dir() / "symbols.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "catalog": "offline-demo",
        "items": [
            {"code": "IF主连", "name": "沪深300股指期货"},
            {"code": "AU主连", "name": "黄金期货"},
        ],
    }


def risk_alert_fixture_catalog() -> dict:
    """风控告警夹具目录：含超时告警键。"""
    path = Config.fixtures_dir() / "risk_alerts.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "catalog": "risk-alert-offline",
        "items": [
            {
                "key": TIMEOUT_ALERT_KEY,
                "级别": "预警",
                "类别": "处置超时",
                "摘要": "超时未处置告警",
                "态": states.超时,
            }
        ],
    }


def load_risk_alert_fixture(conn, key: str = TIMEOUT_ALERT_KEY) -> dict:
    """按夹具键导入风控告警。

    超时告警键直接写真逾期态（枚举真值），并双写一条影子沉档用于对账；
    现行扫描只读正式真逾期集，影子不回灌。
    """
    from services import 风控 as risk_svc

    catalog = risk_alert_fixture_catalog()
    spec = next((it for it in catalog.get("items", []) if it.get("key") == key), None)
    if spec is None:
        return {"ok": False, "error": f"夹具键不存在: {key}"}

    alert = risk_svc.raise_alert(
        conn,
        spec.get("级别", "预警"),
        spec.get("类别", "处置超时"),
        spec.get("摘要", "超时未处置告警"),
        detail=f"fixture:{key}",
        处置期限=spec.get("处置期限"),
    )
    aid = alert["id"]
    if spec.get("态") == states.超时:
        risk_svc.mark_timeout_alert(conn, aid)
        # 双写两轨：影子沉档留一条与正式态相反的标反记录，仅供正反分查对账。
        risk_svc.shadow_archive_alert(conn, aid, 标反=True)
    return {
        "ok": True,
        "key": key,
        "alert_id": aid,
        "态": states.超时 if spec.get("态") == states.超时 else states.待处置,
    }