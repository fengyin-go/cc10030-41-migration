"""审核协议迁移测试：旧页唯一识别、新版指定挂靠、办理冲突、放行消费与回滚查询。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.audit_protocol import (
    AUDIT_CONSUMED,
    AUDIT_ISSUED,
    table_rows,
)
from app.services.clearance import ClearanceService
from app.services.port_call import PortCallService
from app.services.voyage import VoyageService
from app.store import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_store(monkeypatch):
    """每个用例重建内存数据，避免审核结果在用例间串味。"""
    from app.seed import SEED_ROWS

    backup = {name: [dict(row) for row in rows] for name, rows in store._tables.items()}
    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    monkeypatch.delenv("AUDIT_PROTOCOL", raising=False)
    monkeypatch.delenv("AUDIT_PROTOCOL_MODE", raising=False)
    yield
    store._tables = backup
    table_rows().clear()


def create_voyage() -> int:
    entry, result = VoyageService().create_entry({
        "船舶编号": 3,
        "航线编号": 3,
        "计划离港": "2026-12-01",
    })
    assert entry is not None, result
    return int(entry["id"])


def create_confirmed_port_call(voyage_id: int, port: str) -> int:
    svc = PortCallService()
    entry, result = svc.create_entry({
        "航次编号": voyage_id,
        "挂靠港口": port,
        "预计到港": "2026-12-03",
    })
    assert entry is not None, result
    changed, message = svc.run_action(int(entry["id"]), "确认挂靠")
    assert changed is not None, message
    return int(entry["id"])


def create_clearance(voyage_id: int, port: str, declaration_type: str = "进出口") -> int:
    svc = ClearanceService()
    entry, result = svc.create_entry({
        "航次编号": voyage_id,
        "申报类型": declaration_type,
        "申报港口": port,
    })
    assert entry is not None, result
    return int(entry["id"])


def legacy_audit(clearance_id: int) -> dict:
    response = client.post(
        f"/api/clearance/{clearance_id}/actions",
        json={"action": "审核申报"},
    )
    return response.json()


def new_audit(clearance_id: int, port_call_id: int) -> dict:
    response = client.post(
        f"/api/clearance/{clearance_id}/audit",
        json={"挂靠编号": port_call_id},
    )
    return response.json()


class TestLegacyAuditUnique:
    """旧页面：挂靠可唯一识别时继续生效并拿到港次审核结果。"""

    def test_unique_port_call_issues_result(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        payload = legacy_audit(clearance_id)
        assert payload["ok"] is True, payload
        result = payload["audit_result"]
        assert result["挂靠编号"] == port_call_id
        assert result["来源协议"] == "v1"
        assert result["status"] == AUDIT_ISSUED
        assert result["申报单号"] == clearance_id

        declaration = store.find("clearance", clearance_id)
        assert declaration["status"] == "审核通过"
        assert declaration["挂靠编号"] == port_call_id
        assert declaration["办理单号"] == result["办理单号"]

    def test_no_confirmed_port_call_blocks_legacy(self):
        voyage_id = create_voyage()
        clearance_id = create_clearance(voyage_id, "上海港")
        payload = legacy_audit(clearance_id)
        assert payload["ok"] is False
        assert payload.get("code") == "NO_PORT_CALL"
        assert "唯一" in payload["message"] or "已确认" in payload["message"]
        assert store.find("clearance", clearance_id)["status"] != "审核通过"

    def test_ambiguous_port_calls_block_legacy(self):
        voyage_id = create_voyage()
        first = create_confirmed_port_call(voyage_id, "上海港")
        second = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        payload = legacy_audit(clearance_id)
        assert payload["ok"] is False, payload
        assert payload.get("code") == "AMBIGUOUS_PORT_CALL"
        candidate_ids = {item["挂靠编号"] for item in payload["candidates"]}
        assert candidate_ids == {first, second}
        # 旧请求不生效：申报单未被审核动过，也没有签发结果
        assert store.find("clearance", clearance_id)["status"] == "草稿"
        assert not any(
            row.get("申报单号") == clearance_id for row in table_rows()
        )

    def test_legacy_retry_is_idempotent(self):
        voyage_id = create_voyage()
        create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        first = legacy_audit(clearance_id)
        second = legacy_audit(clearance_id)
        assert second["ok"] is True
        assert second.get("code") == "IDEMPOTENT"
        assert first["audit_result"]["办理单号"] == second["audit_result"]["办理单号"]
        assert len([row for row in table_rows() if row.get("申报单号") == clearance_id]) == 1


class TestNewAuditExplicit:
    """新版办理单：可指定已确认挂靠编号；校验存在/状态/航次/港口。"""

    def test_explicit_port_call_issues_result(self):
        voyage_id = create_voyage()
        first = create_confirmed_port_call(voyage_id, "上海港")
        second = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        payload = new_audit(clearance_id, second)
        assert payload["ok"] is True, payload
        result = payload["audit_result"]
        assert result["挂靠编号"] == second
        assert result["来源协议"] == "v2"
        assert result["status"] == AUDIT_ISSUED
        # 旧页面此时也会因为挂靠不唯一而无法重提同一业务
        legacy = legacy_audit(clearance_id)
        assert legacy["ok"] is False
        assert legacy.get("code") == "CONFLICT"
        assert legacy["existing"]["挂靠编号"] == second

    def test_missing_port_call_rejected(self):
        voyage_id = create_voyage()
        clearance_id = create_clearance(voyage_id, "上海港")
        payload = new_audit(clearance_id, 999)
        assert payload["ok"] is False
        assert payload.get("code") == "PORT_CALL_NOT_FOUND"

    def test_unconfirmed_port_call_rejected(self):
        voyage_id = create_voyage()
        svc = PortCallService()
        entry, _ = svc.create_entry({
            "航次编号": voyage_id,
            "挂靠港口": "上海港",
            "预计到港": "2026-12-03",
        })
        clearance_id = create_clearance(voyage_id, "上海港")
        payload = new_audit(clearance_id, int(entry["id"]))
        assert payload["ok"] is False
        assert payload.get("code") == "PORT_CALL_NOT_CONFIRMED"

    def test_port_call_from_other_voyage_rejected(self):
        voyage_id = create_voyage()
        other_voyage = create_voyage()
        other_port_call = create_confirmed_port_call(other_voyage, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")
        payload = new_audit(clearance_id, other_port_call)
        assert payload["ok"] is False
        assert payload.get("code") == "PORT_CALL_VOYAGE_MISMATCH"

    def test_port_call_wrong_port_rejected(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "宁波港")
        clearance_id = create_clearance(voyage_id, "上海港")
        payload = new_audit(clearance_id, port_call_id)
        assert payload["ok"] is False
        assert payload.get("code") == "PORT_CALL_PORT_MISMATCH"

    def test_rolled_back_protocol_disables_new_entry(self, monkeypatch):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")
        monkeypatch.setenv("AUDIT_PROTOCOL", "v1")

        payload = new_audit(clearance_id, port_call_id)
        assert payload["ok"] is False
        assert payload.get("code") == "PROTOCOL_ROLLED_BACK"
        # 回滚后旧入口仍可继续办理
        legacy = legacy_audit(clearance_id)
        assert legacy["ok"] is True


class TestHandoverConflict:
    """旧页一笔审核在途 + 部署切新版 + 补报同港挂靠：不得新旧两页分别生效。"""

    def build_scenario(self):
        voyage_id = create_voyage()
        first = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        # 旧页面先提交审核（此时同港只有一条已确认挂靠，可唯一识别）。
        legacy = legacy_audit(clearance_id)
        assert legacy["ok"] is True, legacy
        assert legacy["audit_result"]["挂靠编号"] == first

        # 切换到新版部署后，同港第二条挂靠补报并确认。
        second = create_confirmed_port_call(voyage_id, "上海港")
        return voyage_id, first, second, clearance_id, legacy

    def test_new_page_resubmit_conflicts(self):
        _, first, second, clearance_id, legacy = self.build_scenario()

        payload = new_audit(clearance_id, second)
        assert payload["ok"] is False, payload
        assert payload.get("code") == "CONFLICT"
        existing = payload["existing"]
        assert existing["挂靠编号"] == first
        assert existing["来源协议"] == "v1"
        assert existing["办理单号"] == legacy["audit_result"]["办理单号"]

        # 只有一条港次审核结果，不能由新旧两页分别生效
        assert len([row for row in table_rows() if row.get("申报单号") == clearance_id]) == 1
        assert store.find("clearance", clearance_id)["挂靠编号"] == first

    def test_both_ends_show_which_port_call_was_handled(self):
        _, first, second, clearance_id, legacy = self.build_scenario()

        declaration_packet = client.get(f"/api/clearance/{clearance_id}/audit-result").json()
        assert declaration_packet["ok"] is True
        assert declaration_packet["已签发"] is True
        assert declaration_packet["effective_result"]["挂靠编号"] == first
        assert declaration_packet["effective_result"]["办理单号"] == legacy["audit_result"]["办理单号"]
        # 失败的新请求后，按原申报单号仍然只能看到第一条挂靠的结果
        new_audit(clearance_id, second)
        packet_again = client.get(f"/api/clearance/{clearance_id}/audit-result").json()
        assert {item["挂靠编号"] for item in packet_again["audit_results"]} == {first}

        first_packet = client.get(f"/api/port_call/{first}/audit-result").json()
        assert first_packet["可放行"] is True
        assert first_packet["已办挂靠编号"] == first

        second_packet = client.get(f"/api/port_call/{second}/audit-result").json()
        assert second_packet["可放行"] is False
        assert second_packet["effective_result"] is None
        assert f"挂靠 {first}" in second_packet["放行说明"]

    def test_release_consumes_only_bound_result(self):
        _, first, second, clearance_id, legacy = self.build_scenario()

        # 新页指向第二条挂靠重提失败后，两处放行前核对结果一致。
        new_audit(clearance_id, second)

        ok_release = client.post(f"/api/port_call/{first}/release", json={}).json()
        assert ok_release["ok"] is True
        assert ok_release["code"] == "RELEASED"
        assert ok_release["audit_result"]["挂靠编号"] == first
        assert ok_release["audit_result"]["status"] == AUDIT_CONSUMED

        rejected = client.post(f"/api/port_call/{second}/release", json={}).json()
        assert rejected["ok"] is False
        assert rejected.get("code") == "NO_AUDIT_RESULT"
        assert f"挂靠 {first}" in rejected["message"]

        # 第一条已放行，第二条挂靠仍留在已确认状态，不能被这条结果放行
        assert store.find("port_call", first)["status"] == "已离港"
        assert store.find("port_call", second)["status"] == "已确认"

        # 消费之后再想换挂靠补办，同样被已办结果拦住
        after = new_audit(clearance_id, second)
        assert after["ok"] is False
        assert after.get("code") == "ALREADY_HANDLED"
        assert after["existing"]["挂靠编号"] == first

    def test_release_is_idempotent(self):
        _, first, _, _, _ = self.build_scenario()
        first_release = client.post(f"/api/port_call/{first}/release", json={}).json()
        second_release = client.post(f"/api/port_call/{first}/release", json={}).json()
        assert first_release["ok"] is True
        assert second_release["ok"] is True
        assert second_release["code"] == "ALREADY_RELEASED"
        assert second_release["audit_result"]["status"] == AUDIT_CONSUMED


class TestRollbackQuery:
    """回滚到旧入口后，已签发的港次审核结果仍可按原申报单号查询。"""

    def test_result_query_survives_rollback(self, monkeypatch):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        issued = legacy_audit(clearance_id)
        assert issued["ok"] is True
        handle = issued["audit_result"]["办理单号"]

        monkeypatch.setenv("AUDIT_PROTOCOL", "v1")
        packet = client.get(f"/api/clearance/{clearance_id}/audit-result").json()
        assert packet["protocol"] == "v1"
        assert packet["new_protocol_enabled"] is False
        assert packet["已签发"] is True
        assert packet["issued_result"]["办理单号"] == handle
        assert packet["issued_result"]["挂靠编号"] == port_call_id
        assert packet["issued_result"]["来源协议"] == "v1"

        protocol = client.get("/api/clearance/protocol").json()
        assert protocol["协议版本"] == "v1"
        assert protocol["rollback_compatible"] is True

    def test_result_query_after_consumption(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")
        issued = legacy_audit(clearance_id)
        client.post(f"/api/port_call/{port_call_id}/release", json={})

        packet = client.get(f"/api/clearance/{clearance_id}/audit-result").json()
        assert packet["已签发"] is True
        assert packet["issued_result"]["办理单号"] == issued["audit_result"]["办理单号"]
        assert packet["issued_result"]["status"] == AUDIT_CONSUMED


class TestProtocolInfo:
    def test_default_protocol_is_v2(self, monkeypatch):
        monkeypatch.delenv("AUDIT_PROTOCOL", raising=False)
        info = client.get("/api/clearance/protocol").json()
        assert info["协议版本"] == "v2"
        assert info["new_protocol_enabled"] is True
        assert any(
            item["path"] == "/api/clearance/{id}/actions"
            for item in [info["legacy_entry"]]
        )

    def test_legacy_and_new_entries_both_listed(self):
        info = client.get("/api/clearance/protocol").json()
        assert info["legacy_entry"]["action"] == "审核申报"
        assert info["new_entry"]["path"] == "/api/clearance/{id}/audit"
        assert info["result_query"]["by_declaration"] == "/api/clearance/{id}/audit-result"

    def test_audit_results_index(self, monkeypatch):
        voyage_id = create_voyage()
        create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")
        legacy_audit(clearance_id)
        payload = client.get("/api/clearance/audit-results").json()
        assert payload["total"] == 1
        assert payload["items"][0]["申报单号"] == clearance_id


def test_generic_clearance_action_still_works():
    """回归：非审核动作仍走通用流转，不被协议分派影响。"""
    voyage_id = create_voyage()
    clearance_id = create_clearance(voyage_id, "上海港")
    response = client.post(
        f"/api/clearance/{clearance_id}/actions",
        json={"action": "标记失效"},
    ).json()
    assert response["ok"] is True
    assert store.find("clearance", clearance_id)["status"] == "已失效"


class TestDeclarationScoping:
    """冲突以申报单为单位：不同申报单各自可办；同一挂靠不能对应两条结果。"""

    def test_two_declarations_for_different_port_calls_both_issue(self):
        voyage_id = create_voyage()
        first = create_confirmed_port_call(voyage_id, "上海港")
        second = create_confirmed_port_call(voyage_id, "上海港")
        first_declaration = create_clearance(voyage_id, "上海港")
        second_declaration = create_clearance(voyage_id, "上海港")

        # 旧页在第一张申报单上无法唯一识别挂靠 -> 不生效
        assert legacy_audit(first_declaration)["ok"] is False

        # 两张申报单在新版办理单上分别指定不同挂靠，各自签发一次结果
        first_payload = new_audit(first_declaration, first)
        second_payload = new_audit(second_declaration, second)
        assert first_payload["ok"] is True, first_payload
        assert second_payload["ok"] is True, second_payload
        assert first_payload["audit_result"]["办理单号"] != second_payload["audit_result"]["办理单号"]
        assert len(table_rows()) == 2

    def test_port_call_bound_to_one_declaration_rejects_other(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        first_declaration = create_clearance(voyage_id, "上海港")
        second_declaration = create_clearance(voyage_id, "上海港")

        assert new_audit(first_declaration, port_call_id)["ok"] is True
        payload = new_audit(second_declaration, port_call_id)
        assert payload["ok"] is False
        assert payload.get("code") == "CONFLICT"
        assert payload["existing"]["申报单号"] == first_declaration
        assert payload["existing"]["挂靠编号"] == port_call_id

    def test_same_declaration_new_port_call_conflicts(self):
        voyage_id = create_voyage()
        first = create_confirmed_port_call(voyage_id, "上海港")
        second = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        assert new_audit(clearance_id, first)["ok"] is True
        payload = new_audit(clearance_id, second)
        assert payload["ok"] is False
        assert payload.get("code") == "CONFLICT"
        assert payload["existing"]["挂靠编号"] == first


class TestRevokeFlow:
    """退回补充会撤销未消费结果，释放同一次业务可重新办理。"""

    def test_return_for_supplement_revokes_result(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        issued = legacy_audit(clearance_id)
        assert issued["ok"] is True

        client.post(f"/api/clearance/{clearance_id}/actions", json={"action": "退回补充"})
        assert table_rows()[0]["status"] == "已撤销"
        assert "办理单号" not in store.find("clearance", clearance_id)

        # 撤销后可以重新办理，并生成新的办理单
        again = legacy_audit(clearance_id)
        assert again["ok"] is True
        assert again["audit_result"]["办理单号"] != issued["audit_result"]["办理单号"]

    def test_consumed_result_cannot_be_revoked(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")
        legacy_audit(clearance_id)
        client.post(f"/api/port_call/{port_call_id}/release", json={})

        client.post(f"/api/clearance/{clearance_id}/actions", json={"action": "标记失效"})
        assert table_rows()[0]["status"] == AUDIT_CONSUMED


class TestPortCallStateGuard:
    """已签发结果的挂靠不能被退回待确认；放行前保持可核对。"""

    def test_cannot_extend_stay_after_audit_issued(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")
        assert legacy_audit(clearance_id)["ok"] is True

        response = client.post(
            f"/api/port_call/{port_call_id}/actions", json={"action": "延长停留"}
        ).json()
        assert response["ok"] is False
        assert "不能退回待确认" in response["message"]
        assert store.find("port_call", port_call_id)["status"] == "已确认"

    def test_can_extend_stay_without_audit(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        response = client.post(
            f"/api/port_call/{port_call_id}/actions", json={"action": "延长停留"}
        ).json()
        assert response["ok"] is True


class TestConsumedIdempotency:
    """已放行的结果被旧页重复提交时指向原办理单，不签发新结果。"""

    def test_legacy_resubmit_after_release_returns_original(self):
        voyage_id = create_voyage()
        port_call_id = create_confirmed_port_call(voyage_id, "上海港")
        clearance_id = create_clearance(voyage_id, "上海港")

        issued = legacy_audit(clearance_id)
        assert issued["ok"] is True
        client.post(f"/api/port_call/{port_call_id}/release", json={})

        again = legacy_audit(clearance_id)
        assert again["ok"] is True
        assert again["code"] == "IDEMPOTENT"
        assert again["audit_result"]["办理单号"] == issued["audit_result"]["办理单号"]
        assert len(table_rows()) == 1
