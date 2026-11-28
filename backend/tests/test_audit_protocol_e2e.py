"""HTTP 端到端：旧页提交审核→切新版部署→两端复查→港口放行→回滚后再查。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import SEED_ROWS
from app.services.audit_protocol import AUDIT_CONSUMED, AUDIT_ISSUED, table_rows
from app.store import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_store(monkeypatch):
    backup = {name: [dict(row) for row in rows] for name, rows in store._tables.items()}
    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    for variable in ("AUDIT_PROTOCOL", "AUDIT_PROTOCOL_MODE"):
        monkeypatch.delenv(variable, raising=False)
    yield
    store._tables = backup


def _voyage() -> int:
    payload = client.post("/api/voyage", json={"values": {
        "船舶编号": 3, "航线编号": 3, "计划离港": "2026-12-01",
    }}).json()
    assert payload["ok"], payload
    return int(payload["entry"]["id"])


def _confirmed_port_call(voyage_id: int, port: str) -> int:
    created = client.post("/api/port_call", json={"values": {
        "航次编号": voyage_id, "挂靠港口": port, "预计到港": "2026-12-03",
    }}).json()
    assert created["ok"], created
    port_call_id = int(created["entry"]["id"])
    confirmed = client.post(
        f"/api/port_call/{port_call_id}/actions", json={"action": "确认挂靠"}
    ).json()
    assert confirmed["ok"], confirmed
    return port_call_id


def _declaration(voyage_id: int, port: str) -> int:
    created = client.post("/api/clearance", json={"values": {
        "航次编号": voyage_id, "申报类型": "进出口", "申报港口": port,
    }}).json()
    assert created["ok"], created
    return int(created["entry"]["id"])


def test_full_handover_walkthrough(monkeypatch):
    voyage_id = _voyage()
    first_port_call = _confirmed_port_call(voyage_id, "上海港")
    declaration_id = _declaration(voyage_id, "上海港")

    # 1. 旧页面提交审核：同港只有一条已确认挂靠，可唯一识别。
    legacy = client.post(
        f"/api/clearance/{declaration_id}/actions", json={"action": "审核申报"}
    ).json()
    assert legacy["ok"] is True, legacy
    assert legacy["audit_result"]["挂靠编号"] == first_port_call
    handle = legacy["audit_result"]["办理单号"]

    # 2. 切换到新版部署环境（默认 v2），补报同港第二条挂靠并确认。
    monkeypatch.setenv("AUDIT_PROTOCOL", "v2")
    second_port_call = _confirmed_port_call(voyage_id, "上海港")

    # 3. 新页用明确挂靠号重提同一次业务：必须冲突，不能两条结果分别生效。
    conflict = client.post(
        f"/api/clearance/{declaration_id}/audit",
        json={"挂靠编号": second_port_call},
    ).json()
    assert conflict["ok"] is False, conflict
    assert conflict["code"] == "CONFLICT"
    assert conflict["existing"]["办理单号"] == handle
    assert conflict["existing"]["挂靠编号"] == first_port_call
    assert len(table_rows()) == 1

    # 4. 从两端复查这份申报：两处都核对到「哪次挂靠已办」。
    declaration_review = client.get(
        f"/api/clearance/{declaration_id}/audit-result"
    ).json()
    assert declaration_review["protocol"] == "v2"
    assert declaration_review["已签发"] is True
    assert declaration_review["effective_result"]["办理单号"] == handle
    assert declaration_review["effective_result"]["挂靠编号"] == first_port_call
    marker = client.get(f"/api/clearance/{declaration_id}").json()["港次审核标记"]
    assert {"办理单号": handle, "挂靠编号": first_port_call}.items() <= marker[0].items()

    handled_port_call = client.get(f"/api/port_call/{first_port_call}/audit-result").json()
    assert handled_port_call["可放行"] is True
    assert handled_port_call["已办挂靠编号"] == first_port_call

    unhandled_port_call = client.get(f"/api/port_call/{second_port_call}/audit-result").json()
    assert unhandled_port_call["可放行"] is False
    assert unhandled_port_call["effective_result"] is None
    assert f"挂靠 {first_port_call}" in unhandled_port_call["放行说明"]

    # 5. 尝试港口放行：只有指向已签发结果的挂靠能放行。
    released = client.post(f"/api/port_call/{first_port_call}/release", json={}).json()
    assert released["ok"] is True, released
    assert released["audit_result"]["status"] == AUDIT_CONSUMED
    rejected = client.post(f"/api/port_call/{second_port_call}/release", json={}).json()
    assert rejected["ok"] is False, rejected
    assert rejected["code"] == "NO_AUDIT_RESULT"
    assert f"挂靠 {first_port_call}" in rejected["message"]
    assert store.find("port_call", second_port_call)["status"] == "已确认"

    # 6. 回滚到兼容入口：已签发的港次审核结果仍可按原申报单号查询。
    monkeypatch.setenv("AUDIT_PROTOCOL", "v1")
    assert client.get("/api/clearance/protocol").json()["协议版本"] == "v1"
    rolled_back_review = client.get(
        f"/api/clearance/{declaration_id}/audit-result"
    ).json()
    assert rolled_back_review["已签发"] is True
    assert rolled_back_review["issued_result"]["办理单号"] == handle
    assert rolled_back_review["issued_result"]["挂靠编号"] == first_port_call
    assert rolled_back_review["issued_result"]["status"] == AUDIT_CONSUMED

    # 回滚模式下旧入口仍能处理可唯一匹配的申报并得到港次审核结果。
    another_declaration = _declaration(voyage_id, "上海港")
    # 上海港现在有两条挂靠（一条已离港、一条已确认），旧入口仍按「已确认」唯一识别。
    rolled_back_legacy = client.post(
        f"/api/clearance/{another_declaration}/actions", json={"action": "审核申报"}
    ).json()
    assert rolled_back_legacy["ok"] is True, rolled_back_legacy
    assert rolled_back_legacy["protocol"] == "v1"
    assert rolled_back_legacy["audit_result"]["挂靠编号"] == second_port_call
    assert rolled_back_legacy["audit_result"]["status"] == AUDIT_ISSUED
