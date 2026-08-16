#!/usr/bin/env python3
import argparse
import asyncio
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urljoin

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from escort_agent.data_safety import sanitize_for_trace
from escort_agent.http_client import api_ok
from escort_agent.knowledge import DEFAULT_PATHS, KnowledgeService
from escort_agent.settings import Settings


REMOTE_KB_RESPONSE_SENSITIVE_KEYS = (
    "token",
    "authorization",
    "personcode",
    "person_code",
    "phone",
    "identity",
    "driver",
    "plate",
    "vehicle_no",
    "latitude",
    "longitude",
    "location",
)


async def run_remote_kb_smoke(
    settings: Settings,
    *,
    query: str,
    event_type: str = "",
    cargo_type: str = "",
    un_number: str = "",
    cas_number: str = "",
    vehicle_id: str = "",
    task_id: str = "",
    location: str = "",
) -> Dict[str, Any]:
    auth_scheme = (settings.knowledge_auth_scheme or "bearer").strip().lower()
    safe_auth_scheme = auth_scheme if auth_scheme in {"bearer", "raw"} else "custom"
    auth_header = (settings.knowledge_auth_header or "Authorization").strip()
    safe_auth_header = auth_header if auth_header.lower() in {"authorization", "token", "x-token", "x-api-token", "api-token"} else "custom"
    report: Dict[str, Any] = {
        "code": 200,
        "status": "ok",
        "mode": "remote_kb_only",
        "knowledge_base_url_configured": bool(settings.knowledge_base_url),
        "query": query,
        "query_params": {},
        "knowledge_source": "remote",
        "auth_scheme": safe_auth_scheme,
        "auth_header": safe_auth_header,
        "request_method": "",
        "request_path": "",
        "knowledge_request_method": "",
        "knowledge_request_path": "",
        "agent_request_method": "",
        "agent_request_path": "",
        "remote_response_code": "",
        "local_index_bypassed": False,
        "agent_endpoint": "not_called",
        "rag_chain_status": "remote_kb_only",
        "rag_context_chars": 0,
        "require_llm_rag": False,
        "llm_model": "not_called",
        "sources": [],
        "llm_answer": "",
        "fallback_used": "none",
        "no_fabrication_check": "failed",
        "no_fabrication_reason": "",
        "response_summary": {},
        "checks": [],
        "warnings": [
            "Remote KB smoke proves only this controlled query reached the configured knowledge endpoint. It does not prove first-phase acceptance by itself.",
            "Do not mark manifest remote_kb/result/signoff as pass until review and supervisor signoff are recorded.",
        ],
    }
    if not settings.knowledge_base_url:
        _append_check(report, "knowledge_base_url", "failed", {"msg": "ESCORT_KB_BASE_URL is required"})
        return _finalize(report)
    if not query:
        _append_check(report, "query", "failed", {"msg": "--query is required"})
        return _finalize(report)

    extraction_service = KnowledgeService(settings)
    payload = {
        "query": query,
        "event_type": event_type,
        "cargo_type": cargo_type,
        "un_number": un_number,
        "cas_number": cas_number,
        "vehicle_id": vehicle_id,
        "task_id": task_id,
        "location": location,
    }
    query_params = extraction_service.extract_query_params(payload)
    report["query_params"] = _compact_dict(query_params)
    _append_check(report, "query_params", "ok", {"query_params": report["query_params"]})
    report.update(_remote_request_evidence(settings, query_params))

    remote_settings = replace(settings, knowledge_local_index_path=str(ROOT / ".remote-kb-smoke-disable-local-index.json"))
    remote_service = KnowledgeService(remote_settings)
    raw = await remote_service.query(query_params)
    response_ok = api_ok(raw)
    rag_context = remote_service.to_rag_context(raw, query_params.get("normalized_query") or query, query_params.get("event_type") or event_type)
    voice_answer = remote_service.to_voice_answer(raw, query_params.get("normalized_query") or query, query_params.get("event_type") or event_type)
    sources = _collect_sources(raw)
    report["sources"] = sources
    report["llm_answer"] = voice_answer
    report["fallback_used"] = "knowledge_voice_answer_without_llm"
    report["remote_response_code"] = raw.get("code", "") if isinstance(raw, dict) else ""
    report["local_index_bypassed"] = True
    report["rag_context_chars"] = len(rag_context or "")
    report["response_summary"] = _response_summary(raw, rag_context)

    if not response_ok:
        _append_check(report, "remote_query", "failed", {"response": report["response_summary"]})
    else:
        _append_check(report, "remote_query", "ok", {"response": report["response_summary"]})

    if sources:
        _append_check(report, "sources", "ok", {"sources": sources})
    else:
        _append_check(report, "sources", "failed", {"msg": "remote KB response did not expose traceable sources or card identifiers"})

    if response_ok and (rag_context.strip() or sources) and voice_answer:
        report["no_fabrication_check"] = "pass"
        report["no_fabrication_reason"] = "answer was generated from remote KB response fields; LLM call was not required for this smoke report"
        _append_check(report, "no_fabrication", "ok", {"reason": report["no_fabrication_reason"]})
    else:
        report["no_fabrication_reason"] = "remote KB response was empty or failed; no pass evidence should be claimed"
        _append_check(report, "no_fabrication", "failed", {"reason": report["no_fabrication_reason"]})

    return _finalize(report)


async def run_agent_rag_smoke(
    settings: Settings,
    *,
    agent_base_url: str,
    agent_api_token: str = "",
    query: str,
    event_type: str = "",
    cargo_type: str = "",
    un_number: str = "",
    cas_number: str = "",
    vehicle_id: str = "",
    task_id: str = "",
    location: str = "",
    require_llm_rag: bool = False,
) -> Dict[str, Any]:
    auth_scheme = (settings.knowledge_auth_scheme or "bearer").strip().lower()
    safe_auth_scheme = auth_scheme if auth_scheme in {"bearer", "raw"} else "custom"
    auth_header = (settings.knowledge_auth_header or "Authorization").strip()
    safe_auth_header = auth_header if auth_header.lower() in {"authorization", "token", "x-token", "x-api-token", "api-token"} else "custom"
    report: Dict[str, Any] = {
        "code": 200,
        "status": "ok",
        "mode": "agent_rag",
        "knowledge_base_url_configured": bool(settings.knowledge_base_url),
        "query": query,
        "query_params": {},
        "knowledge_source": "unknown",
        "auth_scheme": safe_auth_scheme,
        "auth_header": safe_auth_header,
        "request_method": "",
        "request_path": "",
        "knowledge_request_method": "",
        "knowledge_request_path": "",
        "agent_request_method": "POST",
        "agent_request_path": "/knowledge/query",
        "remote_response_code": "",
        "agent_response_code": "",
        "agent_http_status": "",
        "local_index_bypassed": False,
        "agent_endpoint": "/knowledge/query",
        "rag_chain_status": "",
        "rag_context_chars": 0,
        "require_llm_rag": bool(require_llm_rag),
        "llm_model": settings.llm_model,
        "sources": [],
        "llm_answer": "",
        "fallback_used": "none",
        "no_fabrication_check": "failed",
        "no_fabrication_reason": "",
        "response_summary": {},
        "checks": [],
        "warnings": [
            "Agent RAG smoke calls the Agent /knowledge/query endpoint. It does not prove first-phase acceptance by itself.",
            "Only rag_chain_status=full_agent_rag together with knowledge_request_method/path proves the Agent used LLM generation after traceable knowledge retrieval.",
        ],
    }
    if not agent_base_url:
        _append_check(report, "agent_base_url", "failed", {"msg": "--agent-base-url or ESCORT_AGENT_BASE_URL is required"})
        return _finalize(report)
    if not query:
        _append_check(report, "query", "failed", {"msg": "--query is required"})
        return _finalize(report)

    body = _compact_dict(
        {
            "query": query,
            "event_type": event_type,
            "cargo_type": cargo_type,
            "un_number": un_number,
            "cas_number": cas_number,
            "vehicle_id": vehicle_id,
            "task_id": task_id,
            "location": location,
        }
    )
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                urljoin(agent_base_url.rstrip("/") + "/", "knowledge/query"),
                json=body,
                headers=_agent_headers(agent_api_token),
            )
        report["agent_http_status"] = response.status_code
        data = response.json()
    except Exception as exc:
        _append_check(report, "agent_query", "failed", {"msg": f"Agent /knowledge/query failed: {exc}"})
        return _finalize(report)

    if not isinstance(data, dict):
        _append_check(report, "agent_query", "failed", {"msg": "Agent response is not a JSON object"})
        return _finalize(report)

    report["query_params"] = _compact_dict(data.get("query_params") if isinstance(data.get("query_params"), dict) else body)
    raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
    report["agent_response_code"] = data.get("code", response.status_code)
    report["remote_response_code"] = raw.get("code", data.get("code", response.status_code))
    report["llm_model"] = str(data.get("llm_model") or settings.llm_model or "")
    report["knowledge_request_method"] = str(data.get("knowledge_request_method") or "")
    report["knowledge_request_path"] = str(data.get("knowledge_request_path") or "")
    report["request_method"] = report["knowledge_request_method"]
    report["request_path"] = report["knowledge_request_path"]
    report["response_summary"] = _response_summary(raw or data, str(data.get("rag_context") or ""))
    explicit_source = str(data.get("knowledge_source") or "").strip().lower()
    explicit_remote_source = explicit_source == "remote"
    local_source = explicit_source == "local" or _is_local_knowledge_source(raw)
    report["knowledge_source"] = "remote" if explicit_remote_source else "local" if local_source else "unknown"
    explicit_local_index_bypassed = "local_index_bypassed" in data and bool(data.get("local_index_bypassed"))
    report["local_index_bypassed"] = explicit_local_index_bypassed
    report["sources"] = data.get("sources") if isinstance(data.get("sources"), list) else _collect_sources(raw)
    report["llm_answer"] = str(data.get("answer") or "")
    rag_context = str(data.get("rag_context") or "")
    report["rag_context_chars"] = len(rag_context)
    rag_used = bool(data.get("rag"))
    knowledge_request_traceable = bool(report["knowledge_request_method"].strip() and report["knowledge_request_path"].strip())
    agent_response_success = response.status_code < 400 and api_ok(data)
    remote_response_success = _success_code(report["remote_response_code"])
    agent_rag_content_ready = bool(
        rag_used
        and report["rag_context_chars"] > 0
        and report["sources"]
    )
    agent_rag_chain_ready = bool(
        agent_rag_content_ready
        and agent_response_success
        and remote_response_success
        and explicit_remote_source
        and explicit_local_index_bypassed
    )
    actual_llm_model = _actual_llm_model(report["llm_model"])
    full_agent_rag_ready = bool(
        agent_rag_chain_ready
        and knowledge_request_traceable
        and require_llm_rag
        and actual_llm_model
    )
    if full_agent_rag_ready:
        report["rag_chain_status"] = "full_agent_rag"
        report["fallback_used"] = "none"
    elif agent_rag_content_ready:
        report["rag_chain_status"] = "agent_trace_incomplete"
        missing = []
        if not knowledge_request_traceable:
            missing.append("knowledge_request_evidence")
        if not require_llm_rag:
            missing.append("require_llm_rag")
        if not actual_llm_model:
            missing.append("actual_llm_model")
        if not agent_response_success:
            missing.append("agent_response_success")
        if not remote_response_success:
            missing.append("remote_response_success")
        if not explicit_remote_source:
            missing.append("knowledge_source_evidence")
        if not explicit_local_index_bypassed:
            missing.append("local_index_bypassed_evidence")
        report["fallback_used"] = "missing_" + "_and_".join(missing or ["llm_generation_evidence"])
    elif rag_context:
        report["rag_chain_status"] = "agent_kb_without_llm"
        report["fallback_used"] = str(data.get("reason") or "llm_not_used")
    else:
        report["rag_chain_status"] = "agent_empty_context"
        report["fallback_used"] = str(data.get("reason") or "empty_context")

    if not agent_response_success:
        _append_check(report, "agent_query", "failed", {"http_status": response.status_code, "response": report["response_summary"]})
    else:
        _append_check(report, "agent_query", "ok", {"http_status": response.status_code, "response": report["response_summary"]})

    if remote_response_success:
        _append_check(report, "remote_response_code", "ok", {"remote_response_code": report["remote_response_code"]})
    else:
        _append_check(report, "remote_response_code", "failed", {"remote_response_code": report["remote_response_code"]})

    if explicit_remote_source and explicit_local_index_bypassed:
        _append_check(report, "remote_source", "ok", {"knowledge_source": report["knowledge_source"]})
    else:
        _append_check(
            report,
            "remote_source",
            "failed",
            {"msg": "Agent response did not explicitly prove knowledge_source=remote and local_index_bypassed=true; local or inferred results cannot be remote KB pass evidence"},
        )

    if knowledge_request_traceable:
        _append_check(
            report,
            "knowledge_request",
            "ok",
            {
                "knowledge_request_method": report["knowledge_request_method"],
                "knowledge_request_path": report["knowledge_request_path"],
            },
        )
    else:
        _append_check(
            report,
            "knowledge_request",
            "failed",
            {"msg": "Agent response did not expose knowledge_request_method and knowledge_request_path"},
        )

    if report["sources"]:
        _append_check(report, "sources", "ok", {"sources": report["sources"]})
    else:
        _append_check(report, "sources", "failed", {"msg": "Agent response did not expose traceable knowledge sources or card identifiers"})

    if require_llm_rag and actual_llm_model:
        _append_check(report, "llm_model", "ok", {"llm_model": report["llm_model"]})
    elif require_llm_rag:
        _append_check(report, "llm_model", "failed", {"llm_model": report["llm_model"], "msg": "full Agent RAG requires an actual LLM model name"})
    else:
        _append_check(report, "llm_model", "ok", {"llm_model": report["llm_model"], "require_llm_rag": False})

    if full_agent_rag_ready:
        _append_check(report, "llm_rag", "ok", {"rag_chain_status": report["rag_chain_status"]})
    elif require_llm_rag:
        _append_check(report, "llm_rag", "failed", {"rag_chain_status": report["rag_chain_status"], "reason": data.get("reason", "")})
    elif rag_used:
        _append_check(
            report,
            "llm_rag",
            "ok",
            {
                "rag_chain_status": report["rag_chain_status"],
                "msg": "Agent returned rag=true, but remote_source/no_fabrication checks still decide whether this is valid remote KB evidence",
            },
        )
    else:
        _append_check(report, "llm_rag", "ok", {"rag_chain_status": report["rag_chain_status"], "require_llm_rag": False})

    if full_agent_rag_ready and report["llm_answer"]:
        report["no_fabrication_check"] = "pass"
        report["no_fabrication_reason"] = "answer was generated by Agent from the knowledge response and traceable context"
        _append_check(report, "no_fabrication", "ok", {"reason": report["no_fabrication_reason"]})
    else:
        report["no_fabrication_reason"] = "Agent response lacked remote source, knowledge request trace, answer, or traceable context"
        _append_check(report, "no_fabrication", "failed", {"reason": report["no_fabrication_reason"]})

    return _finalize(report)


def format_remote_kb_markdown(report: Dict[str, Any]) -> str:
    query_params = json.dumps(report.get("query_params", {}), ensure_ascii=False, sort_keys=True)
    sources = "; ".join(str(item) for item in report.get("sources", []) if str(item).strip()) or "none"
    lines = [
        "# Remote KB Evidence",
        "",
        f"query: {report.get('query', '')}",
        f"mode: {report.get('mode', '')}",
        f"query_params: {query_params}",
        f"knowledge_source: {report.get('knowledge_source', 'remote')}",
        f"auth_scheme: {report.get('auth_scheme', '')}",
        f"auth_header: {report.get('auth_header', '')}",
        f"request_method: {report.get('request_method', '')}",
        f"request_path: {report.get('request_path', '')}",
        f"knowledge_request_method: {report.get('knowledge_request_method', '')}",
        f"knowledge_request_path: {report.get('knowledge_request_path', '')}",
        f"agent_request_method: {report.get('agent_request_method', '')}",
        f"agent_request_path: {report.get('agent_request_path', '')}",
        f"remote_response_code: {report.get('remote_response_code', '')}",
        f"agent_response_code: {report.get('agent_response_code', '')}",
        f"agent_http_status: {report.get('agent_http_status', '')}",
        f"local_index_bypassed: {str(bool(report.get('local_index_bypassed'))).lower()}",
        f"agent_endpoint: {report.get('agent_endpoint', 'not_called')}",
        f"rag_chain_status: {report.get('rag_chain_status', 'remote_kb_only')}",
        f"rag_context_chars: {report.get('rag_context_chars', '')}",
        f"require_llm_rag: {str(bool(report.get('require_llm_rag'))).lower()}",
        f"llm_model: {report.get('llm_model', 'not_called')}",
        f"sources: {sources}",
        f"llm_answer: {report.get('llm_answer', '') or 'none'}",
        f"fallback_used: {report.get('fallback_used', '')}",
        f"no_fabrication_check: {report.get('no_fabrication_check', 'failed')}",
        f"no_fabrication_reason: {report.get('no_fabrication_reason', '')}",
        f"smoke_status: {report.get('smoke_status') or report.get('status', '')}",
        f"response_summary: {json.dumps(report.get('response_summary', {}), ensure_ascii=False, sort_keys=True)}",
        "",
        "notes: This file is generated by remote_kb_smoke.py. It is not sufficient to mark first-phase acceptance pass without dev/review/supervisor signoff.",
        "",
    ]
    return "\n".join(lines)


def _collect_sources(raw: Dict[str, Any]) -> List[str]:
    sources: List[str] = []

    def add(value: Any) -> None:
        text = _clean_source(value)
        if text and text not in sources:
            sources.append(text)

    if isinstance(raw, dict):
        add(raw.get("source"))
        add(raw.get("sourceName"))
        add(raw.get("source_name"))
        data = raw.get("data")
    else:
        data = raw

    for record in _extract_records(data):
        add(record.get("uniqueCode") or record.get("cardCode") or record.get("id"))
        un_number = record.get("unNumber") or record.get("un_number")
        product = record.get("productChineseName") or record.get("productName") or record.get("chineseName")
        if un_number or product:
            add(" ".join(str(item) for item in (un_number, product) if item))
    return sources[:8]


def _extract_records(data: Any) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if any(key in node for key in ("unNumber", "uniqueCode", "productName", "productChineseName", "casNo", "answer")):
                records.append(node)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for item in node[:8]:
                walk(item)

    walk(data)
    return records


def _response_summary(raw: Dict[str, Any], rag_context: str) -> Dict[str, Any]:
    data = raw.get("data") if isinstance(raw, dict) else None
    records = _extract_records(data)
    return _sanitize_remote_report(
        {
            "code": raw.get("code") if isinstance(raw, dict) else None,
            "msg": raw.get("msg") if isinstance(raw, dict) else "",
            "record_count": len(records),
            "rag_context_chars": len(rag_context or ""),
            "data_keys": sorted(data.keys())[:12] if isinstance(data, dict) else [],
        }
    )


def _compact_dict(value: Dict[str, Any]) -> Dict[str, Any]:
    return {key: item for key, item in value.items() if item not in ("", None, [], {})}


def _agent_headers(agent_api_token: str) -> Dict[str, str]:
    if not agent_api_token:
        return {}
    return {"Authorization": f"Bearer {agent_api_token}"}


def _is_local_knowledge_source(raw: Dict[str, Any]) -> bool:
    source = str((raw or {}).get("source") or "").strip().lower()
    return source in {"local_disposal_cards", "local_disposal_card"}


def _success_code(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        code = int(str(value).strip())
    except (TypeError, ValueError):
        return str(value or "").strip().lower() in {"ok", "pass", "success"}
    return code == 0 or 200 <= code < 300


def _actual_llm_model(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return text not in {"", "not_called", "unknown", "none", "null", "n/a", "na", "-", "empty"}


def _remote_request_evidence(settings: Settings, query_params: Dict[str, Any]) -> Dict[str, Any]:
    if settings.knowledge_query_path:
        return {
            "request_method": settings.knowledge_query_method,
            "request_path": settings.knowledge_query_path,
            "knowledge_request_method": settings.knowledge_query_method,
            "knowledge_request_path": settings.knowledge_query_path,
            "local_index_bypassed": True,
        }
    query_type = str(query_params.get("query_type") or "ai_card")
    return {
        "request_method": "GET",
        "request_path": DEFAULT_PATHS.get(query_type, DEFAULT_PATHS["ai_card"]),
        "knowledge_request_method": "GET",
        "knowledge_request_path": DEFAULT_PATHS.get(query_type, DEFAULT_PATHS["ai_card"]),
        "local_index_bypassed": True,
    }


def _append_check(report: Dict[str, Any], name: str, status: str, detail: Dict[str, Any]) -> None:
    report["checks"].append({"name": name, "status": status, **_sanitize_remote_report(detail)})


def _finalize(report: Dict[str, Any]) -> Dict[str, Any]:
    if any(check.get("status") == "failed" for check in report.get("checks", [])):
        report["code"] = 500
        report["status"] = "failed"
    report["smoke_status"] = report.get("status", "")
    return _sanitize_remote_report(report)


def _sanitize_remote_report(value: Any, *, key: str = "") -> Any:
    lowered_key = str(key or "").lower().replace("-", "_")
    if any(fragment in lowered_key for fragment in REMOTE_KB_RESPONSE_SENSITIVE_KEYS):
        return "***"
    value = sanitize_for_trace(value)
    if isinstance(value, dict):
        return {item_key: _sanitize_remote_report(item_value, key=str(item_key)) for item_key, item_value in value.items()}
    if isinstance(value, list):
        return [_sanitize_remote_report(item, key=key) for item in value]
    if isinstance(value, str) and len(value) > 1200:
        return value[:1200].rstrip() + "...[truncated]"
    return value


def _clean_source(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    return " ".join(text.split())[:180]


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test Escort Agent remote emergency knowledge base integration.")
    parser.add_argument(
        "--agent-base-url",
        default="",
        help="Call Agent /knowledge/query instead of direct KB when set; defaults to ESCORT_AGENT_BASE_URL only when no direct KB args are provided",
    )
    parser.add_argument("--agent-token", default="", help="Override ESCORT_AGENT_API_TOKEN for Agent /knowledge/query; never printed")
    parser.add_argument("--require-llm-rag", action="store_true", help="Fail Agent mode unless /knowledge/query returns rag=true")
    parser.add_argument("--base-url", default="", help="Override ESCORT_KB_BASE_URL")
    parser.add_argument("--token", default="", help="Override ESCORT_KB_API_TOKEN; never printed")
    parser.add_argument("--auth-scheme", default="", help="Override ESCORT_KB_AUTH_SCHEME, for example bearer or raw")
    parser.add_argument("--auth-header", default="", help="Override ESCORT_KB_AUTH_HEADER, for example Authorization or token")
    parser.add_argument("--query", required=True, help="Driver question, redacted if written to evidence")
    parser.add_argument("--event-type", default="", help="Optional event type, for example leak/fire/first_aid")
    parser.add_argument("--cargo-type", default="", help="Optional cargo type")
    parser.add_argument("--un-number", default="", help="Optional UN number")
    parser.add_argument("--cas-number", default="", help="Optional CAS number")
    parser.add_argument("--vehicle-id", default="", help="Optional masked or staging vehicle id")
    parser.add_argument("--task-id", default="", help="Optional masked or staging task id")
    parser.add_argument("--location", default="", help="Optional coarse location only")
    parser.add_argument("--output", default="", help="Optional path to write sanitized JSON report")
    parser.add_argument("--markdown-output", default="", help="Optional path to write remote-kb.md style evidence")
    args = parser.parse_args()

    env_settings = Settings()
    agent_base_url = str(args.agent_base_url or "").strip()
    explicit_direct_kb_args = any(
        str(getattr(args, name, "") or "").strip()
        for name in ("base_url", "token", "auth_scheme", "auth_header")
    )
    if not agent_base_url and not explicit_direct_kb_args:
        agent_base_url = os.getenv("ESCORT_AGENT_BASE_URL", "").strip()
    settings = Settings(
        knowledge_base_url=args.base_url or env_settings.knowledge_base_url,
        knowledge_api_token=args.token or env_settings.knowledge_api_token,
        knowledge_auth_scheme=args.auth_scheme or env_settings.knowledge_auth_scheme,
        knowledge_auth_header=args.auth_header or env_settings.knowledge_auth_header,
        knowledge_query_path=env_settings.knowledge_query_path,
        knowledge_query_method=env_settings.knowledge_query_method,
        knowledge_person_code=env_settings.knowledge_person_code,
        knowledge_local_index_path=env_settings.knowledge_local_index_path,
        llm_model=env_settings.llm_model,
        request_timeout_seconds=env_settings.request_timeout_seconds,
    )
    if agent_base_url:
        report = asyncio.run(
            run_agent_rag_smoke(
                settings,
                agent_base_url=agent_base_url,
                agent_api_token=args.agent_token or env_settings.agent_api_token,
                query=args.query,
                event_type=args.event_type,
                cargo_type=args.cargo_type,
                un_number=args.un_number,
                cas_number=args.cas_number,
                vehicle_id=args.vehicle_id,
                task_id=args.task_id,
                location=args.location,
                require_llm_rag=args.require_llm_rag,
            )
        )
    else:
        report = asyncio.run(
            run_remote_kb_smoke(
                settings,
                query=args.query,
                event_type=args.event_type,
                cargo_type=args.cargo_type,
                un_number=args.un_number,
                cas_number=args.cas_number,
                vehicle_id=args.vehicle_id,
                task_id=args.task_id,
                location=args.location,
            )
        )
    report_json = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report_json + "\n", encoding="utf-8")
    if args.markdown_output:
        markdown_output = Path(args.markdown_output)
        markdown_output.parent.mkdir(parents=True, exist_ok=True)
        markdown_output.write_text(format_remote_kb_markdown(report), encoding="utf-8")
    print(report_json)
    return 0 if report.get("code") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
