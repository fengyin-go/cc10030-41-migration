"""港口挂靠领域服务：跨模块业务链路（航次→挂靠、挂靠→通关、港次审核结果→放行）校验。"""
from __future__ import annotations

from typing import Any

from app.services.audit_protocol import (
    ACTIVE_AUDIT_STATUSES,
    audit_packet_for_declaration,
    audits_for_port_call,
    consume_port_call_audit,
    port_call_audit_packet,
)
from app.services.base import BaseModuleService
from app.services.cross_module import port_call_in_sequence, voyage_exists

RELEASE_ACTIONS = ("港口放行", "申报离港")


class PortCallService(BaseModuleService):
    MODULE = "port_call"
    ENTITY = "挂靠记录"
    OPERATION_TERM = "确认挂靠"
    LIST_FIELDS = [
        "航次编号", "挂靠港口", "预计到港", "实际到港", "离港时间", "停留原因",
        "代理人员", "审核结果编号", "审核办理单号", "备注说明",
    ]
    REQUIRED_FIELDS = ["航次编号", "挂靠港口", "预计到港"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已离港"]
    ACTION_RULES = {
        "确认挂靠": "已确认",
        "延长停留": "待确认",
        "申报离港": "已离港",
        "港口放行": "已离港",
    }
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]] | tuple[dict[str, Any] | None, str]:
        # 跨模块校验必须在创建条目之前执行，避免自身条目影响顺序判断

        # 跨模块校验：航次必须存在
        voyage_id = values.get("航次编号", "")
        if voyage_id:
            ok, msg = voyage_exists(voyage_id)
            if not ok:
                return None, f"挂靠登记失败：{msg}"

        # 跨模块校验：前一个挂靠必须已离港
        if voyage_id:
            ok, msg = port_call_in_sequence(voyage_id)
            if not ok:
                return None, f"挂靠登记失败：{msg}"

        # 基础必填校验和创建
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        return entry, []

    def audit_packet(self, port_call_id: int) -> dict[str, Any]:
        """放行前核对：该挂靠指向哪条港次审核结果、同港哪次挂靠已办。"""
        return port_call_audit_packet(port_call_id)

    def release(self, port_call_id: int, *, operator: str = "港口放行") -> dict[str, Any]:
        """放行只消费明确指向该挂靠编号的港次审核结果。"""
        return consume_port_call_audit(port_call_id, operator=operator)

    def declaration_packet(self, declaration_id: int) -> dict[str, Any]:
        return audit_packet_for_declaration(declaration_id)

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action in RELEASE_ACTIONS:
            result = consume_port_call_audit(entry_id)
            entry = self.get_entry(entry_id)
            if not result.get("ok"):
                return None, f"{action}失败：{result.get('message', '')}"
            return entry, result.get("message", "港口挂靠已放行")

        # 已签发港次审核结果的挂靠不能被退回待确认，否则结果会指向一条不可放行的挂靠。
        if action == "延长停留":
            bound = audits_for_port_call(entry_id, ACTIVE_AUDIT_STATUSES)
            if bound:
                return None, (
                    f"挂靠编号 {entry_id} 已有生效中的港次审核结果（办理单 "
                    f"{bound[0].get('办理单号')}），不能退回待确认；请先撤销审核结果"
                )
        return super().run_action(entry_id, action)
