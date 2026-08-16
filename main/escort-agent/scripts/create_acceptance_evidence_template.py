#!/usr/bin/env python3
import argparse
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set


ACCEPTANCE_SCOPES = {"first_phase", "single_integration"}
EVIDENCE_TYPES = ("business", "device", "alert", "queue", "remote_kb")
CHINA_TZ = timezone(timedelta(hours=8))


def create_evidence_template(
    output_root: Path,
    *,
    environment: str,
    biz_serial_no: str,
    acceptance_scope: str = "first_phase",
    config_profile: str = "staging",
    operator: str = "developer-agent",
    witness: str = "review-agent",
    include_types: Optional[Iterable[str]] = None,
    queue_disabled_reason: str = "business_queue_enabled=false",
    directory_name: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    output_root = Path(output_root)
    if acceptance_scope not in ACCEPTANCE_SCOPES:
        raise ValueError(f"acceptance_scope must be one of {sorted(ACCEPTANCE_SCOPES)}")
    include_set = _normalize_include_types(acceptance_scope, include_types)
    if acceptance_scope == "single_integration" and not include_set:
        raise ValueError("single_integration requires at least one --include-* flag")
    if not biz_serial_no:
        raise ValueError("biz_serial_no is required")

    created_at = datetime.now(CHINA_TZ)
    safe_env = _safe_slug(environment or "env")
    safe_serial = _safe_slug(biz_serial_no)
    dir_name = directory_name or f"{created_at:%Y%m%d-%H%M}-{safe_env}-{safe_serial}"
    dir_name = _safe_slug(dir_name)
    package_dir = output_root / dir_name
    if package_dir.exists() and not force:
        raise FileExistsError(f"evidence package already exists: {package_dir}")
    package_dir.mkdir(parents=True, exist_ok=True)

    evidence_files = _evidence_files(include_set)
    for file_name in evidence_files:
        _write_text(package_dir / file_name, _template_for(file_name, biz_serial_no, queue_disabled_reason), force=force)

    manifest = _manifest(
        acceptance_scope=acceptance_scope,
        environment=environment,
        config_profile=config_profile,
        operator=operator,
        witness=witness,
        biz_serial_no=biz_serial_no,
        evidence_files=evidence_files,
        include_types=include_set,
        queue_disabled_reason=queue_disabled_reason,
        created_at=created_at,
    )
    _write_json(package_dir / "manifest.json", manifest, force=force)

    return {
        "code": 200,
        "status": "created",
        "package_dir": str(package_dir),
        "manifest": "manifest.json",
        "evidence_files": evidence_files,
        "next_commands": [
            f".venv/bin/python scripts/verify_acceptance_evidence.py {package_dir} --pretty",
        ],
        "warning": "Template files are placeholders. Do not mark result=pass until real external evidence is filled and verified.",
    }


def _normalize_include_types(acceptance_scope: str, include_types: Optional[Iterable[str]]) -> Set[str]:
    include_set = {item for item in (include_types or []) if item}
    unknown = include_set - set(EVIDENCE_TYPES)
    if unknown:
        raise ValueError(f"unknown evidence types: {sorted(unknown)}")
    if acceptance_scope == "first_phase" and not include_set:
        return {"business", "device", "alert", "remote_kb"}
    return include_set


def _evidence_files(include_types: Set[str]) -> List[str]:
    files = ["security-scan.md"]
    if "business" in include_types:
        files.extend(["business-api-smoke-readonly.json", "business-api-smoke-mutating.json", "business-readback.md"])
    if "device" in include_types:
        files.append("xiaozhi-device-e2e.md")
    if "alert" in include_types:
        files.append("alert-webhook-receipt.md")
    if "queue" in include_types:
        files.append("business-queue-ack.md")
    if "remote_kb" in include_types:
        files.append("remote-kb.md")
    return files


def _manifest(
    *,
    acceptance_scope: str,
    environment: str,
    config_profile: str,
    operator: str,
    witness: str,
    biz_serial_no: str,
    evidence_files: List[str],
    include_types: Set[str],
    queue_disabled_reason: str,
    created_at: datetime,
) -> Dict[str, Any]:
    checks = {
        "business_readback": _check_status("pending", "待补车辆业务系统回读证据") if "business" in include_types else _check_status("not_applicable", "本证据包不覆盖车辆业务联调"),
        "device_e2e": _check_status("pending", "待补真实 xiaozhi 设备播放证据") if "device" in include_types else _check_status("not_applicable", "本证据包不覆盖设备联调"),
        "alert_receipt": _check_status("pending", "待补外部告警送达和人工响应证据") if "alert" in include_types else _check_status("not_applicable", "本证据包不覆盖告警联调"),
        "queue_ack": _check_status("pending", "待补业务队列 ACK 证据") if "queue" in include_types else _check_status("not_applicable", queue_disabled_reason),
        "remote_kb": _check_status("pending", "待补远程知识库来源和 no-fabrication 证据") if "remote_kb" in include_types else _check_status("not_applicable", "本证据包不覆盖远程知识库联调"),
    }
    return {
        "evidence_id": f"acceptance-{created_at:%Y%m%d-%H%M}",
        "evidence_version": "1.0",
        "acceptance_scope": acceptance_scope,
        "environment": environment,
        "config_profile": config_profile,
        "git_commit": "fill-after-build",
        "build_id": "fill-after-build",
        "started_at": created_at.isoformat(),
        "finished_at": "",
        "operator": operator,
        "witness": witness,
        "agent_base_url": "fill-controlled-url",
        "xiaozhi_base_url": "fill-controlled-url",
        "business_base_url_host": "fill-host-only-no-token",
        "device_id_masked": "fill-masked-device-id",
        "task_id_masked": "fill-masked-task-id",
        "event_id": "",
        "biz_serial_no": biz_serial_no,
        "commands": [],
        "evidence_files": evidence_files,
        "security_scan_result": {"status": "pending", "reason": "待运行本地测试、禁止项扫描和证据包脱敏检查"},
        "checks": checks,
        "signoff": {
            "dev_result": {"status": "pending", "signed_by_role": "developer-agent", "signed_at": "", "reason": ""},
            "review_result": {"status": "pending", "signed_by_role": "review-agent", "signed_at": "", "reason": ""},
            "supervisor_result": {"status": "pending", "signed_by_role": "supervisor-agent", "signed_at": "", "reason": ""},
        },
        "result": "pending",
        "open_risks": ["真实外部证据待补，模板不得作为 pass 证据"],
    }


def _check_status(status: str, reason: str) -> Dict[str, str]:
    return {"status": status, "reason": reason}


def _template_for(file_name: str, biz_serial_no: str, queue_disabled_reason: str) -> str:
    templates = {
        "security-scan.md": f"""# Security Scan

biz_serial_no: {biz_serial_no}
escort_agent_tests: TODO command, total, OK/failed
xiaozhi_tests: TODO command, total, OK/failed
compileall: TODO command and result
forbidden_scan: TODO command and result
docs_fence_check: TODO command and result
evidence_package_verify: TODO command and result

Do not paste tokens, JWT, phone numbers, ID cards, precise coordinates, photos, full plates, route or track details.
""",
        "business-readback.md": f"""# Business Readback

biz_serial_no: {biz_serial_no}
initial_status: TODO
target_status: TODO
readback_status: TODO
work_order_id: TODO or not_applicable with controlled reason
log_id: TODO or not_applicable with controlled reason
queue_id/message_id: TODO or not_applicable with controlled reason
business_owner_confirmation: TODO controlled confirmation reference
evidence_refs: TODO controlled screenshot/query refs without sensitive raw content
""",
        "xiaozhi-device-e2e.md": f"""# xiaozhi Device E2E

device_id_masked: TODO
biz_serial_no: {biz_serial_no}
agent_response_code: TODO
device_status_before: TODO
outbox_record_id: TODO
xiaozhi_speak_result: TODO
heard_on_device: TODO true/confirmed only after real playback
playback_receipt: TODO or explicitly state manual-heard-only limitation
retry_evidence: TODO or not_applicable
""",
        "alert-webhook-receipt.md": f"""# Alert Webhook Receipt

dead_letter_stream: TODO
dead_letter_message_id: TODO
alert_id: TODO
alert_webhook_result: TODO
external_delivery_ref: TODO controlled external platform ref
receipt_payload: TODO sanitized summary
human_response: TODO controlled human response ref
dead_letter_decision: TODO approve/reject/not_applicable
replay_or_ack_result: TODO
""",
        "business-queue-ack.md": f"""# Business Queue ACK

queue: TODO events/broadcast/logs
event_type: TODO
biz_serial_no: {biz_serial_no}
agent_publish_result: TODO
queue_id: TODO
message_id: TODO
business_queue_record: TODO controlled record ref
consumer_ack: TODO ACK/ref, compensation ref, or manual handling ref
idempotency_result: TODO
queue_disabled_reason: {queue_disabled_reason}
""",
        "remote-kb.md": f"""# Remote Knowledge Base Evidence

query: TODO sanitized driver question
mode: TODO remote_kb_only or agent_rag
query_params: TODO un_number/cas_number/event_type/query_type
knowledge_source: remote
auth_scheme: TODO bearer/raw/custom
auth_header: TODO Authorization/token/X-Token, header name only
request_method: TODO GET/POST
request_path: TODO knowledge path
knowledge_request_method: TODO GET/POST
knowledge_request_path: TODO remote KB path
agent_request_method: TODO POST or blank when mode=remote_kb_only
agent_request_path: TODO /knowledge/query or blank when mode=remote_kb_only
remote_response_code: TODO HTTP/business code
agent_response_code: TODO Agent response code when mode=agent_rag
agent_http_status: TODO Agent HTTP status when mode=agent_rag
local_index_bypassed: TODO true/false
agent_endpoint: TODO not_called or /knowledge/query
rag_chain_status: TODO remote_kb_only/full_agent_rag/agent_kb_without_llm/agent_empty_context/agent_trace_incomplete
rag_context_chars: TODO non-negative integer, positive for full_agent_rag
require_llm_rag: TODO true/false
llm_model: TODO not_called for remote_kb_only; actual model name for full_agent_rag
sources: TODO knowledge source ids/card refs
llm_answer: TODO final 2-4 sentence voice answer based only on KB
fallback_used: TODO true/false and reason
no_fabrication_check: TODO pass/true after review
smoke_status: TODO ok
""",
        "business-api-smoke-readonly.json": json.dumps(
            {
                "code": 0,
                "status": "pending",
                "mode": "read_only",
                "biz_serial_no": biz_serial_no,
                "checks": [{"name": "current_task", "status": "pending"}],
                "warnings": ["Replace this template with sanitized output from scripts/business_api_smoke.py"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        "business-api-smoke-mutating.json": json.dumps(
            {
                "code": 0,
                "status": "pending",
                "mode": "mutating",
                "biz_serial_no": biz_serial_no,
                "checks": [
                    {"name": "status_update", "status": "pending"},
                    {"name": "exception_create", "status": "pending"},
                    {"name": "log_write", "status": "pending"},
                ],
                "warnings": ["Run only in staging or explicitly approved test environment."],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    }
    return templates[file_name]


def _safe_slug(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip())
    safe = safe.strip(".-")
    return safe[:96] or "evidence"


def _write_text(path: Path, text: str, *, force: bool) -> None:
    if path.exists() and not force:
        raise FileExistsError(f"file already exists: {path}")
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, payload: Dict[str, Any], *, force: bool) -> None:
    _write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n", force=force)


def _include_types_from_args(args: argparse.Namespace) -> Set[str]:
    include_types: Set[str] = set()
    if args.include_business:
        include_types.add("business")
    if args.include_device:
        include_types.add("device")
    if args.include_alert:
        include_types.add("alert")
    if args.include_queue:
        include_types.add("queue")
    if args.include_remote_kb:
        include_types.add("remote_kb")
    return include_types


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Create a placeholder Escort Agent external acceptance evidence package.")
    parser.add_argument("--output-root", default="reports/acceptance", help="Directory that will contain evidence package directories")
    parser.add_argument("--env", default="staging", help="Environment label used in manifest and package directory")
    parser.add_argument("--biz-serial-no", required=True, help="Business serial number for the evidence package")
    parser.add_argument("--scope", choices=sorted(ACCEPTANCE_SCOPES), default="first_phase", help="Acceptance scope")
    parser.add_argument("--config-profile", default="staging", help="Config profile label")
    parser.add_argument("--operator", default="developer-agent", help="Operator role/name for manifest")
    parser.add_argument("--witness", default="review-agent", help="Witness role/name for manifest")
    parser.add_argument("--directory-name", default="", help="Optional explicit package directory name")
    parser.add_argument(
        "--queue-disabled-reason",
        default="business_queue_enabled=false",
        help="Explicit config evidence when queue evidence is not included, for example business_queue_enabled=false",
    )
    parser.add_argument("--include-business", action="store_true", help="Include vehicle business evidence files")
    parser.add_argument("--include-device", action="store_true", help="Include xiaozhi device evidence file")
    parser.add_argument("--include-alert", action="store_true", help="Include alert receipt evidence file")
    parser.add_argument("--include-queue", action="store_true", help="Include business queue ACK evidence file")
    parser.add_argument("--include-remote-kb", action="store_true", help="Include remote knowledge base evidence file")
    parser.add_argument("--force", action="store_true", help="Overwrite files in an existing package directory")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON result")
    args = parser.parse_args(argv)

    try:
        result = create_evidence_template(
            Path(args.output_root),
            environment=args.env,
            biz_serial_no=args.biz_serial_no,
            acceptance_scope=args.scope,
            config_profile=args.config_profile,
            operator=args.operator,
            witness=args.witness,
            include_types=_include_types_from_args(args),
            queue_disabled_reason=args.queue_disabled_reason,
            directory_name=args.directory_name,
            force=args.force,
        )
    except Exception as exc:
        result = {"code": 400, "status": "failed", "msg": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0 if result.get("code") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
