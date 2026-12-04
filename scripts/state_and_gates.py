#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
State Machine Controller (state_and_gates.py) — L0 Pure Python Stdlib.

Delegates the 8 declarative gate primitives to `gates_engine.py` and manages:
  - approve:            Rejects rubber-stamp phrases AND unreplaced TBD/TODO/YYYY-MM-DD placeholders,
                        freezes spec_sha256, statement, and reference_version_lock.
  - record_acquisition: Validates new material inside acquisition_scope whitelist without breaking spec_sha256.
  - check_stale:        Verifies spec, inputs/scripts/rules, reference_version_lock, registered artifacts
                        (factsheet/report.md/report.html/aligned/reconciliation_bridge), and audit_report hashes;
                        marks STALE + exit 1 on any post-audit drift.
  - check_gates:        Executes declarative gates via gates_engine.py (never emits false-green when 0 checks ran).
"""
from __future__ import annotations

import argparse
import errno
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import constants  # noqa: E402
import gates_engine  # noqa: E402

# Re-export gate helpers for backwards compatibility with existing callers & tests
ALL_GATE_NAMES = gates_engine.ALL_GATE_NAMES
_gate_low_n = gates_engine._gate_low_n
_scan_text_for_pii = gates_engine._scan_text_for_pii
_bom_dfs_rollup = gates_engine._bom_dfs_rollup
_eval_cmp = gates_engine._eval_cmp
_normalize_json_value = common.normalize_json_value

_PLACEHOLDER_VALUE_RE = re.compile(
    r"(?i:\b(?:TBD|TODO)\b)|待定|YYYY-MM-DD|YYYY-QN|REQUIRED_AT_S\d+|<[^<>]{1,40}>"
)


def _is_readonly_os_error(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (
        errno.EACCES,
        errno.EPERM,
        errno.EROFS,
    )


def _valid_http_url(url: str) -> tuple[bool, str]:
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return False, ""
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, ""
    if parsed.username or parsed.password:
        return False, ""
    return True, parsed.hostname.lower()


def _parse_kv_or_json(items: list[str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not items:
        return out
    for raw in items:
        s = raw.strip()
        if not s:
            continue
        p = Path(s)
        if p.exists() and p.is_file():
            loaded = common.load_structured_file(p)
            if isinstance(loaded, dict):
                out.update(loaded)
                continue
        if s.startswith("{") and s.endswith("}"):
            loaded = json.loads(s)
            if isinstance(loaded, dict):
                out.update(loaded)
                continue
        if "=" in s:
            k, v = s.split("=", 1)
            out[k.strip()] = v.strip()
            continue
        raise ValueError(f"Cannot parse --ref-lock entry (expected JSON, file path, or key=value): {raw!r}")
    return out


def _find_spec_placeholders(spec: dict[str, Any], merged_ref_lock: dict[str, Any]) -> list[dict[str, str]]:
    """Detect unfilled TBD/TODO or template placeholders (YYYY-MM-DD, REQUIRED_AT_S1, etc.) before approve."""
    issues: list[dict[str, str]] = []
    for fld in ("decision_question", "audience"):
        val = str(spec.get(fld) or "").strip()
        if not val or _PLACEHOLDER_VALUE_RE.search(val):
            issues.append({"field": fld, "value": val, "reason": "Empty or contains TBD/TODO placeholder"})

    def _scan_lock(obj: Any, prefix: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                _scan_lock(v, f"{prefix}.{k}")
        elif isinstance(obj, list):
            for idx, v in enumerate(obj):
                _scan_lock(v, f"{prefix}[{idx}]")
        elif isinstance(obj, str):
            if _PLACEHOLDER_VALUE_RE.search(obj):
                issues.append({"field": prefix, "value": obj, "reason": "Contains unfilled template placeholder"})

    _scan_lock(merged_ref_lock, "reference_version_lock")
    return issues


# ---------------------------------------------------------------------------
# Action 1: approve
# ---------------------------------------------------------------------------


def action_approve(
    workspace: Path,
    statement: str,
    approver: str = "human",
    ref_lock_overrides: list[str] | None = None,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    spec_path = common.control_dir(ws) / "study_spec.yaml"
    spec = common.load_spec(ws)
    state = common.load_state(ws)

    if common.is_rubber_stamp_approval(statement):
        return (
            common.format_error_payload(
                f"Approval statement {statement!r} rejected as non-substantive rubber-stamp filler. "
                "Provide a concrete substantive confirmation naming scope/metrics/criteria.",
                next_step="Re-run with --statement quoting the human's concrete approval (scope, metrics, version lock).",
                code="RUBBER_STAMP_APPROVAL_REJECTED",
                action="approve",
            ),
            1,
        )

    merged_ref_lock: dict[str, Any] = {}
    if isinstance(spec.get("reference_version_lock"), dict):
        merged_ref_lock.update(common.normalize_json_value(spec["reference_version_lock"]))
    overrides = common.normalize_json_value(_parse_kv_or_json(ref_lock_overrides))
    if overrides:
        merged_ref_lock.update(overrides)
        spec["reference_version_lock"] = merged_ref_lock

    # P0-9: Reject approval when study_spec.yaml still has TBD/TODO or YYYY-MM-DD template placeholders
    placeholder_issues = _find_spec_placeholders(spec, merged_ref_lock)
    if placeholder_issues:
        return (
            common.format_error_payload(
                f"Cannot approve study_spec.yaml with {len(placeholder_issues)} unfilled placeholder(s).",
                next_step=(
                    "Edit _control/study_spec.yaml to fill concrete `decision_question`, `audience`, and "
                    "replace all `YYYY-MM-DD`/`REQUIRED_AT_S1` fields in `reference_version_lock` "
                    "(or pass --ref-lock key=value overrides), then re-run --action approve."
                ),
                code="SPEC_CONTAINS_PLACEHOLDERS",
                action="approve",
                placeholder_violations=placeholder_issues,
            ),
            1,
        )

    now = common.utc_now_iso()
    spec["approval"] = {
        "status": "approved",
        "approver": approver,
        "statement": statement.strip(),
        "approved_at": now,
    }
    common.save_spec(ws, spec)
    spec_sha = common.sha256_file(spec_path)

    state["spec_approved"] = True
    state["spec_sha256"] = spec_sha
    state["reference_version_lock"] = merged_ref_lock
    state["approval_record"] = {
        "approver": approver,
        "statement": statement.strip(),
        "approved_at": now,
        "spec_sha256": spec_sha,
    }
    state["stale"] = False
    state["stale_reasons"] = []
    if state.get("current_stage") in ("S0", "S1-A", "S1-B", "S2"):
        state["current_stage"] = "S3-B" if state.get("track") == "B" else "S3-A"
    common.save_state(ws, state)

    decisions_path = common.control_dir(ws) / "abandoned_and_decisions.md"
    if decisions_path.exists():
        safe_stmt = statement.strip().replace("\n", " ").replace("|", "\\|")
        line = f"| `{now}` | `{approver}` | `{spec_sha[:12]}` | {safe_stmt} |\n"
        txt = decisions_path.read_text(encoding="utf-8")
        marker = "## 2. Abandoned Branches"
        if marker in txt:
            txt = txt.replace(marker, line + "\n" + marker, 1)
        else:
            txt = txt.rstrip() + "\n" + line
        decisions_path.write_text(txt, encoding="utf-8")

    return (
        {
            "ok": True,
            "action": "approve",
            "spec_sha256": spec_sha,
            "approver": approver,
            "statement": statement.strip(),
            "reference_version_lock": merged_ref_lock,
            "approved_at": now,
        },
        0,
    )


# ---------------------------------------------------------------------------
# Action 2: record_acquisition
# ---------------------------------------------------------------------------


def action_record_acquisition(
    workspace: Path,
    source_id: str,
    category: str | None = None,
    file_path: str | None = None,
    url: str | None = None,
    note: str = "",
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    spec = common.load_spec(ws)
    state = common.load_state(ws)

    scope = spec.get("acquisition_scope")
    if not scope:
        return (
            common.format_error_payload(
                "study_spec.yaml has no acquisition_scope whitelist defined.",
                next_step="Define acquisition_scope.allowed_categories/allowed_domains/allowed_path_prefixes in _control/study_spec.yaml.",
                code="ACQUISITION_SCOPE_NOT_DEFINED",
                action="record_acquisition",
            ),
            1,
        )

    if isinstance(scope, list):
        allowed_categories = [str(x).strip() for x in scope if str(x).strip()]
        allowed_domains: list[str] = []
        allowed_prefixes: list[str] = []
    elif isinstance(scope, dict):
        allowed_categories = [str(x).strip() for x in (scope.get("allowed_categories") or []) if str(x).strip()]
        allowed_domains = [str(x).strip().lower() for x in (scope.get("allowed_domains") or []) if str(x).strip()]
        allowed_prefixes = [str(x).strip() for x in (scope.get("allowed_path_prefixes") or []) if str(x).strip()]
    else:
        return (
            common.format_error_payload(
                f"Invalid acquisition_scope type: {type(scope).__name__}",
                next_step="Ensure acquisition_scope in _control/study_spec.yaml is a mapping or list.",
                code="INVALID_ACQUISITION_SCOPE",
                action="record_acquisition",
            ),
            1,
        )

    violations: list[str] = []
    if allowed_categories:
        if not category or category.strip() not in allowed_categories:
            violations.append(
                f"Category {category!r} not in acquisition_scope.allowed_categories={allowed_categories}"
            )

    if url:
        ok_url, host = _valid_http_url(url)
        if not ok_url:
            violations.append(f"Invalid or credential-bearing URL: {url!r}")
        elif allowed_domains:
            if not any(host == dom or host.endswith("." + dom) for dom in allowed_domains):
                violations.append(f"URL domain {host!r} not in acquisition_scope.allowed_domains={allowed_domains}")

    file_sha: str | None = None
    rel_key: str | None = None
    if file_path:
        p = Path(file_path)
        if not p.is_absolute():
            p = (ws / p).resolve()
        else:
            p = p.resolve()
        if not p.exists() or not p.is_file():
            violations.append(f"Acquisition file not found: {file_path}")
        else:
            rel_key = common.rel_path_or_str(p, ws)
            if allowed_prefixes:
                if not any(rel_key.startswith(pref.rstrip("/") + "/") or rel_key == pref for pref in allowed_prefixes):
                    violations.append(
                        f"File path {rel_key!r} outside acquisition_scope.allowed_path_prefixes={allowed_prefixes}"
                    )
            file_sha = common.sha256_file(p)

    if violations:
        return (
            common.format_error_payload(
                "Acquisition violates study_spec.yaml acquisition_scope whitelist.",
                next_step="Use an allowed category/domain/path prefix or re-approve updated acquisition_scope in study_spec.yaml.",
                code="ACQUISITION_OUT_OF_SCOPE",
                action="record_acquisition",
                source_id=source_id,
                violations=violations,
            ),
            1,
        )

    now = common.utc_now_iso()
    entry = {
        "source_id": source_id,
        "category": category,
        "path": rel_key,
        "sha256": file_sha,
        "url": url,
        "note": note,
        "recorded_at": now,
    }
    state.setdefault("acquisitions", []).append(entry)
    if rel_key and file_sha:
        state.setdefault("input_hashes", {})[rel_key] = file_sha
    common.save_state(ws, state)

    return (
        {
            "ok": True,
            "action": "record_acquisition",
            "entry": entry,
            "spec_sha256_preserved": state.get("spec_sha256"),
        },
        0,
    )


# ---------------------------------------------------------------------------
# Action 3: check_stale (including P0-8 artifact & post-audit tamper detection)
# ---------------------------------------------------------------------------


def _resolve_workspace_asset(ws: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    if p.is_absolute():
        return p
    return ws / p


def _load_relay_manifest_files(ws: Path) -> set[str] | None:
    """Return declared member paths from _control/relay_manifest.json if present."""
    marker = common.control_dir(ws) / constants.RELAY_MANIFEST_NAME
    if not marker.exists():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        files = data.get("files") if isinstance(data, dict) else None
        if isinstance(files, dict):
            return {str(k).replace("\\", "/") for k in files.keys()}
    except Exception:
        return set()
    return set()


def _is_raw_or_unpacked_omitted_asset(asset_key: str, bucket_name: str, relay_files: set[str] | None) -> bool:
    """Decide whether a missing file is intentionally omitted by pack_relay (e.g. 00_raw/* or raw input/aligned tables)."""
    norm = str(asset_key).replace("\\", "/").lstrip("./")
    if relay_files is not None and norm in relay_files:
        return False
    if norm.startswith("00_raw/") or "/00_raw/" in norm:
        return True
    if bucket_name == "input_hashes":
        return True
    if bucket_name == "artifacts":
        # Relay bundles intentionally omit large aligned CSV tables while carrying reconciliation_bridge.json
        if norm.startswith("03_aligned/") and not norm.endswith("reconciliation_bridge.json"):
            return True
    return False


def evaluate_staleness(
    workspace: Path,
    current_ref_lock: dict[str, Any] | None = None,
    update_state: bool = True,
    return_ro_flag: bool = False,
    check_artifacts: bool = True,
    relay_mode: bool = False,
    not_in_relay_out: list[dict[str, Any]] | None = None,
) -> Any:
    """Detect spec, input/script/rule, version-lock, and post-compile/post-audit artifact drift.

    In relay mode (explicit `--relay-mode` or detected `_control/relay_manifest.json`), omitted raw inputs
    under `00_raw/` are recorded with `status: "not_in_relay"` instead of `UPSTREAM_ASSET_MISSING`, while
    every file present in the relay bundle is still strictly SHA-256 verified.
    """
    ws = workspace.resolve()
    spec_path = common.control_dir(ws) / "study_spec.yaml"
    spec = common.load_spec(ws)
    state = common.load_state(ws)

    relay_files = _load_relay_manifest_files(ws)
    effective_relay = relay_mode or (relay_files is not None)

    reasons: list[dict[str, Any]] = []
    not_in_relay: list[dict[str, Any]] = []

    # 1. Spec hash drift
    if state.get("spec_approved") and state.get("spec_sha256"):
        actual_spec_sha = common.sha256_file(spec_path)
        if actual_spec_sha != state["spec_sha256"]:
            reasons.append(
                {
                    "code": "SPEC_HASH_DRIFT",
                    "asset": "_control/study_spec.yaml",
                    "expected": state["spec_sha256"],
                    "actual": actual_spec_sha,
                }
            )

    # 2. Input / script / rule file hash drift
    for bucket_name in ("input_hashes", "script_hashes", "rule_hashes"):
        bucket = state.get(bucket_name) or {}
        if not isinstance(bucket, dict):
            continue
        for asset_key, expected_sha in bucket.items():
            p = _resolve_workspace_asset(ws, str(asset_key))
            if not p.exists():
                if effective_relay and _is_raw_or_unpacked_omitted_asset(str(asset_key), bucket_name, relay_files):
                    not_in_relay.append(
                        {
                            "bucket": bucket_name,
                            "asset": asset_key,
                            "status": "not_in_relay",
                        }
                    )
                else:
                    reasons.append(
                        {
                            "code": "UPSTREAM_ASSET_MISSING",
                            "bucket": bucket_name,
                            "asset": asset_key,
                            "expected": expected_sha,
                        }
                    )
            else:
                actual_sha = common.sha256_file(p)
                if actual_sha != expected_sha:
                    reasons.append(
                        {
                            "code": "UPSTREAM_HASH_DRIFT",
                            "bucket": bucket_name,
                            "asset": asset_key,
                            "expected": expected_sha,
                            "actual": actual_sha,
                        }
                    )

    # 3. External reference_version_lock drift
    frozen_lock = state.get("reference_version_lock") or {}
    if isinstance(frozen_lock, dict) and frozen_lock:
        frozen_norm = common.normalize_json_value(frozen_lock)
        raw_spec_lock = spec.get("reference_version_lock")
        spec_lock = common.normalize_json_value(raw_spec_lock) if isinstance(raw_spec_lock, dict) else {}
        curr_lock = common.normalize_json_value(current_ref_lock) if isinstance(current_ref_lock, dict) else None
        for k, expected_v in frozen_norm.items():
            if k in spec_lock and spec_lock[k] != expected_v:
                reasons.append(
                    {
                        "code": "REFERENCE_VERSION_LOCK_DRIFT",
                        "key": k,
                        "frozen": expected_v,
                        "current_in_spec": spec_lock[k],
                    }
                )
            if curr_lock and k in curr_lock and str(curr_lock[k]) != str(expected_v):
                reasons.append(
                    {
                        "code": "REFERENCE_VERSION_LOCK_DRIFT",
                        "key": k,
                        "frozen": expected_v,
                        "current_external": curr_lock[k],
                    }
                )
        if curr_lock:
            for k, new_v in curr_lock.items():
                if k not in frozen_norm:
                    reasons.append(
                        {
                            "code": "REFERENCE_VERSION_LOCK_UNFROZEN_KEY",
                            "key": k,
                            "current_external": new_v,
                        }
                    )

    # 4. P0-8: Registered artifacts & post-audit tamper detection (report.md, report.html, factsheet.json, aligned/*, bridge)
    if check_artifacts:
        artifacts = state.get("artifacts") or {}
        if isinstance(artifacts, dict):
            for art_key, art_val in artifacts.items():
                if not isinstance(art_val, dict):
                    continue
                art_path_raw = art_val.get("path")
                expected_sha = art_val.get("sha256")
                if not art_path_raw or not expected_sha:
                    continue
                p = _resolve_workspace_asset(ws, str(art_path_raw))
                if not p.exists():
                    if effective_relay and _is_raw_or_unpacked_omitted_asset(str(art_path_raw), "artifacts", relay_files):
                        not_in_relay.append(
                            {
                                "bucket": "artifacts",
                                "artifact": art_key,
                                "asset": str(art_path_raw),
                                "status": "not_in_relay",
                            }
                        )
                    else:
                        reasons.append(
                            {
                                "code": "ARTIFACT_MISSING",
                                "artifact": art_key,
                                "asset": str(art_path_raw),
                                "expected": expected_sha,
                            }
                        )
                else:
                    actual_sha = common.sha256_file(p)
                    if actual_sha != expected_sha:
                        reasons.append(
                            {
                                "code": "ARTIFACT_HASH_DRIFT",
                                "artifact": art_key,
                                "asset": str(art_path_raw),
                                "expected": expected_sha,
                                "actual": actual_sha,
                            }
                        )

        # Cross-check audit_report.json recorded report_sha256 & factsheet_sha256 against live files on disk
        audit_path = ws / "04_analysis" / "audit_report.json"
        if audit_path.exists():
            try:
                audit_data = json.loads(audit_path.read_text(encoding="utf-8"))
            except Exception:
                audit_data = None
            if isinstance(audit_data, dict):
                for sha_key, path_key, default_rel, err_code in (
                    ("report_sha256", "report_path", "05_delivery/report.md", "REPORT_MODIFIED_AFTER_AUDIT"),
                    ("factsheet_sha256", "factsheet_path", "04_analysis/factsheet.json", "FACTSHEET_MODIFIED_AFTER_AUDIT"),
                ):
                    rec_sha = audit_data.get(sha_key)
                    if not rec_sha:
                        continue
                    raw_target = audit_data.get(path_key) or default_rel
                    target_p = _resolve_workspace_asset(ws, str(raw_target))
                    if not target_p.exists():
                        fallback_p = ws / default_rel
                        if fallback_p.exists():
                            target_p = fallback_p
                    if not target_p.exists():
                        reasons.append(
                            {
                                "code": "AUDITED_ASSET_MISSING",
                                "asset": str(raw_target),
                                "expected": rec_sha,
                            }
                        )
                    else:
                        live_sha = common.sha256_file(target_p)
                        if live_sha != rec_sha:
                            reasons.append(
                                {
                                    "code": err_code,
                                    "asset": common.rel_path_or_str(target_p, ws),
                                    "expected": rec_sha,
                                    "actual": live_sha,
                                }
                            )

    if not_in_relay_out is not None:
        not_in_relay_out.extend(not_in_relay)

    is_stale = len(reasons) > 0
    read_only_fallback = not update_state
    if update_state:
        state["stale"] = is_stale
        state["stale_reasons"] = reasons
        if is_stale:
            artifacts = state.get("artifacts") or {}
            if isinstance(artifacts, dict):
                for art_val in artifacts.values():
                    if isinstance(art_val, dict):
                        art_val["status"] = "STALE"
            audit_path = ws / "04_analysis" / "audit_report.json"
            if audit_path.exists():
                try:
                    audit_data = json.loads(audit_path.read_text(encoding="utf-8"))
                    if isinstance(audit_data, dict):
                        audit_data["stale"] = True
                        audit_data["stale_reasons"] = reasons
                        audit_data["passed"] = False
                        audit_path.write_text(json.dumps(audit_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                except OSError as exc:
                    if _is_readonly_os_error(exc):
                        read_only_fallback = True
                except Exception:
                    pass
        try:
            common.save_state(ws, state)
        except OSError as exc:
            if _is_readonly_os_error(exc):
                read_only_fallback = True
            else:
                raise

    if return_ro_flag:
        return is_stale, reasons, read_only_fallback
    return is_stale, reasons


def action_check_stale(
    workspace: Path,
    ref_lock_args: list[str] | None = None,
    read_only: bool = False,
    relay_mode: bool = False,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    effective_relay = relay_mode or (common.control_dir(ws) / constants.RELAY_MANIFEST_NAME).exists()
    current_lock = _parse_kv_or_json(ref_lock_args) if ref_lock_args else None
    not_in_relay: list[dict[str, Any]] = []
    is_stale, reasons, ro_fallback = evaluate_staleness(
        ws,
        current_ref_lock=current_lock,
        update_state=not read_only,
        return_ro_flag=True,
        relay_mode=effective_relay,
        not_in_relay_out=not_in_relay,
    )
    res: dict[str, Any] = {
        "ok": not is_stale,
        "action": "check_stale",
        "stale": is_stale,
        "relay_mode": effective_relay,
        "reason_count": len(reasons),
        "reasons": reasons,
    }
    if not_in_relay:
        res["not_in_relay"] = not_in_relay
    if is_stale:
        res["next_step"] = (
            "Upstream assets, spec, version lock, or compiled artifacts drifted. "
            "Re-run upstream computation/compile_report.py and re-verify via verify_factsheet_v2.py."
        )
    if ro_fallback:
        res["read_only_fallback"] = True
    return res, (1 if is_stale else 0)


def action_check_gates(
    workspace: Path,
    data_source: str | None = None,
    gates_input_path: Path | None = None,
    only: list[str] | None = None,
    read_only: bool = False,
    require_approved: bool = False,
) -> tuple[dict[str, Any], int]:
    return gates_engine.run_declarative_gates(
        workspace=workspace,
        data_source=data_source,
        gates_input_path=gates_input_path,
        only=only,
        read_only=read_only,
        require_approved=require_approved,
    )


def render_summary(action: str, result: dict[str, Any]) -> str:
    status = "OK" if result.get("ok") else "FAIL"
    if action == "approve":
        if result.get("ok"):
            return f"[APPROVE OK] spec_sha256={result.get('spec_sha256', '')[:12]} approver={result.get('approver')}"
        return f"[APPROVE FAIL] {result.get('code')}: {result.get('error')}\n  next_step: {result.get('next_step', '')}"
    if action == "record_acquisition":
        if result.get("ok"):
            e = result.get("entry") or {}
            return f"[ACQUISITION OK] source_id={e.get('source_id')} path={e.get('path')} url={e.get('url')}"
        return f"[ACQUISITION FAIL] {result.get('code')}: {result.get('violations')}\n  next_step: {result.get('next_step', '')}"
    if action == "check_stale":
        lines = [f"[CHECK_STALE {status}] stale={result.get('stale')} reasons={result.get('reason_count')}"]
        for r in (result.get("reasons") or [])[:5]:
            lines.append(f"  - {r.get('code')}: {r.get('asset') or r.get('key')}")
        if result.get("next_step"):
            lines.append(f"  next_step: {result['next_step']}")
        return "\n".join(lines)
    # check_gates
    lines = [
        f"[CHECK_GATES {status}] executed={result.get('executed_gate_count')} "
        f"skipped={len(result.get('skipped_gates') or [])} violations={result.get('violation_count')} "
        f"triggers={result.get('triggers') or []}"
    ]
    for w in result.get("warnings") or []:
        lines.append(f"  [WARN] {w}")
    for v in (result.get("violations") or [])[:6]:
        lines.append(f"  [FAIL] {v.get('gate')}/{v.get('code')}: {v.get('message', '')}")
    if result.get("next_step"):
        lines.append(f"  next_step: {result['next_step']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="State machine controller & 8 declarative gate primitives (L0 Pure Stdlib)."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory")
    p.add_argument(
        "--action",
        choices=("approve", "check_gates", "check_stale", "record_acquisition"),
        required=True,
        help="Action to perform",
    )
    p.add_argument("--statement", default="", help="[approve] Substantive human approval statement")
    p.add_argument("--approver", default="human", help="[approve] Approver identity (default: human)")
    p.add_argument(
        "--ref-lock",
        action="append",
        default=None,
        help="[approve|check_stale] Reference version lock JSON/file/key=value (repeatable)",
    )
    p.add_argument("--source-id", default="", help="[record_acquisition] Unique acquired source ID")
    p.add_argument("--category", default=None, help="[record_acquisition] Scope category tag")
    p.add_argument("--path", default=None, help="[record_acquisition] Local acquired file path")
    p.add_argument("--url", default=None, help="[record_acquisition] Source HTTP/HTTPS URL")
    p.add_argument("--note", default="", help="[record_acquisition] Acquisition provenance note")
    p.add_argument(
        "--current-ref-lock",
        action="append",
        default=None,
        help="[check_stale] Current external reference versions to compare against frozen lock",
    )
    p.add_argument("--data", default=None, help="[check_gates] Optional CSV/JSON path or sqlite://table")
    p.add_argument("--gates-input", default=None, help="[check_gates] Optional declarative gates JSON/YAML file")
    p.add_argument(
        "--only",
        default=None,
        help=f"[check_gates] Comma-separated subset of gates from: {', '.join(ALL_GATE_NAMES)}",
    )
    p.add_argument(
        "--read-only",
        action="store_true",
        help="[check_stale|check_gates] Run without writing back to state.json/audit_report.json (for read-only sandboxes)",
    )
    p.add_argument(
        "--relay-mode",
        action="store_true",
        help="[check_stale] Treat omitted 00_raw/* inputs in unpacked relay bundles as not_in_relay while strictly verifying all present artifacts (auto-enabled when _control/relay_manifest.json exists)",
    )
    p.add_argument(
        "--require-approved",
        action="store_true",
        help="[check_gates] Fail with exit 1 if study_spec.yaml has not been approved yet",
    )
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ws = Path(args.workspace)
    try:
        if args.action == "approve":
            result, code = action_approve(
                workspace=ws,
                statement=args.statement,
                approver=args.approver,
                ref_lock_overrides=args.ref_lock,
            )
        elif args.action == "record_acquisition":
            if not args.source_id.strip():
                raise ValueError("--source-id is required for --action record_acquisition")
            result, code = action_record_acquisition(
                workspace=ws,
                source_id=args.source_id.strip(),
                category=args.category,
                file_path=args.path,
                url=args.url,
                note=args.note,
            )
        elif args.action == "check_stale":
            locks = (args.current_ref_lock or []) + (args.ref_lock or [])
            result, code = action_check_stale(
                workspace=ws,
                ref_lock_args=locks or None,
                read_only=args.read_only,
                relay_mode=args.relay_mode,
            )
        else:
            only_list = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
            result, code = action_check_gates(
                workspace=ws,
                data_source=args.data,
                gates_input_path=Path(args.gates_input) if args.gates_input else None,
                only=only_list,
                read_only=args.read_only,
                require_approved=args.require_approved,
            )
    except Exception as exc:
        err = common.format_error_payload(
            str(exc),
            next_step="Verify --workspace is initialized and all CLI arguments match `--help`.",
            action=args.action,
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    if args.summary:
        print(render_summary(args.action, result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
