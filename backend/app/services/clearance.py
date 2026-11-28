"""通关申报领域服务：跨模块业务链路（挂靠→通关）校验与审核协议迁移。

旧页面仍执行「审核申报」动作：后端只在挂靠可唯一识别时继续生效。
新版办理单通过 ``audit_clearance`` 明确指定已确认的挂靠编号。
两条入口共用同一张港次审核结果表，同一次审核不会由新旧两页分别生效。
"""
from __future__ import annotations

from typing import Any

from app.services.audit_protocol import (
    AUDIT_CONSUMED,
    LEGACY_ACTION,
    PROTOCOL_V1,
    PROTOCOL_V2,
    active_audit_for_declaration,
    audits_for_declaration,
    audit_marker,
    audit_packet_for_declaration,
    business_key,
    consume_port_call_audit,
    detect_conflict,
    find_existing_audit,
    issue_audit,
    resolve_unique_port_call,
    revoke_audits,
    serialize_audit,
    table_rows,
    validate_explicit_port_call,
)
from app.services.base import BaseModuleService
from app.services.cross_module import voyage_exists

# 新登记的申报单停留在草稿，提交审核与再次审核都允许；已失效的不再办理。
AUDITABLE_DECLARATION_STATUSES = ("草稿", "待审核", "审核通过")


class AuditOutcome:
    """审核动作的返回结构：兼容旧路由的 (entry, message)，同时挂上协议细节。"""

    def __init__(
        self,
        entry: dict[str, Any] | None,
        message: str,
        *,
        ok: bool | None = None,
        code: str = "",
        data: dict[str, Any] | None = None,
    ) -> None:
        self.entry = entry
        self.message = message
        self.ok = ok if ok is not None else entry is not None
        self.code = code
        self.data = data or {}

    @property
    def protocol(self) -> str:
        return self.data.get("protocol", PROTOCOL_V1)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "code": self.code,
            "protocol": self.protocol,
            **self.data,
        }

    def __iter__(self):
        return iter((self.entry, self.message))


class ClearanceService(BaseModuleService):
    MODULE = "clearance"
    ENTITY = "申报单"
    OPERATION_TERM = "审核申报"
    LIST_FIELDS = [
        "航次编号", "申报类型", "申报港口", "挂靠编号", "办理单号",
        "提交时间", "审批状态", "海关编号", "有效期", "备注说明",
    ]
    REQUIRED_FIELDS = ["航次编号", "申报类型", "申报港口"]
    STATUS_ORDER = ["草稿", "待审核", "审核通过", "已失效"]
    ACTION_RULES = {
        "审核申报": "审核通过",
        "退回补充": "草稿",
        "标记失效": "已失效",
        "港口放行": "审核通过",
    }
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]] | tuple[dict[str, Any] | None, str]:
        # 基础必填校验
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing

        # 跨模块校验：航次必须存在
        voyage_id = values.get("航次编号", "")
        if voyage_id:
            ok, msg = voyage_exists(voyage_id)
            if not ok:
                return None, f"申报登记失败：{msg}"

        # 挂靠编号与办理单号是审核协议字段：登记时留空，由审核动作写入。
        entry["挂靠编号"] = values.get("挂靠编号") or ""
        entry["办理单号"] = values.get("办理单号") or ""
        entry["业务键"] = business_key(entry)
        return entry, []

    def port_call_markers(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """申报行上展示「哪次挂靠已办」，供旧页和新页同时复核。"""
        packet = audit_packet_for_declaration(int(entry.get("id") or 0))
        results = packet.get("audit_results", [])
        markers = [
            {
                "办理单号": item.get("办理单号"),
                "挂靠编号": item.get("挂靠编号"),
                "状态": item.get("状态"),
                "来源协议": item.get("来源协议"),
            }
            for item in results
        ]
        effective = packet.get("effective_result") or {}
        if effective:
            markers.append({
                "办理单号": effective.get("办理单号"),
                "挂靠编号": effective.get("挂靠编号"),
                "状态": effective.get("状态"),
                "来源协议": effective.get("来源协议"),
                "当前": True,
            })
        elif entry.get("挂靠编号") not in (None, ""):
            # 结果已被撤销但申报行仍保留最后一次办理指针时，也明确标出。
            markers.append({
                "办理单号": entry.get("办理单号"),
                "挂靠编号": entry.get("挂靠编号"),
                "状态": "已撤销",
                "来源协议": entry.get("审核协议"),
                "当前": False,
            })
        return markers

    # ------------------------------------------------------------------ #
    # 新版办理单：明确指定挂靠编号
    # ------------------------------------------------------------------ #
    def audit_clearance(
        self,
        clearance_id: int,
        *,
        port_call_id: Any = None,
        handle_no: str | None = None,
        remark: str = "",
        source_protocol: str = PROTOCOL_V2,
    ) -> AuditOutcome:
        clearance = self.get_entry(clearance_id)
        if clearance is None:
            return AuditOutcome(
                None,
                f"申报单 {clearance_id} 不存在或已归档",
                ok=False,
                code="DECLARATION_NOT_FOUND",
                data={"protocol": source_protocol},
            )
        if clearance.get("status") not in AUDITABLE_DECLARATION_STATUSES:
            return AuditOutcome(
                None,
                f"申报单 {clearance_id} 当前为「{clearance.get('status', '')}」，只有待审核的申报可以办理审核",
                ok=False,
                code="DECLARATION_NOT_AUDITABLE",
                data={"protocol": source_protocol},
            )

        port_call, code, reason = validate_explicit_port_call(clearance, port_call_id)
        if port_call is None:
            return AuditOutcome(
                clearance,
                f"审核失败：{reason}",
                ok=False,
                code=code,
                data={"protocol": source_protocol},
            )
        port_call_id_int = int(port_call.get("id"))

        existing = find_existing_audit(
            clearance, clearance_id, port_call_id_int, source_protocol
        )
        if existing is not None:
            return AuditOutcome(
                clearance,
                f"办理单 {existing.get('办理单号')} 已办理挂靠编号 {port_call_id_int}，本次为重复提交",
                ok=True,
                code="IDEMPOTENT",
                data={
                    "protocol": source_protocol,
                    "audit_result": serialize_audit(existing),
                    "挂靠编号": port_call_id_int,
                },
            )

        conflict = detect_conflict(
            clearance, clearance_id, port_call_id_int, source_protocol
        )
        if conflict is not None:
            return AuditOutcome(
                clearance,
                conflict["message"],
                ok=False,
                code=conflict["code"],
                data={
                    "protocol": source_protocol,
                    "existing": conflict["existing"],
                    "挂靠编号": port_call_id_int,
                },
            )

        audit = issue_audit(
            clearance,
            port_call,
            source_protocol=source_protocol,
            handle_no=handle_no,
            remark=remark,
        )
        return AuditOutcome(
            clearance,
            f"审核完成：办理单 {audit.get('办理单号')} 已指定挂靠编号 {port_call_id_int}，"
            "已签发港次审核结果",
            ok=True,
            code="ISSUED",
            data={
                "protocol": source_protocol,
                "audit_result": serialize_audit(audit),
                "办理单号": audit.get("办理单号"),
                "挂靠编号": port_call_id_int,
            },
        )

    # ------------------------------------------------------------------ #
    # 旧页面兼容入口：只在挂靠可唯一识别时继续生效
    # ------------------------------------------------------------------ #
    def legacy_audit(
        self,
        clearance_id: int,
        *,
        handle_no: str | None = None,
        remark: str = "",
    ) -> AuditOutcome:
        clearance = self.get_entry(clearance_id)
        if clearance is None:
            return AuditOutcome(
                None,
                f"申报单 {clearance_id} 不存在或已归档",
                ok=False,
                code="DECLARATION_NOT_FOUND",
                data={"protocol": PROTOCOL_V1},
            )
        if clearance.get("status") not in AUDITABLE_DECLARATION_STATUSES:
            return AuditOutcome(
                None,
                f"申报单 {clearance_id} 当前为「{clearance.get('status', '')}」，只有待审核的申报可以办理审核",
                ok=False,
                code="DECLARATION_NOT_AUDITABLE",
                data={"protocol": PROTOCOL_V1},
            )

        # 已有生效中的港次审核结果时，先判定冲突：同一次审核不能由新旧两页分别生效。
        # 这一判断必须先于唯一识别，否则补报同港挂靠后旧页只会报「不唯一」，看不出哪次挂靠已办。
        active = active_audit_for_declaration(clearance_id)
        if active is not None:
            if (
                int(active.get("申报单号") or 0) == clearance_id
                and active.get("来源协议") == PROTOCOL_V1
            ):
                # 同一张旧申报单的重复提交：直接返回原办理单，保持幂等。
                return AuditOutcome(
                    clearance,
                    f"办理单 {active.get('办理单号')} 已办理挂靠编号 "
                    f"{active.get('挂靠编号')}，本次为重复提交",
                    ok=True,
                    code="IDEMPOTENT",
                    data={
                        "protocol": PROTOCOL_V1,
                        "audit_result": serialize_audit(active),
                        "挂靠编号": active.get("挂靠编号"),
                    },
                )
            return AuditOutcome(
                clearance,
                (
                    "办理冲突：同一次审核已由"
                    f"「{active.get('来源协议')}」入口（办理单 {active.get('办理单号')}）"
                    f"绑定挂靠编号 {active.get('挂靠编号')} 办理，"
                    "同一次审核不能由新旧两页分别生效；请直接查询该港次审核结果"
                ),
                ok=False,
                code="CONFLICT",
                data={
                    "protocol": PROTOCOL_V1,
                    "existing": audit_marker(active),
                    "挂靠编号": active.get("挂靠编号"),
                },
            )

        # 已放行消费的结果：旧页重复提交不再签发新的办理单，直接指向原结果。
        for consumed in audits_for_declaration(clearance_id, (AUDIT_CONSUMED,)):
            if consumed.get("来源协议") == PROTOCOL_V1:
                return AuditOutcome(
                    clearance,
                    f"办理单 {consumed.get('办理单号')} 已办理挂靠编号 "
                    f"{consumed.get('挂靠编号')} 并已放行，本次为重复提交",
                    ok=True,
                    code="IDEMPOTENT",
                    data={
                        "protocol": PROTOCOL_V1,
                        "audit_result": serialize_audit(consumed),
                        "挂靠编号": consumed.get("挂靠编号"),
                    },
                )

        # 旧页面自带挂靠编号时，按唯一识别结果校验它是否就是那条唯一挂靠。
        resolve = resolve_unique_port_call(clearance)
        explicit_value = clearance.get("挂靠编号")
        if explicit_value not in (None, "") and resolve.get("ok"):
            explicit_id = str(explicit_value).strip()
            unique_id = str(resolve["port_call"].get("id"))
            if explicit_id != unique_id:
                return AuditOutcome(
                    clearance,
                    "审核失败：申报单记录的挂靠编号与唯一识别结果不一致，旧协议无法继续生效",
                    ok=False,
                    code="PORT_CALL_CONFLICT",
                    data={"protocol": PROTOCOL_V1},
                )

        if not resolve.get("ok"):
            return AuditOutcome(
                clearance,
                f"审核失败：{resolve.get('message', '')}",
                ok=False,
                code=str(resolve.get("code", "NO_PORT_CALL")),
                data={
                    "protocol": PROTOCOL_V1,
                    "candidates": [
                        {"挂靠编号": row.get("id"), "挂靠港口": row.get("挂靠港口")}
                        for row in resolve.get("candidates", [])
                    ],
                },
            )

        port_call = resolve["port_call"]
        port_call_id_int = int(port_call.get("id"))

        conflict = detect_conflict(clearance, clearance_id, port_call_id_int, PROTOCOL_V1)
        if conflict is not None:
            return AuditOutcome(
                clearance,
                conflict["message"],
                ok=False,
                code=conflict["code"],
                data={
                    "protocol": PROTOCOL_V1,
                    "existing": conflict["existing"],
                    "挂靠编号": port_call_id_int,
                },
            )

        audit = issue_audit(
            clearance,
            port_call,
            source_protocol=PROTOCOL_V1,
            handle_no=handle_no,
            remark=remark or "旧页面审核申报",
        )
        return AuditOutcome(
            clearance,
            f"审核完成：挂靠编号 {port_call_id_int} 已唯一识别，办理单 "
            f"{audit.get('办理单号')} 已签发港次审核结果",
            ok=True,
            code="ISSUED",
            data={
                "protocol": PROTOCOL_V1,
                "audit_result": serialize_audit(audit),
                "办理单号": audit.get("办理单号"),
                "挂靠编号": port_call_id_int,
            },
        )

    def audit_packet(self, clearance_id: int) -> dict[str, Any]:
        """按原申报单号查询港次审核结果（回滚后依旧可用）。"""
        return audit_packet_for_declaration(clearance_id)

    def audit_results(self, status: str | None = None) -> list[dict[str, Any]]:
        return [
            serialize_audit(row)
            for row in table_rows()
            if not status or row.get("status") == status
        ]

    # ------------------------------------------------------------------ #
    # 动作分派：旧路由 POST /api/clearance/{id}/actions 仍然走这里
    # ------------------------------------------------------------------ #
    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == LEGACY_ACTION:
            outcome = self.legacy_audit(entry_id)
            self._last_outcome = outcome
            return outcome.entry, outcome.message

        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action in ("退回补充", "标记失效"):
            revoke_audits(entry_id, reason=f"申报单{action}")

        if action == "港口放行":
            # 动作兼容：按申报单上钉住的挂靠编号放行；未钉住时按唯一识别。
            port_call_id = entry.get("挂靠编号")
            if port_call_id in (None, ""):
                resolve = resolve_unique_port_call(entry)
                if not resolve.get("ok"):
                    return None, f"港口放行失败：{resolve.get('message', '')}"
                port_call_id = resolve["port_call"].get("id")
            result = consume_port_call_audit(int(port_call_id))
            if not result.get("ok"):
                return None, f"港口放行失败：{result.get('message', '')}"
            return entry, result.get("message", "港口挂靠已放行")

        return super().run_action(entry_id, action)

    def last_outcome(self) -> AuditOutcome | None:
        return getattr(self, "_last_outcome", None)
