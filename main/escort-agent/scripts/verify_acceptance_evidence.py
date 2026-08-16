#!/usr/bin/env python3
import argparse
from datetime import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


ALLOWED_STATUSES = {"pass", "partial", "failed", "not_applicable", "pending"}
ACCEPTANCE_SCOPES = {"first_phase", "single_integration"}
PASS_BLOCKING_STATUSES = {"partial", "failed", "pending", ""}
EXTERNAL_CHECKS = ("business_readback", "device_e2e", "alert_receipt", "queue_ack", "remote_kb")
FIRST_PHASE_REQUIRED_CHECKS = ("business_readback", "device_e2e", "alert_receipt", "remote_kb")
TOP_LEVEL_REQUIRED_FIELDS = (
    "evidence_id",
    "evidence_version",
    "environment",
    "config_profile",
    "started_at",
    "operator",
    "biz_serial_no",
    "commands",
    "evidence_files",
    "security_scan_result",
    "checks",
    "signoff",
    "result",
    "open_risks",
)
ALWAYS_REQUIRED_FILES = ("security-scan.md",)
REMOTE_KB_FILE_HINTS = (
    "remote-kb",
    "remote_kb",
    "remote_knowledge",
    "remote-knowledge",
    "knowledge-base",
    "emergency-knowledge",
    "knowledge",
    "kb-",
    "知识库",
)
TEXT_SUFFIXES = {".json", ".md", ".txt", ".log", ".csv", ".yaml", ".yml"}
MAX_SCAN_BYTES = 2 * 1024 * 1024

SENSITIVE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{16,}\b")),
    ("prefixed_token", re.compile(r"(?i)\b(?:sk|ak|rk|tk|tp|pat|ghp|gho|xoxb|xoxp)[-_][A-Za-z0-9_-]{16,}\b")),
    ("opaque_long_token", re.compile(r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9_-]{48,}\b)(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9_-]{48,}(?![A-Za-z0-9_-])")),
    (
        "secret_assignment",
        re.compile(
            r"(?i)\b(api[_-]?key|api[_-]?token|access[_-]?token|secret|password|authorization)\b"
            r"\s*[:=]\s*[\"']?[^\"'\s,;]{8,}"
        ),
    ),
    ("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    (
        "china_id_card",
        re.compile(r"(?<!\d)\d{6}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])\d{3}[0-9Xx](?!\d)"),
    ),
    ("vehicle_plate", re.compile(r"[\u4e00-\u9fa5][A-Z][A-Z0-9]{5,6}")),
    (
        "precise_coordinate",
        re.compile(
            r"(?i)(?:latitude|longitude|lat|lng|经度|纬度)[\"'\s:=：,]{1,12}-?\d{1,3}\.\d{4,}"
        ),
    ),
)


def verify_evidence_package(package_dir: Path) -> Dict[str, Any]:
    package_dir = Path(package_dir).resolve()
    report: Dict[str, Any] = {
        "code": 200,
        "status": "partial",
        "package_dir": str(package_dir),
        "acceptance_scope": "",
        "manifest_result": "",
        "checks": [],
        "missing_files": [],
        "sensitive_findings": [],
        "warnings": [],
    }

    if not package_dir.exists() or not package_dir.is_dir():
        _add_check(report, "package_dir", "failed", f"证据包目录不存在或不是目录: {package_dir}")
        return _finalize(report)

    manifest_path = package_dir / "manifest.json"
    if not manifest_path.exists():
        _add_check(report, "manifest", "failed", "缺少 manifest.json")
        return _finalize(report)

    manifest = _load_manifest(manifest_path, report)
    if manifest is None:
        return _finalize(report)

    manifest_result = str(manifest.get("result", "")).strip()
    report["manifest_result"] = manifest_result
    report["acceptance_scope"] = str(manifest.get("acceptance_scope", "")).strip()
    _validate_manifest_shape(manifest, report)

    evidence_files = _manifest_evidence_files(manifest, report)
    _validate_referenced_files(package_dir, evidence_files, report)
    _require_always_files(package_dir, evidence_files, report)
    _validate_conditional_files(package_dir, manifest, evidence_files, report)
    _validate_claimed_pass_evidence_content(package_dir, manifest, set(evidence_files), report)
    _validate_pass_claim(package_dir, manifest, evidence_files, report)
    _scan_sensitive_content(package_dir, evidence_files, report)

    return _finalize(report)


def _load_manifest(manifest_path: Path, report: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        _add_check(report, "manifest_json", "failed", f"manifest.json 不是合法 JSON: {exc}")
        return None
    except OSError as exc:
        _add_check(report, "manifest_json", "failed", f"manifest.json 读取失败: {exc}")
        return None
    if not isinstance(payload, dict):
        _add_check(report, "manifest_json", "failed", "manifest.json 顶层必须是对象")
        return None
    _add_check(report, "manifest_json", "ok", "manifest.json 可读取")
    return payload


def _validate_manifest_shape(manifest: Dict[str, Any], report: Dict[str, Any]) -> None:
    for field in TOP_LEVEL_REQUIRED_FIELDS:
        if field not in manifest:
            _add_check(report, f"manifest_field:{field}", "failed", f"manifest.json 缺少字段 {field}")

    result = str(manifest.get("result", "")).strip()
    if result not in ALLOWED_STATUSES:
        _add_check(report, "manifest_result", "failed", f"result 只能是 {sorted(ALLOWED_STATUSES)}")

    scope = str(manifest.get("acceptance_scope", "")).strip()
    if scope and scope not in ACCEPTANCE_SCOPES:
        _add_check(report, "manifest_acceptance_scope", "failed", f"acceptance_scope 只能是 {sorted(ACCEPTANCE_SCOPES)}")

    if not isinstance(manifest.get("commands", []), list):
        _add_check(report, "manifest_commands", "failed", "commands 必须是数组")
    if not isinstance(manifest.get("open_risks", []), list):
        _add_check(report, "manifest_open_risks", "failed", "open_risks 必须是数组")

    security_status = _status_of(manifest.get("security_scan_result"))
    if security_status and security_status not in ALLOWED_STATUSES:
        _add_check(report, "security_scan_status", "failed", "security_scan_result.status 非法")

    checks = manifest.get("checks", {})
    if not isinstance(checks, dict):
        _add_check(report, "manifest_checks", "failed", "checks 必须是对象")
        checks = {}
    for name in EXTERNAL_CHECKS:
        status = _status_of(checks.get(name))
        if status and status not in ALLOWED_STATUSES:
            _add_check(report, f"check_status:{name}", "failed", f"{name}.status 非法")

    signoff = manifest.get("signoff", {})
    if not isinstance(signoff, dict):
        _add_check(report, "manifest_signoff", "failed", "signoff 必须是对象")
        return
    for role in ("dev_result", "review_result", "supervisor_result"):
        if role not in signoff:
            _add_check(report, f"signoff:{role}", "failed", f"缺少签收字段 {role}")
            continue
        status = _status_of(signoff.get(role))
        if status not in ALLOWED_STATUSES:
            _add_check(report, f"signoff:{role}", "failed", f"{role}.status 非法")


def _manifest_evidence_files(manifest: Dict[str, Any], report: Dict[str, Any]) -> List[str]:
    files = manifest.get("evidence_files", [])
    if not isinstance(files, list):
        _add_check(report, "evidence_files", "failed", "evidence_files 必须是数组")
        return []
    normalized: List[str] = []
    for item in files:
        if not isinstance(item, str) or not item.strip():
            _add_check(report, "evidence_files", "failed", "evidence_files 只能包含非空字符串")
            continue
        normalized.append(item.strip())
    return normalized


def _validate_referenced_files(package_dir: Path, evidence_files: Iterable[str], report: Dict[str, Any]) -> None:
    for file_name in evidence_files:
        resolved, reason = _resolve_inside_package(package_dir, file_name)
        if reason:
            _add_missing(report, file_name, reason)
            continue
        if not resolved or not resolved.exists() or not resolved.is_file():
            _add_missing(report, file_name, "manifest evidence_files 引用的文件不存在")


def _require_always_files(package_dir: Path, evidence_files: Iterable[str], report: Dict[str, Any]) -> None:
    evidence_set = set(evidence_files)
    for file_name in ALWAYS_REQUIRED_FILES:
        if file_name not in evidence_set:
            report["warnings"].append(f"{file_name} 未列入 evidence_files")
        path = package_dir / file_name
        if not path.exists() or not path.is_file():
            _add_missing(report, file_name, "证据包必须包含安全扫描记录")


def _validate_conditional_files(
    package_dir: Path,
    manifest: Dict[str, Any],
    evidence_files: Iterable[str],
    report: Dict[str, Any],
) -> None:
    evidence_set = set(evidence_files)
    checks = manifest.get("checks", {}) if isinstance(manifest.get("checks", {}), dict) else {}
    requirements = {
        "business_readback": ("business-api-smoke-readonly.json", "business-api-smoke-mutating.json", "business-readback.md"),
        "device_e2e": ("xiaozhi-device-e2e.md",),
        "alert_receipt": ("alert-webhook-receipt.md",),
        "queue_ack": ("business-queue-ack.md",),
    }

    for check_name, file_names in requirements.items():
        if _status_of(checks.get(check_name)) != "pass":
            continue
        for file_name in file_names:
            if file_name not in evidence_set:
                _add_missing(report, file_name, f"{check_name}=pass 时必须列入 evidence_files")
            elif not (package_dir / file_name).exists():
                _add_missing(report, file_name, f"{check_name}=pass 时文件必须存在")

    if _status_of(checks.get("remote_kb")) == "pass" and not _has_remote_kb_file(evidence_set):
        _add_missing(report, "remote-kb.md", "remote_kb=pass 时必须提供远程知识库记录或等效受控证据")


def _validate_pass_claim(package_dir: Path, manifest: Dict[str, Any], evidence_files: Iterable[str], report: Dict[str, Any]) -> None:
    result = str(manifest.get("result", "")).strip()
    if result != "pass":
        return

    scope = str(manifest.get("acceptance_scope", "")).strip()
    report["acceptance_scope"] = scope
    if scope not in ACCEPTANCE_SCOPES:
        _add_check(
            report,
            "pass_claim:acceptance_scope",
            "failed",
            "result=pass 时必须显式声明 acceptance_scope=first_phase 或 single_integration",
        )
    elif scope == "single_integration":
        report["warnings"].append("single_integration pass 只代表单项联调证据包通过，不得作为第一阶段总体验收通过")

    security_status = _status_of(manifest.get("security_scan_result"))
    if security_status != "pass":
        _add_check(report, "pass_claim:security_scan", "failed", "result=pass 时 security_scan_result.status 必须为 pass")

    signoff = manifest.get("signoff", {}) if isinstance(manifest.get("signoff", {}), dict) else {}
    _validate_signoff_pass(signoff, report)

    checks = manifest.get("checks", {}) if isinstance(manifest.get("checks", {}), dict) else {}
    external_pass_count = 0
    for name in EXTERNAL_CHECKS:
        value = checks.get(name)
        status = _status_of(value)
        if status == "pass":
            external_pass_count += 1
            continue
        if status in PASS_BLOCKING_STATUSES:
            _add_check(report, f"pass_claim:{name}", "failed", f"result=pass 时 {name}.status 不能是 {status or 'missing'}")
        if status == "not_applicable" and not _reason_of(value):
            _add_check(report, f"pass_claim:{name}", "failed", f"result=pass 且 {name}=not_applicable 时必须写明原因")
    if external_pass_count == 0:
        _add_check(report, "pass_claim:external_evidence", "failed", "result=pass 至少需要一个外部验收项为 pass")
    if scope == "first_phase":
        _validate_first_phase_pass_claim(checks, report)

    open_risks = manifest.get("open_risks", [])
    if isinstance(open_risks, list) and open_risks:
        _add_check(report, "pass_claim:open_risks", "failed", "result=pass 时 open_risks 必须为空")


def _validate_first_phase_pass_claim(checks: Dict[str, Any], report: Dict[str, Any]) -> None:
    for name in FIRST_PHASE_REQUIRED_CHECKS:
        status = _status_of(checks.get(name))
        if status != "pass":
            _add_check(report, f"first_phase_pass:{name}", "failed", f"first_phase result=pass 时 {name}.status 必须为 pass")
    queue_status = _status_of(checks.get("queue_ack"))
    if queue_status == "pass":
        return
    queue_reason = _reason_of(checks.get("queue_ack"))
    if queue_status == "not_applicable" and _queue_disabled_reason(queue_reason):
        return
    _add_check(
        report,
        "first_phase_pass:queue_ack",
        "failed",
        "first_phase result=pass 时 queue_ack 必须为 pass；若不适用，必须提供 business_queue_enabled=false 或 queue_enabled=false 等显式配置证据",
    )


def _validate_signoff_pass(signoff: Dict[str, Any], report: Dict[str, Any]) -> None:
    expected_roles = {
        "dev_result": "developer-agent",
        "review_result": "review-agent",
        "supervisor_result": "supervisor-agent",
    }
    for field, expected_role in expected_roles.items():
        item = signoff.get(field) if isinstance(signoff, dict) else None
        if _status_of(item) != "pass":
            _add_check(report, f"pass_claim:{field}", "failed", f"result=pass 时 {field}.status 必须为 pass")
            continue
        if not isinstance(item, dict):
            _add_check(report, f"pass_claim:{field}:shape", "failed", f"result=pass 时 {field} 必须是对象")
            continue
        signed_by_role = str(item.get("signed_by_role") or "").strip()
        if signed_by_role != expected_role:
            _add_check(report, f"pass_claim:{field}:signed_by_role", "failed", f"result=pass 时 {field}.signed_by_role 必须为 {expected_role}")
        signed_at = str(item.get("signed_at") or "").strip()
        if not _parseable_datetime(signed_at):
            _add_check(report, f"pass_claim:{field}:signed_at", "failed", f"result=pass 时 {field}.signed_at 必须是非空 ISO 时间")


def _validate_pass_evidence_content(
    package_dir: Path,
    checks: Dict[str, Any],
    evidence_files: Set[str],
    report: Dict[str, Any],
    *,
    acceptance_scope: str = "",
) -> None:
    if _status_of(checks.get("business_readback")) == "pass":
        _validate_smoke_report(package_dir, "business-api-smoke-readonly.json", report, required_checks=("current_task",))
        _validate_smoke_report(
            package_dir,
            "business-api-smoke-mutating.json",
            report,
            required_checks=("status_update", "exception_create", "log_write"),
        )
        _validate_text_markers(
            package_dir,
            "business-readback.md",
            report,
            ("biz_serial_no", "target_status", "readback_status", "business_owner_confirmation", "evidence_refs"),
        )
        _validate_equal_markers(package_dir, "business-readback.md", report, "readback_status", "target_status")
        _validate_non_negative_marker(package_dir, "business-readback.md", report, "business_owner_confirmation")
        _validate_non_negative_marker(package_dir, "business-readback.md", report, "evidence_refs")
    if _status_of(checks.get("device_e2e")) == "pass":
        _validate_text_markers(
            package_dir,
            "xiaozhi-device-e2e.md",
            report,
            (
                "device_id_masked",
                "biz_serial_no",
                "agent_response_code",
                "device_status_before",
                "outbox_record_id",
                "xiaozhi_speak_result",
                "heard_on_device",
                "playback_receipt",
                "retry_evidence",
            ),
        )
        _validate_non_negative_marker(package_dir, "xiaozhi-device-e2e.md", report, "outbox_record_id")
        _validate_success_code_marker(package_dir, "xiaozhi-device-e2e.md", report, "agent_response_code")
        _validate_device_ready_marker(package_dir, "xiaozhi-device-e2e.md", report, "device_status_before")
        _validate_non_negative_marker(package_dir, "xiaozhi-device-e2e.md", report, "xiaozhi_speak_result")
        _validate_positive_marker(package_dir, "xiaozhi-device-e2e.md", report, "heard_on_device")
        _validate_playback_receipt_marker(package_dir, "xiaozhi-device-e2e.md", report)
    if _status_of(checks.get("alert_receipt")) == "pass":
        _validate_text_markers(
            package_dir,
            "alert-webhook-receipt.md",
            report,
            (
                "dead_letter_stream",
                "dead_letter_message_id",
                "alert_id",
                "alert_webhook_result",
                "external_delivery_ref",
                "receipt_payload",
                "human_response",
                "dead_letter_decision",
                "replay_or_ack_result",
            ),
        )
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "dead_letter_stream")
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "dead_letter_message_id")
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "alert_id")
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "alert_webhook_result")
        _validate_success_code_marker(package_dir, "alert-webhook-receipt.md", report, "alert_webhook_result")
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "external_delivery_ref")
        _validate_receipt_payload_marker(package_dir, "alert-webhook-receipt.md", report)
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "human_response")
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "dead_letter_decision")
        _validate_non_negative_marker(package_dir, "alert-webhook-receipt.md", report, "replay_or_ack_result")
    if _status_of(checks.get("queue_ack")) == "pass":
        _validate_text_markers(
            package_dir,
            "business-queue-ack.md",
            report,
            ("queue", "event_type", "biz_serial_no", "agent_publish_result", "business_queue_record", "consumer_ack"),
        )
        _validate_queue_agent_publish_marker(package_dir, "business-queue-ack.md", report)
        _validate_queue_business_record_marker(package_dir, "business-queue-ack.md", report)
        _validate_queue_consumer_ack_marker(package_dir, "business-queue-ack.md", report)
        if not _file_contains_any(package_dir, "business-queue-ack.md", ("queue_id", "message_id")):
            _add_check(report, "content:business-queue-ack.md:queue_id", "failed", "business-queue-ack.md 必须包含 queue_id 或 message_id")
        else:
            _validate_any_non_negative_marker(package_dir, "business-queue-ack.md", report, ("queue_id", "message_id"))
    if _status_of(checks.get("remote_kb")) == "pass":
        _validate_remote_kb_content(package_dir, evidence_files, report, acceptance_scope=acceptance_scope)


def _validate_claimed_pass_evidence_content(
    package_dir: Path,
    manifest: Dict[str, Any],
    evidence_files: Set[str],
    report: Dict[str, Any],
) -> None:
    checks = manifest.get("checks", {}) if isinstance(manifest.get("checks", {}), dict) else {}
    if not any(_status_of(checks.get(name)) == "pass" for name in EXTERNAL_CHECKS):
        return
    _validate_pass_evidence_content(
        package_dir,
        checks,
        evidence_files,
        report,
        acceptance_scope=str(manifest.get("acceptance_scope") or "").strip(),
    )


def _parseable_datetime(value: str) -> bool:
    text = (value or "").strip()
    if not text or _placeholder_value(text):
        return False
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _validate_smoke_report(package_dir: Path, file_name: str, report: Dict[str, Any], *, required_checks: Tuple[str, ...]) -> None:
    path = package_dir / file_name
    if not path.exists() or not path.is_file():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        _add_check(report, f"content:{file_name}", "failed", f"{file_name} 必须是可解析 JSON: {exc}")
        return
    if not isinstance(payload, dict):
        _add_check(report, f"content:{file_name}", "failed", f"{file_name} 顶层必须是对象")
        return
    if str(payload.get("status", "")).strip() != "ok" or int(payload.get("code", 0) or 0) != 200:
        _add_check(report, f"content:{file_name}:status", "failed", f"{file_name} 必须包含 code=200 且 status=ok")
    checks = payload.get("checks")
    if not isinstance(checks, list):
        _add_check(report, f"content:{file_name}:checks", "failed", f"{file_name} 必须包含 checks 数组")
        return
    statuses = {str(item.get("name", "")): str(item.get("status", "")) for item in checks if isinstance(item, dict)}
    for check_name in required_checks:
        if statuses.get(check_name) != "ok":
            _add_check(report, f"content:{file_name}:{check_name}", "failed", f"{file_name} 中 {check_name} 必须为 ok")


def _validate_text_markers(package_dir: Path, file_name: str, report: Dict[str, Any], markers: Tuple[str, ...]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    if _looks_placeholder(text):
        _add_check(report, f"content:{file_name}:placeholder", "failed", f"{file_name} 不能是空文件或占位文本")
        return
    for marker in markers:
        value = _field_value(text, marker)
        if value is None:
            _add_check(report, f"content:{file_name}:{marker}", "failed", f"{file_name} 必须包含可解析字段 {marker}")
        elif _placeholder_value(value) or _instructional_value(value):
            _add_check(report, f"content:{file_name}:{marker}:value", "failed", f"{file_name} 中 {marker} 不能是 TODO、pending、待补或占位值")


def _validate_positive_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        _add_check(report, f"content:{file_name}:{marker}:positive", "failed", f"{file_name} 中 {marker} 必须是可解析的肯定值")
        return
    if not _positive_value(value):
        _add_check(report, f"content:{file_name}:{marker}:positive", "failed", f"{file_name} 中 {marker} 必须是肯定值")


def _validate_non_empty_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None or _negative_value(value) or _placeholder_value(value):
        _add_check(report, f"content:{file_name}:{marker}:value", "failed", f"{file_name} 中 {marker} 不能是否定、空值或占位值")


def _validate_remote_kb_content(package_dir: Path, evidence_files: Set[str], report: Dict[str, Any], *, acceptance_scope: str = "") -> None:
    candidates = sorted(
        [file_name for file_name in evidence_files if _has_remote_kb_file({file_name}) and (package_dir / file_name).exists()],
        key=_remote_kb_candidate_sort_key,
    )
    if not candidates:
        return
    required = (
        "query",
        "mode",
        "query_params",
        "knowledge_source",
        "auth_scheme",
        "auth_header",
        "request_method",
        "request_path",
        "knowledge_request_method",
        "knowledge_request_path",
        "remote_response_code",
        "local_index_bypassed",
        "agent_endpoint",
        "rag_chain_status",
        "sources",
        "llm_answer",
        "no_fabrication_check",
        "smoke_status",
    )
    valid = False
    candidate_failures: List[Dict[str, Any]] = []
    for file_name in candidates:
        candidate_report: Dict[str, Any] = {"checks": []}
        _validate_text_markers(package_dir, file_name, candidate_report, required)
        _validate_marker_value_equals(package_dir, file_name, candidate_report, "knowledge_source", "remote")
        _validate_remote_kb_chain_matrix(package_dir, file_name, candidate_report, acceptance_scope=acceptance_scope)
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "mode")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "auth_scheme")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "auth_header")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "request_method")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "request_path")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "knowledge_request_method")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "knowledge_request_path")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "remote_response_code")
        _validate_success_code_marker(package_dir, file_name, candidate_report, "remote_response_code")
        _validate_positive_marker(package_dir, file_name, candidate_report, "local_index_bypassed")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "agent_endpoint")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "rag_chain_status")
        _validate_non_empty_marker(package_dir, file_name, candidate_report, "sources")
        _validate_non_negative_marker(package_dir, file_name, candidate_report, "llm_answer")
        _validate_positive_marker(package_dir, file_name, candidate_report, "no_fabrication_check")
        _validate_marker_value_equals(package_dir, file_name, candidate_report, "smoke_status", "ok")
        added = candidate_report["checks"]
        if not any(check.get("status") == "failed" for check in added):
            valid = True
            report["checks"].extend(added)
            break
        candidate_failures.extend(added)
    if not valid:
        report["checks"].extend(candidate_failures)
        _add_check(report, "content:remote_kb", "failed", "remote_kb=pass 时至少一个远程知识库证据文件必须包含完整字段")


def _remote_kb_candidate_sort_key(file_name: str) -> Tuple[int, str]:
    lowered = file_name.lower()
    if lowered == "remote-kb.md":
        return (0, lowered)
    if lowered.endswith(".md"):
        return (1, lowered)
    return (2, lowered)


def _validate_remote_kb_chain_matrix(package_dir: Path, file_name: str, report: Dict[str, Any], *, acceptance_scope: str = "") -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    mode = _normalized_field_value(_field_value(text, "mode") or "")
    rag_chain_status = _normalized_field_value(_field_value(text, "rag_chain_status") or "")
    agent_endpoint = _normalized_field_value(_field_value(text, "agent_endpoint") or "")
    allowed = {"remote_kb_only", "full_agent_rag", "agent_kb_without_llm", "agent_empty_context", "agent_trace_incomplete"}
    if rag_chain_status not in allowed:
        _add_check(
            report,
            f"content:{file_name}:rag_chain_status:allowed",
            "failed",
            f"{file_name} 中 rag_chain_status 必须是 {sorted(allowed)}",
        )
        return

    if rag_chain_status == "remote_kb_only":
        if mode != "remote_kb_only":
            _add_check(report, f"content:{file_name}:mode", "failed", "remote_kb_only 证据必须声明 mode=remote_kb_only")
        if agent_endpoint != "not_called":
            _add_check(report, f"content:{file_name}:agent_endpoint", "failed", "remote_kb_only 证据必须声明 agent_endpoint=not_called")
        _validate_text_markers(package_dir, file_name, report, ("llm_model",))
        _validate_marker_value_equals(package_dir, file_name, report, "llm_model", "not_called")
        if acceptance_scope == "first_phase":
            _add_check(
                report,
                f"content:{file_name}:rag_chain_status:first_phase",
                "failed",
                "first_phase result=pass 时远程知识库证据必须是 full_agent_rag，remote_kb_only 只能作为单项联调证据",
            )
        return

    if mode != "agent_rag":
        _add_check(report, f"content:{file_name}:mode", "failed", f"{rag_chain_status} 证据必须声明 mode=agent_rag")
    _validate_text_markers(
        package_dir,
        file_name,
        report,
        (
            "agent_request_method",
            "agent_request_path",
            "agent_http_status",
            "agent_response_code",
            "rag_context_chars",
            "require_llm_rag",
            "llm_model",
        ),
    )
    if agent_endpoint != "/knowledge/query":
        _add_check(report, f"content:{file_name}:agent_endpoint", "failed", "Agent RAG 证据必须声明 agent_endpoint=/knowledge/query")
    for marker in ("agent_request_method", "agent_request_path", "agent_http_status", "agent_response_code"):
        _validate_non_negative_marker(package_dir, file_name, report, marker)
    _validate_marker_value_equals(package_dir, file_name, report, "agent_request_method", "POST")
    _validate_marker_value_equals(package_dir, file_name, report, "agent_request_path", "/knowledge/query")
    _validate_success_code_marker(package_dir, file_name, report, "agent_http_status")
    _validate_success_code_marker(package_dir, file_name, report, "agent_response_code")

    if rag_chain_status == "full_agent_rag":
        _validate_positive_marker(package_dir, file_name, report, "local_index_bypassed")
        _validate_numeric_marker(package_dir, file_name, report, "rag_context_chars", positive=True)
        _validate_positive_marker(package_dir, file_name, report, "require_llm_rag")
        _validate_actual_llm_model_marker(package_dir, file_name, report, "llm_model")
    else:
        _add_check(
            report,
            f"content:{file_name}:rag_chain_status:not_full",
            "failed",
            f"{rag_chain_status} 不能作为完整 Agent RAG pass 证据",
        )


def _read_text_for_validation(package_dir: Path, file_name: str, report: Dict[str, Any]) -> Optional[str]:
    path = package_dir / file_name
    if not path.exists() or not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        _add_check(report, f"content:{file_name}", "failed", f"{file_name} 读取失败: {exc}")
        return None
    return text


def _looks_placeholder(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 40:
        return True
    lowered = stripped.lower()
    placeholder_markers = ("todo", "tbd", "pending", "待补", "占位", "脱敏证据", "补充", "暂无")
    return any(marker in lowered for marker in placeholder_markers) and len(stripped) < 120


def _field_value(text: str, marker: str) -> Optional[str]:
    key_pattern = re.compile(rf"(?im)^\s*(?:[-*]\s*)?`?{re.escape(marker)}`?\s*[:：=]\s*(.+?)\s*$")
    match = key_pattern.search(text)
    if match:
        return match.group(1).strip()

    marker_norm = _normalized_marker_name(marker)
    for line in text.splitlines():
        cells = _markdown_table_cells(line)
        if not cells:
            continue
        if _normalized_marker_name(cells[0]) != marker_norm:
            continue
        if len(cells) != 2:
            return None
        value = cells[1].strip()
        if _instructional_table_value(value):
            return None
        return value
    return None


def _markdown_table_cells(line: str) -> List[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or "|" not in stripped[1:]:
        return []
    cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    if len(cells) < 2:
        return []
    if all(re.fullmatch(r":?-{2,}:?", cell.replace(" ", "")) for cell in cells):
        return []
    return cells


def _normalized_marker_name(value: str) -> str:
    return re.sub(r"\s+", "_", value.strip().strip("`").lower())


def _normalized_field_value(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _negative_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    if not lowered:
        return True
    if _placeholder_value(lowered):
        return True
    exact_negative = {
        "none",
        "no",
        "not",
        "false",
        "failed",
        "failure",
        "n/a",
        "na",
        "null",
        "-",
        "0",
        "[]",
        "{}",
        '""',
        "''",
        "empty",
        "not_checked",
        "not_checked_by_this_script",
        "not_provided",
        "not_confirmed",
        "not_applicable",
        "否",
        "无",
        "暂无",
        "未",
        "空",
        "失败",
        "不通过",
    }
    if lowered in exact_negative:
        return True
    if lowered.startswith("not ") or lowered.startswith("no "):
        return True
    negative_tokens = (
        "not heard",
        "not delivered",
        "not found",
        "not available",
        "not checked",
        "not provided",
        "not confirmed",
        "not applicable",
        "no receipt",
        "no evidence",
        "none",
        "failed",
        "failure",
        "missing",
        "未听到",
        "没有听到",
        "未送达",
        "未回执",
        "无回执",
        "无证据",
        "没有证据",
        "未确认",
        "未通过",
    )
    return any(token in lowered for token in negative_tokens)


def _placeholder_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    if not lowered:
        return True
    exact_placeholders = {
        "todo",
        "tbd",
        "pending",
        "placeholder",
        "fill",
        "fill-after-build",
        "fill-controlled-url",
        "fill-host-only-no-token",
        "fill-masked-device-id",
        "fill-masked-task-id",
        "待补",
        "待填写",
        "未填写",
        "占位",
        "补充",
        "暂无",
    }
    if lowered in exact_placeholders:
        return True
    placeholder_tokens = (
        "todo",
        "tbd",
        "pending",
        "placeholder",
        "fill-",
        "fill ",
        "replace this template",
        "待补",
        "待填写",
        "未填写",
        "占位",
        "补充",
    )
    return any(token in lowered for token in placeholder_tokens)


def _instructional_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    exact = {
        "required",
        "optional",
        "pass required",
        "required for pass",
        "必填",
        "可选",
        "是/否",
        "pass 必填",
        "状态回读必填",
        "异常联调必填",
        "日志联调必填",
        "启用队列时必填",
        "失败场景必填",
        "幂等联调必填",
    }
    if lowered in exact:
        return True
    tokens = ("必填", "字段说明", "required for")
    return any(token in lowered for token in tokens)


def _instructional_table_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    if lowered in {"是", "否", "yes", "no"}:
        return True
    return _instructional_value(value)


def _positive_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    if _negative_value(lowered):
        return False
    exact_positive = {"true", "yes", "pass", "ok", "confirmed", "heard", "delivered", "ack", "acked", "是", "通过", "确认"}
    if lowered in exact_positive:
        return True
    positive_tokens = ("confirmed", "delivered", "heard", "receipt", "ack", "已听到", "确认听到", "人工听到", "已送达", "已回执", "已确认", "通过")
    return any(token in lowered for token in positive_tokens)


def _validate_non_negative_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        return
    if _negative_value(value):
        _add_check(report, f"content:{file_name}:{marker}:value", "failed", f"{file_name} 中 {marker} 不能是否定、空值或占位值")


def _validate_any_non_negative_marker(package_dir: Path, file_name: str, report: Dict[str, Any], markers: Tuple[str, ...]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    values = [_field_value(text, marker) for marker in markers]
    if not any(value and not _negative_value(value) for value in values):
        _add_check(report, f"content:{file_name}:{'/'.join(markers)}:value", "failed", f"{file_name} 中 {markers} 至少一个必须是有效值")


def _validate_playback_receipt_marker(package_dir: Path, file_name: str, report: Dict[str, Any]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, "playback_receipt")
    if value is None:
        return
    lowered = _normalized_field_value(value)
    if _negative_value(value):
        _add_check(
            report,
            f"content:{file_name}:playback_receipt:value",
            "failed",
            f"{file_name} 中 playback_receipt 必须是自动回执引用，或明确人工听到/现场验收的临时证据说明",
        )
        return
    manual_markers = ("manual", "human", "heard", "人工", "现场", "听到")
    receipt_markers = ("receipt", "playback", "回执", "播放", "验收")
    if not any(marker in lowered for marker in manual_markers + receipt_markers):
        _add_check(
            report,
            f"content:{file_name}:playback_receipt:value",
            "failed",
            f"{file_name} 中 playback_receipt 必须是自动回执引用，或明确人工听到/现场验收的临时证据说明",
        )


def _validate_device_ready_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        return
    lowered = _normalized_field_value(value)
    if _negative_value(value):
        _add_check(report, f"content:{file_name}:{marker}:ready", "failed", f"{file_name} 中 {marker} 必须表明设备在线且 TTS 可用")
        return
    code_match = re.search(r"\b(?:code|status|http_status)\s*=\s*([0-9]{1,3})\b", lowered)
    if code_match and not _success_code_value(code_match.group(1)):
        _add_check(report, f"content:{file_name}:{marker}:ready", "failed", f"{file_name} 中 {marker} 必须包含成功状态码")
        return
    false_patterns = (
        r"\bonline\s*=\s*(false|0|no|否)\b",
        r"\btts_ready\s*=\s*(false|0|no|否)\b",
        r"\btts\s*=\s*(false|0|no|否)\b",
        r"\boffline\b",
        r"\bnot[_ ]ready\b",
        "离线",
        "tts 未就绪",
        "未就绪",
    )
    if any(re.search(pattern, lowered) if pattern.startswith("\\") else pattern in lowered for pattern in false_patterns):
        _add_check(report, f"content:{file_name}:{marker}:ready", "failed", f"{file_name} 中 {marker} 必须表明设备在线且 TTS 可用")
        return
    online_ready = bool(re.search(r"\bonline\s*=\s*(true|1|yes)\b", lowered)) or "online true" in lowered or "在线" in lowered
    tts_ready = bool(re.search(r"\btts[_ ]?ready\s*=\s*(true|1|yes)\b", lowered)) or "tts ready" in lowered or "tts可用" in lowered or "tts 可用" in lowered
    if not (online_ready and tts_ready):
        _add_check(report, f"content:{file_name}:{marker}:ready", "failed", f"{file_name} 中 {marker} 必须表明设备在线且 TTS 可用")


def _validate_receipt_payload_marker(package_dir: Path, file_name: str, report: Dict[str, Any]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, "receipt_payload")
    if value is None:
        return
    if _negative_value(value):
        _add_check(report, f"content:{file_name}:receipt_payload:value", "failed", f"{file_name} 中 receipt_payload 不能是否定、空值或占位值")
        return
    code_match = re.search(r"\b(?:code|status|http_status)\s*=\s*([0-9]{1,3})\b", _normalized_field_value(value))
    if code_match and not _success_code_value(code_match.group(1)):
        _add_check(report, f"content:{file_name}:receipt_payload:success", "failed", f"{file_name} 中 receipt_payload 必须包含成功回执状态")
        return
    if code_match:
        return
    if not _positive_value(value):
        _add_check(report, f"content:{file_name}:receipt_payload:success", "failed", f"{file_name} 中 receipt_payload 必须包含成功回执状态")


def _validate_queue_agent_publish_marker(package_dir: Path, file_name: str, report: Dict[str, Any]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, "agent_publish_result")
    if value is None:
        return
    lowered = _normalized_field_value(value)
    if _negative_value(value):
        _add_check(report, f"content:{file_name}:agent_publish_result:success", "failed", f"{file_name} 中 agent_publish_result 必须是 Agent 队列提交成功结果")
        return
    success_markers = ("published", "accepted", "success", "ok", "pass", "submitted", "queued", "发布成功", "提交成功", "已提交")
    if not (_success_code_value(value) or any(marker in lowered for marker in success_markers)):
        _add_check(report, f"content:{file_name}:agent_publish_result:success", "failed", f"{file_name} 中 agent_publish_result 必须包含成功码或明确发布成功结果")


def _validate_queue_business_record_marker(package_dir: Path, file_name: str, report: Dict[str, Any]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, "business_queue_record")
    if value is None:
        return
    if not _business_queue_record_value(value):
        _add_check(
            report,
            f"content:{file_name}:business_queue_record:business_record",
            "failed",
            f"{file_name} 中 business_queue_record 必须是业务方队列表/业务库可查记录，不能用 Agent 发布、Redis ACK、Webhook 200、outbox/TTS 入队替代",
        )


def _validate_queue_consumer_ack_marker(package_dir: Path, file_name: str, report: Dict[str, Any]) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, "consumer_ack")
    if value is None:
        return
    if not _business_queue_consumer_ack_value(value):
        _add_check(
            report,
            f"content:{file_name}:consumer_ack:consumer_ack",
            "failed",
            f"{file_name} 中 consumer_ack 必须是业务消费者 ACK、失败补偿或人工处理编号，不能用 Redis ACK、Webhook 200、Agent 发布或本地回执替代",
        )


def _business_queue_record_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    if _negative_value(value) or _queue_ack_proxy_value(lowered):
        return False
    markers = (
        "business",
        "queue table",
        "queue record",
        "table",
        "record",
        "row",
        "database",
        "db",
        "ledger",
        "reviewed",
        "业务",
        "队列表",
        "队列记录",
        "业务库",
        "落库",
        "可查",
        "记录",
    )
    return any(marker in lowered for marker in markers)


def _business_queue_consumer_ack_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    if _negative_value(value) or _queue_ack_proxy_value(lowered):
        return False
    markers = (
        "consumer",
        "ack",
        "compensation",
        "compensated",
        "manual",
        "operator",
        "handled",
        "processed",
        "worker",
        "消费",
        "消费者",
        "已消费",
        "消费成功",
        "回执",
        "补偿",
        "人工",
        "处理",
    )
    return any(marker in lowered for marker in markers)


def _queue_ack_proxy_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    proxy_tokens = (
        "redis",
        "xack",
        "xreadgroup",
        "stream ack",
        "stream message",
        "escort.events",
        "escort.broadcast",
        "escort.logs",
        "agent publish",
        "agent_publish",
        "business_queue_result",
        "webhook",
        "http_status=200",
        "http status 200",
        "outbox",
        "tts",
        "xiaozhi",
        "device status",
        "local receipt",
        "alert receipt",
        "本地回执",
        "入队",
        "播报",
    )
    return any(token in lowered for token in proxy_tokens)


def _validate_numeric_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str, *, positive: bool = False) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        _add_check(report, f"content:{file_name}:{marker}:numeric", "failed", f"{file_name} 中 {marker} 必须是数字")
        return
    try:
        number = float(value)
    except ValueError:
        _add_check(report, f"content:{file_name}:{marker}:numeric", "failed", f"{file_name} 中 {marker} 必须是数字")
        return
    if number < 0 or (positive and number <= 0):
        requirement = "正数" if positive else "非负数"
        _add_check(report, f"content:{file_name}:{marker}:numeric", "failed", f"{file_name} 中 {marker} 必须是{requirement}")


def _validate_success_code_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        return
    if not _success_code_value(value):
        _add_check(report, f"content:{file_name}:{marker}:success", "failed", f"{file_name} 中 {marker} 必须是成功码")


def _validate_actual_llm_model_marker(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        return
    if not _actual_llm_model_value(value):
        _add_check(report, f"content:{file_name}:{marker}:actual_model", "failed", f"{file_name} 中 {marker} 必须是真实模型名，不能是 not_called/unknown/空值")


def _success_code_value(value: str) -> bool:
    if _negative_value(value):
        return False
    code_matches = re.findall(r"\b(?:code|status|http_status|response_code)\s*=\s*([0-9]{1,3})\b", _normalized_field_value(value))
    if code_matches:
        return all(int(code) == 0 or 200 <= int(code) < 300 for code in code_matches)
    try:
        code = int(value.strip())
    except ValueError:
        return _normalized_field_value(value) in {"ok", "pass", "success"}
    return code == 0 or 200 <= code < 300


def _actual_llm_model_value(value: str) -> bool:
    lowered = _normalized_field_value(value)
    return lowered not in {"", "not_called", "unknown", "none", "null", "n/a", "na", "-", "empty"} and not _placeholder_value(lowered)


def _validate_equal_markers(package_dir: Path, file_name: str, report: Dict[str, Any], left: str, right: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    left_value = _field_value(text, left)
    right_value = _field_value(text, right)
    if not left_value or not right_value:
        return
    if _negative_value(left_value) or _normalized_field_value(left_value) != _normalized_field_value(right_value):
        _add_check(report, f"content:{file_name}:{left}", "failed", f"{file_name} 中 {left} 必须等于 {right}")


def _validate_marker_value_equals(package_dir: Path, file_name: str, report: Dict[str, Any], marker: str, expected: str) -> None:
    text = _read_text_for_validation(package_dir, file_name, report)
    if text is None:
        return
    value = _field_value(text, marker)
    if value is None:
        return
    if _normalized_field_value(value) != expected.lower() or _negative_value(value):
        _add_check(report, f"content:{file_name}:{marker}", "failed", f"{file_name} 中 {marker} 必须等于 {expected}")


def _file_contains_any(package_dir: Path, file_name: str, markers: Tuple[str, ...]) -> bool:
    path = package_dir / file_name
    if not path.exists() or not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="ignore").lower()
    return any(marker.lower() in text for marker in markers)


def _scan_sensitive_content(package_dir: Path, evidence_files: Iterable[str], report: Dict[str, Any]) -> None:
    scan_paths = _collect_scan_paths(package_dir, evidence_files)
    for path in scan_paths:
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                message = f"{path.relative_to(package_dir)} 超过扫描大小上限，无法完成敏感信息扫描"
                if report.get("manifest_result") == "pass":
                    _add_check(report, f"sensitive_scan:{path.name}:too_large", "failed", message)
                else:
                    report["warnings"].append(message)
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            _add_check(report, f"sensitive_scan:{path.name}", "failed", f"读取失败: {exc}")
            continue
        rel = str(path.relative_to(package_dir))
        for label, pattern in SENSITIVE_PATTERNS:
            match = pattern.search(text)
            if match:
                report["sensitive_findings"].append(
                    {
                        "file": rel,
                        "type": label,
                        "sample": _mask_sample(match.group(0)),
                    }
                )


def _collect_scan_paths(package_dir: Path, evidence_files: Iterable[str]) -> Set[Path]:
    paths: Set[Path] = set()
    manifest = package_dir / "manifest.json"
    if manifest.exists():
        paths.add(manifest)
    for file_name in set(evidence_files) | set(ALWAYS_REQUIRED_FILES):
        resolved, reason = _resolve_inside_package(package_dir, file_name)
        if not reason and resolved and resolved.exists() and resolved.is_file():
            paths.add(resolved)
    for path in package_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
            paths.add(path)
    return paths


def _resolve_inside_package(package_dir: Path, file_name: str) -> Tuple[Optional[Path], str]:
    candidate = Path(file_name)
    if candidate.is_absolute():
        return None, "证据文件路径不能是绝对路径"
    resolved = (package_dir / candidate).resolve()
    try:
        resolved.relative_to(package_dir.resolve())
    except ValueError:
        return None, "证据文件路径不能逃逸证据包目录"
    return resolved, ""


def _status_of(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("status", "")).strip()
    return ""


def _reason_of(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("reason", "")).strip()
    return ""


def _has_remote_kb_file(evidence_files: Set[str]) -> bool:
    lowered = {file_name.lower() for file_name in evidence_files}
    return any(any(hint in file_name for hint in REMOTE_KB_FILE_HINTS) for file_name in lowered)


def _queue_disabled_reason(reason: str) -> bool:
    lowered = reason.lower()
    return bool(
        re.search(
            r'"?\b(?:escort_)?(?:business_)?queue_enabled\b"?\s*[:=]\s*"?(?:false|0|no|off|disabled|not_enabled)\b',
            lowered,
        )
    )


def _add_missing(report: Dict[str, Any], file_name: str, reason: str) -> None:
    report["missing_files"].append({"file": file_name, "reason": reason})
    _add_check(report, f"file:{file_name}", "failed", reason)


def _add_check(report: Dict[str, Any], name: str, status: str, message: str) -> None:
    report["checks"].append({"name": name, "status": status, "message": message})


def _mask_sample(sample: str) -> str:
    sample = sample.strip()
    if len(sample) <= 8:
        return "***"
    return f"{sample[:4]}***{sample[-4:]}"


def _finalize(report: Dict[str, Any]) -> Dict[str, Any]:
    has_failed_check = any(check.get("status") == "failed" for check in report["checks"])
    if report["sensitive_findings"]:
        _add_check(report, "sensitive_scan", "failed", "证据包包含敏感明文，必须脱敏后重跑")
        has_failed_check = True

    manifest_result = str(report.get("manifest_result") or "").strip()
    if has_failed_check or manifest_result == "failed":
        report["status"] = "failed"
        report["code"] = 400
    elif manifest_result == "pass":
        report["status"] = "pass"
        report["code"] = 200
    else:
        report["status"] = "partial"
        report["code"] = 200
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Escort Agent external acceptance evidence package.")
    parser.add_argument("package_dir", help="Path to reports/acceptance/<evidence-dir>")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON report")
    args = parser.parse_args(argv)

    report = verify_evidence_package(Path(args.package_dir))
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None, sort_keys=args.pretty))
    return 0 if report["status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
