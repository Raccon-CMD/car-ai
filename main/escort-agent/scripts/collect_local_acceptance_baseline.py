#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


ROOT = Path(__file__).resolve().parents[1]
XIAOZHI_ROOT = ROOT.parent / "xiaozhi-server"
CHINA_TZ = timezone(timedelta(hours=8))
TEXT_LIMIT = 6000
FORBIDDEN_DEVICE_PATH = "/agent/" + "device/"
FORBIDDEN_TERMS = ("\u504f\u822a", "\u8def\u7ebf\u7ea0\u504f", "\u8f68\u8ff9\u98ce\u9669", FORBIDDEN_DEVICE_PATH)
ALLOWED_FORBIDDEN_CONTEXT = ("\u4e0d\u505a", "\u4e0d\u5f97", "\u7981\u6b62", "\u4e0d\u89e6\u53d1", "\u4e0d\u4ee3\u8868", "\u4e0d\u7eb3\u5165")
CONTRADICTORY_FORBIDDEN_CONTEXT = ("\u4f46", "\u4f46\u662f", "\u4e0d\u8fc7", "\u5b9e\u9645", "\u5df2\u5b9e\u73b0", "\u5b9e\u73b0\u4e86", "\u542f\u7528", "\u5f00\u542f", "\u652f\u6301", "\u63d0\u4f9b")
DOCS_TO_CHECK = (
    "docs/总控规格说明.md",
    "docs/AI深度审查任务书.md",
    "docs/开发审查协作TODO.md",
    "docs/第一阶段外部验收证据清单.md",
)
SCAN_TARGETS = (
    "escort_agent",
    "scripts",
    "tests",
    "../xiaozhi-server/core/api/agent_speak_handler.py",
    "../xiaozhi-server/plugins_func/functions/escort_agent.py",
)
SENSITIVE_PATTERNS = (
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{16,}\b"),
    re.compile(r"(?i)\b(?:sk|ak|rk|tk|tp|pat|ghp|gho|xoxb|xoxp)[-_][A-Za-z0-9_-]{16,}\b"),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    re.compile(r"(?<!\d)\d{6}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])\d{3}[0-9Xx](?!\d)"),
    re.compile(r"(?i)(?:latitude|longitude|lat|lng|经度|纬度)[\"'\s:=：,]{1,12}-?\d{1,3}\.\d{4,}"),
)


def collect_local_baseline(
    package_dir: Path,
    *,
    escort_root: Path = ROOT,
    xiaozhi_root: Path = XIAOZHI_ROOT,
    timeout_seconds: int = 300,
    include_xiaozhi: bool = True,
    run_verifier: bool = True,
) -> Dict[str, Any]:
    package_dir = Path(package_dir).resolve()
    escort_root = Path(escort_root).resolve()
    xiaozhi_root = Path(xiaozhi_root).resolve()
    report: Dict[str, Any] = {
        "code": 200,
        "status": "pass",
        "package_dir": str(package_dir),
        "generated_at": datetime.now(CHINA_TZ).isoformat(),
        "results": [],
        "warnings": [],
    }
    if not package_dir.exists() or not package_dir.is_dir():
        return _failed_report(report, f"evidence package directory does not exist: {package_dir}")
    manifest = _load_manifest(package_dir, report)
    if manifest is None:
        return _finalize(report)

    command_results = _run_baseline_commands(
        escort_root,
        xiaozhi_root,
        timeout_seconds=timeout_seconds,
        include_xiaozhi=include_xiaozhi,
    )
    report["results"].extend(command_results)
    report["results"].append(_docs_fence_check(escort_root))
    report["results"].append(_forbidden_scan(escort_root))

    _write_security_scan(package_dir, report, verifier_result=None, verifier_skipped=not run_verifier)
    _update_manifest(package_dir, manifest, report, verifier_result=None, verifier_skipped=not run_verifier)

    verifier_result = None
    if run_verifier:
        verifier_result = _run_verifier(package_dir, escort_root, timeout_seconds)
        report["results"].append(verifier_result)
        _write_security_scan(package_dir, report, verifier_result=verifier_result, verifier_skipped=False)
        _update_manifest(package_dir, manifest, report, verifier_result=verifier_result, verifier_skipped=False)

    return _finalize(report, verifier_result=verifier_result, verifier_skipped=not run_verifier)


def _run_baseline_commands(
    escort_root: Path,
    xiaozhi_root: Path,
    *,
    timeout_seconds: int,
    include_xiaozhi: bool,
) -> List[Dict[str, Any]]:
    results = [
        _run_command(
            "escort_agent_tests",
            [".venv/bin/python", "-m", "unittest", "tests.test_core"],
            cwd=escort_root,
            timeout_seconds=timeout_seconds,
        ),
        _run_command(
            "compileall",
            [".venv/bin/python", "-m", "compileall", "escort_agent", "scripts", "tests"],
            cwd=escort_root,
            timeout_seconds=timeout_seconds,
        ),
    ]
    if include_xiaozhi:
        results.append(
            _run_command(
                "xiaozhi_tests",
                ["python3", "-m", "unittest", "tests.test_agent_speak_handler", "tests.test_escort_agent_plugin"],
                cwd=xiaozhi_root,
                timeout_seconds=timeout_seconds,
            )
        )
    else:
        results.append({"name": "xiaozhi_tests", "status": "skipped", "reason": "skipped by --skip-xiaozhi"})
    return results


def _run_command(name: str, command: Sequence[str], *, cwd: Path, timeout_seconds: int) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "name": name,
        "command": " ".join(command),
        "cwd": str(cwd),
        "status": "failed",
        "exit_code": None,
        "output": "",
    }
    try:
        completed = subprocess.run(
            list(command),
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        result["output"] = _shorten(_redact_text(str(exc)))
        result["reason"] = "timeout"
        return result
    except OSError as exc:
        result["output"] = _shorten(_redact_text(str(exc)))
        result["reason"] = "command_error"
        return result
    result["exit_code"] = completed.returncode
    result["status"] = "pass" if completed.returncode == 0 else "failed"
    result["output"] = _shorten(_redact_text(completed.stdout or ""))
    return result


def _run_verifier(package_dir: Path, escort_root: Path, timeout_seconds: int) -> Dict[str, Any]:
    result = _run_command(
        "evidence_package_verify",
        [".venv/bin/python", "scripts/verify_acceptance_evidence.py", str(package_dir), "--pretty"],
        cwd=escort_root,
        timeout_seconds=timeout_seconds,
    )
    verifier_status = _extract_verifier_status(str(result.get("output", "")))
    if verifier_status:
        result["verifier_status"] = verifier_status
        result["status"] = verifier_status
    elif result.get("exit_code") == 0:
        result["status"] = "partial"
    return result


def _docs_fence_check(escort_root: Path) -> Dict[str, Any]:
    details: List[Dict[str, Any]] = []
    failed = False
    for doc in DOCS_TO_CHECK:
        path = escort_root / doc
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            details.append({"file": doc, "status": "failed", "reason": str(exc)})
            failed = True
            continue
        fences = text.count("```")
        suspicious_tables = [
            line_no
            for line_no, line in enumerate(text.splitlines(), 1)
            if line.startswith("|") and line.endswith("|") and line.count("|") <= 2
        ]
        ok = fences % 2 == 0 and not suspicious_tables
        details.append({"file": doc, "status": "pass" if ok else "failed", "fences": fences, "suspicious_tables": suspicious_tables})
        failed = failed or not ok
    return {"name": "docs_fence_check", "status": "failed" if failed else "pass", "details": details}


def _forbidden_scan(escort_root: Path) -> Dict[str, Any]:
    escort_root = Path(escort_root).resolve()
    hits: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    for file_path in _scan_files(escort_root):
        try:
            lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for line_no, line in enumerate(lines, 1):
            matched = [term for term in FORBIDDEN_TERMS if term in line]
            if not matched:
                continue
            rel = str(file_path.relative_to(escort_root))
            hit = {"file": rel, "line": line_no, "terms": matched, "text": _shorten(_redact_text(line), limit=240)}
            hits.append(hit)
            if FORBIDDEN_DEVICE_PATH in matched or not _allowed_forbidden_context(line):
                failures.append(hit)
    return {
        "name": "forbidden_scan",
        "status": "failed" if failures else "pass",
        "hits": hits,
        "failures": failures,
        "rule": "Only negative or prohibitive mentions of forbidden scope are allowed.",
    }


def _scan_files(escort_root: Path) -> Iterable[Path]:
    for target in SCAN_TARGETS:
        path = (escort_root / target).resolve()
        if path.is_file() and path.suffix == ".py":
            yield path
        elif path.is_dir():
            yield from path.rglob("*.py")


def _load_manifest(package_dir: Path, report: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    path = package_dir / "manifest.json"
    if not path.exists():
        _failed_report(report, "manifest.json is required before collecting local baseline")
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        _failed_report(report, f"manifest.json cannot be read: {exc}")
        return None
    if not isinstance(payload, dict):
        _failed_report(report, "manifest.json must be an object")
        return None
    return payload


def _allowed_forbidden_context(line: str) -> bool:
    if not any(marker in line for marker in ALLOWED_FORBIDDEN_CONTEXT):
        return False
    return not any(marker in line for marker in CONTRADICTORY_FORBIDDEN_CONTEXT)


def _update_manifest(package_dir: Path, manifest: Dict[str, Any], report: Dict[str, Any], *, verifier_result: Optional[Dict[str, Any]], verifier_skipped: bool) -> None:
    status = _local_results_status(report, verifier_result, verifier_skipped=verifier_skipped)
    manifest["security_scan_result"] = {
        "status": status,
        "reason": _security_scan_reason(status),
    }
    (package_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_security_scan(package_dir: Path, report: Dict[str, Any], *, verifier_result: Optional[Dict[str, Any]], verifier_skipped: bool) -> None:
    local_status = _local_results_status(report, verifier_result, verifier_skipped=verifier_skipped)
    lines = [
        "# Security Scan",
        "",
        f"generated_at: {report['generated_at']}",
        f"local_baseline_status: {local_status}",
        "external_scope: not_checked_by_this_script",
        "",
        "This file records local baseline checks only. It does not prove business readback, real device playback, alert receipt, queue ACK, or remote KB source evidence.",
        "",
    ]
    for result in report.get("results", []):
        lines.extend(_format_result(result))
    if verifier_result is None:
        lines.extend(["## evidence_package_verify", "", "status: not_run", ""])
    (package_dir / "security-scan.md").write_text("\n".join(lines), encoding="utf-8")


def _format_result(result: Dict[str, Any]) -> List[str]:
    lines = [f"## {result.get('name', 'unknown')}", "", f"status: {result.get('status', '')}"]
    if result.get("command"):
        lines.append(f"command: {result['command']}")
    if result.get("cwd"):
        lines.append(f"cwd: {result['cwd']}")
    if "exit_code" in result:
        lines.append(f"exit_code: {result.get('exit_code')}")
    if result.get("reason"):
        lines.append(f"reason: {result['reason']}")
    if result.get("details") is not None:
        lines.append("details:")
        lines.append(json.dumps(result["details"], ensure_ascii=False, indent=2))
    if result.get("hits") is not None:
        lines.append("hits:")
        lines.append(json.dumps(result["hits"], ensure_ascii=False, indent=2))
    output = result.get("output", "")
    if output:
        lines.extend(["output:", "```text", output, "```"])
    lines.append("")
    return lines


def _local_results_status(report: Dict[str, Any], verifier_result: Optional[Dict[str, Any]], *, verifier_skipped: bool) -> str:
    partial = verifier_skipped
    for result in report.get("results", []):
        status = result.get("status")
        if result.get("name") == "evidence_package_verify" and verifier_result is None:
            continue
        if status in {"failed", "error"}:
            return "failed"
        if status in {"skipped", "not_run"}:
            partial = True
    return "partial" if partial else "pass"


def _security_scan_reason(status: str) -> str:
    if status == "pass":
        return "local baseline checks passed"
    if status == "partial":
        return "local baseline checks partially collected; skipped checks must be completed before full local baseline signoff"
    return "one or more local baseline checks failed"


def _extract_verifier_status(output: str) -> str:
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        return ""
    if isinstance(payload, dict):
        status = str(payload.get("status", "")).strip()
        if status in {"pass", "partial", "failed"}:
            return status
    return ""


def _failed_report(report: Dict[str, Any], message: str) -> Dict[str, Any]:
    report["code"] = 1
    report["status"] = "failed"
    report.setdefault("results", []).append({"name": "precheck", "status": "failed", "reason": message})
    return report


def _finalize(report: Dict[str, Any], verifier_result: Optional[Dict[str, Any]] = None, *, verifier_skipped: bool = False) -> Dict[str, Any]:
    local_status = _local_results_status(report, verifier_result, verifier_skipped=verifier_skipped)
    if local_status == "failed":
        report["code"] = 1
    report["status"] = local_status
    return report


def _redact_text(text: str) -> str:
    redacted = text
    for pattern in SENSITIVE_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def _shorten(text: str, *, limit: int = TEXT_LIMIT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Collect local baseline evidence into an Escort Agent acceptance package.")
    parser.add_argument("package_dir", help="Existing evidence package directory containing manifest.json")
    parser.add_argument("--escort-root", default=str(ROOT), help="Escort Agent project root")
    parser.add_argument("--xiaozhi-root", default=str(XIAOZHI_ROOT), help="xiaozhi-server project root")
    parser.add_argument("--timeout-seconds", type=int, default=300, help="Timeout for each command")
    parser.add_argument("--skip-xiaozhi", action="store_true", help="Skip xiaozhi-server local tests")
    parser.add_argument("--skip-verifier", action="store_true", help="Skip evidence package verifier command")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON result")
    args = parser.parse_args(argv)
    report = collect_local_baseline(
        Path(args.package_dir),
        escort_root=Path(args.escort_root),
        xiaozhi_root=Path(args.xiaozhi_root),
        timeout_seconds=args.timeout_seconds,
        include_xiaozhi=not args.skip_xiaozhi,
        run_verifier=not args.skip_verifier,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0 if report.get("code") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
