#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
State Machine & 8 Declarative Gate Primitives Engine (state_and_gates.py) — L0 Pure Python Stdlib.

Zero domain filename hardcoding: every check executes declaratively from
`_control/study_spec.yaml`, `_control/state.json`, optional `--gates-input`, and optional `--data`.

Actions:
  - approve:            Rejects rubber-stamp phrases, freezes spec_sha256, statement, and reference_version_lock
  - record_acquisition: Validates new material inside acquisition_scope whitelist without breaking spec_sha256
  - check_stale:        Rehashes spec/inputs/scripts/rules & checks reference_version_lock drift; marks STALE + exit 1
  - check_gates:        Executes the 8 declarative gate primitives (including cross_period_jump_guard >3x,
                        implied_denominator_reconciler >5% -> TRIGGER_T2_REQUIRED, weakest_evidence_cap,
                        hard_rule_before_opt_guard with BOM DFS, PII leak scan, low_n_guard); any blocker -> exit 1
"""
from __future__ import annotations

import argparse
import datetime as dt
import errno
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402

# PII detection patterns (strict, zero external deps)
_CN_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_CN_ID_RE = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])")

_LOW_N_LT15_FORBIDDEN = frozenset(
    {
        "split_sample",
        "split-sample",
        "permutation_test",
        "permutation",
        "dowhy",
        "high_dim_sca",
        "sca_high_dim",
        "causal_inference",
        "propensity_score",
        "psm",
        "did_asymptotic",
    }
)

_LOW_N_15_29_FORBIDDEN = frozenset(
    {
        "split_sample",
        "split-sample",
        "dowhy",
        "asymptotic_causal",
        "causal_inference",
    }
)


def _normalize_json_value(obj: Any) -> Any:
    """Recursively convert date/datetime scalars (e.g. from PyYAML safe_load) to ISO strings."""
    if isinstance(obj, (dt.datetime, dt.date)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _normalize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize_json_value(v) for v in obj]
    return obj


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
            {
                "ok": False,
                "action": "approve",
                "code": "RUBBER_STAMP_APPROVAL_REJECTED",
                "error": (
                    f"Approval statement {statement!r} rejected as non-substantive rubber-stamp filler. "
                    "Provide a concrete substantive confirmation naming scope/metrics/criteria."
                ),
            },
            1,
        )

    merged_ref_lock: dict[str, Any] = {}
    if isinstance(spec.get("reference_version_lock"), dict):
        merged_ref_lock.update(_normalize_json_value(spec["reference_version_lock"]))
    overrides = _normalize_json_value(_parse_kv_or_json(ref_lock_overrides))
    if overrides:
        merged_ref_lock.update(overrides)
        spec["reference_version_lock"] = merged_ref_lock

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

    # Append verbatim record to abandoned_and_decisions.md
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
            {
                "ok": False,
                "action": "record_acquisition",
                "code": "ACQUISITION_SCOPE_NOT_DEFINED",
                "error": "study_spec.yaml has no acquisition_scope whitelist defined.",
            },
            1,
        )

    # Normalize acquisition_scope (dict or list of allowed category strings)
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
            {
                "ok": False,
                "action": "record_acquisition",
                "code": "INVALID_ACQUISITION_SCOPE",
                "error": f"Invalid acquisition_scope type: {type(scope).__name__}",
            },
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
            try:
                rel_key = str(p.relative_to(ws)).replace("\\", "/")
            except ValueError:
                rel_key = str(p)
            if allowed_prefixes:
                if not any(rel_key.startswith(pref.rstrip("/") + "/") or rel_key == pref for pref in allowed_prefixes):
                    violations.append(
                        f"File path {rel_key!r} outside acquisition_scope.allowed_path_prefixes={allowed_prefixes}"
                    )
            file_sha = common.sha256_file(p)

    if violations:
        return (
            {
                "ok": False,
                "action": "record_acquisition",
                "code": "ACQUISITION_OUT_OF_SCOPE",
                "source_id": source_id,
                "violations": violations,
            },
            1,
        )

    # Record acquisition in state.json ONLY — study_spec.yaml and spec_sha256 stay untouched!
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
# Action 3: check_stale
# ---------------------------------------------------------------------------


def _is_readonly_os_error(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (
        errno.EACCES,
        errno.EPERM,
        errno.EROFS,
    )


def evaluate_staleness(
    workspace: Path,
    current_ref_lock: dict[str, Any] | None = None,
    update_state: bool = True,
    return_ro_flag: bool = False,
) -> Any:
    """Return (is_stale, reasons) [or (is_stale, reasons, read_only_fallback) if return_ro_flag=True].

    Optionally marks state.json & audit_report.json as STALE; degrades cleanly under read-only sandboxes.
    """
    ws = workspace.resolve()
    spec_path = common.control_dir(ws) / "study_spec.yaml"
    spec = common.load_spec(ws)
    state = common.load_state(ws)

    reasons: list[dict[str, Any]] = []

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
            p = Path(asset_key)
            if not p.is_absolute():
                p = ws / p
            if not p.exists():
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
        frozen_norm = _normalize_json_value(frozen_lock)
        raw_spec_lock = spec.get("reference_version_lock")
        spec_lock = _normalize_json_value(raw_spec_lock) if isinstance(raw_spec_lock, dict) else {}
        curr_lock = _normalize_json_value(current_ref_lock) if isinstance(current_ref_lock, dict) else None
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

    is_stale = len(reasons) > 0
    read_only_fallback = not update_state
    if update_state:
        state["stale"] = is_stale
        state["stale_reasons"] = reasons
        if is_stale:
            artifacts = state.get("artifacts") or {}
            if isinstance(artifacts, dict):
                for art_key, art_val in artifacts.items():
                    if isinstance(art_val, dict):
                        art_val["status"] = "STALE"
            # Mark existing audit_report.json as STALE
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
) -> tuple[dict[str, Any], int]:
    current_lock = _parse_kv_or_json(ref_lock_args) if ref_lock_args else None
    is_stale, reasons, ro_fallback = evaluate_staleness(
        workspace,
        current_ref_lock=current_lock,
        update_state=not read_only,
        return_ro_flag=True,
    )
    res: dict[str, Any] = {
        "ok": not is_stale,
        "action": "check_stale",
        "stale": is_stale,
        "reason_count": len(reasons),
        "reasons": reasons,
    }
    if ro_fallback:
        res["read_only_fallback"] = True
    return res, (1 if is_stale else 0)


# ---------------------------------------------------------------------------
# Action 4: check_gates (8 Declarative Gate Primitives)
# ---------------------------------------------------------------------------


def _eval_cmp(lhs: Any, op: str, rhs: Any) -> bool:
    op_clean = op.strip().lower()
    if op_clean == "==":
        return lhs == rhs or str(lhs).strip().lower() == str(rhs).strip().lower()
    if op_clean == "!=":
        return not _eval_cmp(lhs, "==", rhs)
    if op_clean == "in":
        return lhs in (rhs if isinstance(rhs, (list, tuple, set)) else [rhs])
    if op_clean == "not_in":
        return not _eval_cmp(lhs, "in", rhs)
    # Numeric comparison via Decimal
    d_lhs = common.to_decimal(lhs)
    d_rhs = common.to_decimal(rhs)
    if op_clean == "<=":
        return d_lhs <= d_rhs
    if op_clean == "<":
        return d_lhs < d_rhs
    if op_clean == ">=":
        return d_lhs >= d_rhs
    if op_clean == ">":
        return d_lhs > d_rhs
    raise ValueError(f"Unsupported hard-rule operator: {op!r}")


def _bom_dfs_rollup(root_id: str, bom_edges: list[dict[str, Any]]) -> dict[str, Decimal]:
    """Pure-dict DFS BOM rollup: returns {substance_or_leaf: max_effective_pct} for root_id."""
    adj: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in bom_edges:
        parent = str(edge.get("parent", "")).strip()
        if parent:
            adj[parent].append(edge)

    results: dict[str, Decimal] = {}
    visiting: set[str] = set()

    def _dfs(node: str, mult: Decimal) -> None:
        if node in visiting:
            raise ValueError(f"Cycle detected in BOM graph at node {node!r}")
        visiting.add(node)
        for edge in adj.get(node, []):
            child = str(edge.get("child", "")).strip()
            weight = common.to_decimal(edge.get("weight_share", 1))
            if edge.get("substance") is not None and edge.get("concentration_pct") is not None:
                sub = str(edge["substance"]).strip()
                conc = common.to_decimal(edge["concentration_pct"])
                # Under REACH Article 33 ("Once an Article, Always an Article"), track max article concentration
                # AND weighted concentration if requested; default uses article-level max (conservative!)
                eff = conc if edge.get("article_level", True) else (conc * mult * weight)
                if sub not in results or eff > results[sub]:
                    results[sub] = eff
            if child:
                _dfs(child, mult * weight)
        visiting.remove(node)

    _dfs(root_id, Decimal("1"))
    return results


def _gate_schema_and_pk(data_cols: list[str], data_rows: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    req_cols = cfg.get("required_columns") or []
    pk_cols = cfg.get("pk_columns") or []
    if isinstance(pk_cols, str):
        pk_cols = [c.strip() for c in pk_cols.split(",") if c.strip()]

    if req_cols and data_cols:
        missing = [c for c in req_cols if c not in data_cols]
        if missing:
            violations.append({"code": "MISSING_REQUIRED_COLUMNS", "missing": missing})
    elif req_cols and not data_cols:
        violations.append({"code": "NO_DATA_FOR_SCHEMA_CHECK", "required_columns": req_cols})

    if pk_cols and data_rows:
        missing_pk = [c for c in pk_cols if c not in data_cols]
        if missing_pk:
            violations.append({"code": "MISSING_PK_COLUMNS", "missing": missing_pk})
        else:
            seen: Counter[tuple[str, ...]] = Counter()
            null_rows = 0
            for r in data_rows:
                vals = [str(r.get(c, "") or "").strip() for c in pk_cols]
                if any(v == "" for v in vals):
                    null_rows += 1
                seen[tuple(vals)] += 1
            dups = {str(k): v for k, v in seen.items() if v > 1}
            if null_rows > 0:
                violations.append({"code": "PK_NULL_VALUES", "count": null_rows})
            if dups:
                violations.append(
                    {"code": "PK_DUPLICATE_VALUES", "count": len(dups), "samples": dict(list(dups.items())[:10])}
                )

    return {"passed": len(violations) == 0, "violations": violations}


def _gate_missing_semantics(data_cols: list[str], data_rows: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    na_tokens = {"na", "n/a", "null", "none", "nan", "-", "--", "未知", "暂无", "未披露", "not_found", "explicitly_absent"}

    # Check declarative flags (e.g., capability matrix conflating not_found with 0)
    for item in cfg.get("missing_checks") or []:
        if not isinstance(item, dict):
            continue
        if item.get("not_found_filled_as_zero") is True:
            violations.append(
                {
                    "code": "NOT_FOUND_CONFLATED_WITH_ZERO",
                    "field": item.get("field"),
                    "message": "not_found / missing disclosure must never be imputed as numeric 0",
                }
            )
        max_rate = item.get("max_null_rate")
        obs_rate = item.get("observed_null_rate")
        if max_rate is not None and obs_rate is not None and float(obs_rate) > float(max_rate):
            violations.append(
                {
                    "code": "NULL_RATE_EXCEEDED",
                    "field": item.get("field"),
                    "observed": obs_rate,
                    "max_allowed": max_rate,
                }
            )

    # Check tabular data if supplied + max_null_rate configured
    max_null_rate = cfg.get("max_null_rate")
    check_cols = cfg.get("missing_check_columns") or data_cols
    if data_rows and check_cols:
        total = len(data_rows)
        for col in check_cols:
            if col not in data_cols:
                continue
            nulls = 0
            for r in data_rows:
                s = str(r.get(col, "") or "").strip()
                if s == "" or s.lower() in na_tokens:
                    nulls += 1
            rate = nulls / total
            if max_null_rate is not None and rate > float(max_null_rate):
                violations.append(
                    {
                        "code": "COLUMN_NULL_RATE_EXCEEDED",
                        "column": col,
                        "null_rate": round(rate, 4),
                        "max_null_rate": max_null_rate,
                    }
                )

    return {"passed": len(violations) == 0, "violations": violations}


def _gate_denominator_and_coverage(cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    triggers: list[str] = []

    min_cov = float(cfg.get("min_coverage", 0.85))
    jump_threshold = common.to_decimal(cfg.get("cross_period_jump_threshold", "3.0"))
    denom_tol = common.to_decimal(cfg.get("implied_denominator_tolerance", "0.05"))

    # 1. Coverage & CRn/HHI guard
    for cov in cfg.get("coverage_checks") or []:
        if not isinstance(cov, dict):
            continue
        ratio = float(cov.get("coverage_ratio", 1.0))
        req_min = float(cov.get("min_coverage", min_cov))
        claims_conc = bool(cov.get("claims_crn_or_hhi", False))
        if ratio < req_min:
            if claims_conc:
                violations.append(
                    {
                        "code": "INSUFFICIENT_COVERAGE_FOR_CRN_HHI",
                        "metric": cov.get("metric"),
                        "coverage_ratio": ratio,
                        "min_coverage": req_min,
                        "message": "Coverage below threshold: forbidden to claim market-wide CRn/HHI",
                    }
                )
            elif cov.get("blocker", True):
                violations.append(
                    {
                        "code": "COVERAGE_BELOW_THRESHOLD",
                        "metric": cov.get("metric"),
                        "coverage_ratio": ratio,
                        "min_coverage": req_min,
                    }
                )

    # 2. Non-positive denominator ratio guard
    for ratio_chk in cfg.get("ratio_checks") or []:
        if not isinstance(ratio_chk, dict):
            continue
        denom = common.to_decimal(ratio_chk.get("denominator", 1))
        if denom <= 0:
            violations.append(
                {
                    "code": "NON_POSITIVE_DENOMINATOR",
                    "metric": ratio_chk.get("metric"),
                    "denominator": str(denom),
                    "message": "Denominator <= 0: forbidden to compute percentage/ratio",
                }
            )

    # 3. cross_period_jump_guard (>3x blocks CAGR / trend extrapolation)
    for series in cfg.get("period_series") or []:
        if not isinstance(series, dict):
            continue
        metric_name = str(series.get("metric", "unnamed_metric"))
        periods = series.get("periods") or []
        threshold = common.to_decimal(series.get("jump_threshold", jump_threshold))
        boundary_doc = bool(series.get("boundary_change_documented", False))
        dual_restated = bool(series.get("dual_restated_series", False))
        attempts_cagr = bool(series.get("attempts_cagr", True))

        for i in range(1, len(periods)):
            p_prev = periods[i - 1]
            p_curr = periods[i]
            v_prev = common.to_decimal(p_prev.get("value", 0))
            v_curr = common.to_decimal(p_curr.get("value", 0))
            if v_prev <= 0 or v_curr <= 0:
                continue
            ratio = max(v_prev, v_curr) / min(v_prev, v_curr)
            if ratio > threshold:
                if attempts_cagr or not (boundary_doc and dual_restated):
                    violations.append(
                        {
                            "code": "CROSS_PERIOD_JUMP_BLOCKER",
                            "metric": metric_name,
                            "from_period": p_prev.get("period"),
                            "to_period": p_curr.get("period"),
                            "from_value": str(v_prev),
                            "to_value": str(v_curr),
                            "jump_ratio": str(round(ratio, 4)),
                            "threshold": str(threshold),
                            "message": (
                                f"Cross-period jump {round(ratio, 2)}x > {threshold}x detected on {metric_name}: "
                                "CAGR/trend extrapolation blocked until boundary change is documented with restated dual series."
                            ),
                        }
                    )

    # 4. implied_denominator_reconciler (>5% deviation -> TRIGGER_T2_REQUIRED regardless of 99% confidence!)
    for chk in cfg.get("intensity_checks") or []:
        if not isinstance(chk, dict):
            continue
        entity = str(chk.get("entity", "unnamed"))
        metric_name = str(chk.get("metric", "intensity"))
        total_v = common.to_decimal(chk["total_amount"])
        intensity_v = common.to_decimal(chk["intensity"])
        ref_denom = common.to_decimal(chk["ref_denominator"])
        tol = common.to_decimal(chk.get("tolerance", denom_tol))
        reconciled = bool(chk.get("dual_denominator_reconciled", False))
        reported_conf = chk.get("confidence")

        if intensity_v == 0 or ref_denom == 0:
            violations.append(
                {
                    "code": "IMPLIED_DENOMINATOR_ZERO_DIVISOR",
                    "entity": entity,
                    "metric": metric_name,
                }
            )
            continue

        implied_denom = total_v / intensity_v
        rel_diff = abs(implied_denom - ref_denom) / abs(ref_denom)
        if rel_diff > tol and not reconciled:
            triggers.append("TRIGGER_T2_REQUIRED")
            violations.append(
                {
                    "code": "IMPLIED_DENOMINATOR_MISMATCH",
                    "trigger": "TRIGGER_T2_REQUIRED",
                    "entity": entity,
                    "metric": metric_name,
                    "reported_confidence": reported_conf,
                    "implied_denominator": str(round(implied_denom, 4)),
                    "ref_denominator": str(ref_denom),
                    "relative_deviation": str(round(rel_diff, 4)),
                    "tolerance": str(tol),
                    "message": (
                        f"Implied denominator ({round(implied_denom, 2)}) deviates from reference denominator "
                        f"({ref_denom}) by {round(rel_diff * 100, 2)}% > {round(tol * 100, 2)}%: "
                        "TRIGGER_T2_REQUIRED (overrides high confidence score)."
                    ),
                }
            )

    return {"passed": len(violations) == 0, "triggers": sorted(set(triggers)), "violations": violations}


def _gate_weakest_evidence_cap(cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    for claim in cfg.get("claims") or []:
        if not isinstance(claim, dict):
            continue
        cid = str(claim.get("id", "unnamed_claim"))
        status = str(claim.get("conclusion_status", "undetermined")).strip().lower()
        grades = claim.get("evidence_grades") or []
        if isinstance(grades, str):
            grades = [grades]
        w = common.weakest_grade(grades)
        if status == "holds" and not common.can_claim_holds(w):
            violations.append(
                {
                    "code": "WEAKEST_EVIDENCE_VIOLATION",
                    "claim_id": cid,
                    "conclusion_status": status,
                    "weakest_grade": w,
                    "message": f"Claim {cid!r} has weakest evidence grade {w!r} (< B): forbidden to mark 'holds'",
                }
            )
        op_lvl = claim.get("operating_level")
        if op_lvl:
            lvl_key = str(op_lvl).strip().upper()
            min_g = common.OPERATING_LEVEL_MIN_EVIDENCE.get(lvl_key)
            if min_g is None:
                violations.append({"code": "INVALID_OPERATING_LEVEL", "claim_id": cid, "operating_level": op_lvl})
            elif common.EVIDENCE_RANK[w] < common.EVIDENCE_RANK[min_g]:
                violations.append(
                    {
                        "code": "OPERATING_LEVEL_EVIDENCE_INSUFFICIENT",
                        "claim_id": cid,
                        "operating_level": lvl_key,
                        "weakest_grade": w,
                        "required_min_grade": min_g,
                    }
                )
    return {"passed": len(violations) == 0, "violations": violations}


def _gate_hard_rule_before_opt(cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    hard_rules = cfg.get("hard_rules") or []
    candidates = cfg.get("candidates") or []
    bom_edges = cfg.get("bom_edges") or []
    ranked_ids = set(str(x) for x in (cfg.get("ranked_or_selected_candidates") or cfg.get("selected_candidates") or []))
    fail_on_veto = bool(cfg.get("fail_on_veto", True))

    vetoed: list[dict[str, Any]] = []

    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        cid = str(cand.get("id", "unnamed"))
        attrs = dict(cand)
        # Optional BOM DFS penetration rollup
        if bom_edges:
            bom_substances = _bom_dfs_rollup(cid, bom_edges)
            for sub, conc in bom_substances.items():
                attrs[f"bom.{sub}"] = conc
                if sub not in attrs:
                    attrs[sub] = conc

        for rule in hard_rules:
            if not isinstance(rule, dict):
                continue
            rid = str(rule.get("id", "unnamed_rule"))
            rule_failed = False

            if "all_conditions" in rule:
                conds = rule["all_conditions"] or []
                all_matched = True
                for c in conds:
                    fld = str(c["field"])
                    if fld not in attrs:
                        all_matched = False
                        break
                    if not _eval_cmp(attrs[fld], str(c.get("op", "==")), c.get("threshold")):
                        all_matched = False
                        break
                if bool(rule.get("forbidden", True)):
                    rule_failed = all_matched
                else:
                    rule_failed = not all_matched
            elif "field" in rule:
                fld = str(rule["field"])
                if fld not in attrs:
                    if rule.get("missing_fails", True):
                        rule_failed = True
                else:
                    ok = _eval_cmp(attrs[fld], str(rule.get("op", "==")), rule.get("threshold"))
                    rule_failed = not ok

            if rule_failed:
                veto_rec = {
                    "candidate_id": cid,
                    "rule_id": rid,
                    "reason": rule.get("description") or f"Failed hard rule {rid}",
                }
                vetoed.append(veto_rec)
                if cid in ranked_ids:
                    violations.append(
                        {
                            "code": "HARD_RULE_BYPASSED_INTO_OPTIMIZATION",
                            **veto_rec,
                            "message": (
                                f"Candidate {cid!r} failed binary hard rule {rid!r} but entered weighted ranking/selection!"
                            ),
                        }
                    )
                elif fail_on_veto:
                    violations.append({"code": "HARD_RULE_VETO", **veto_rec})

    return {"passed": len(violations) == 0, "vetoed_candidates": vetoed, "violations": violations}


def _scan_text_for_pii(text: str, source_tag: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for kind, pat in (("cn_mobile", _CN_MOBILE_RE), ("cn_id_card", _CN_ID_RE), ("email", _EMAIL_RE)):
        for m in pat.finditer(text):
            tok = m.group(0)
            masked = tok[:3] + "***" + tok[-2:] if len(tok) > 6 else "***"
            hits.append({"code": "PII_LEAK_DETECTED", "pii_type": kind, "source": source_tag, "masked_sample": masked})
    return hits


def _gate_sample_audit_and_pii(
    workspace: Path,
    state: dict[str, Any],
    data_rows: list[dict[str, Any]],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []

    # 1. Scan data rows for unmasked PII
    for idx, r in enumerate(data_rows, start=1):
        for col, val in r.items():
            if val is None:
                continue
            s = str(val)
            if len(s) >= 5:
                hits = _scan_text_for_pii(s, f"data:row{idx}:{col}")
                violations.extend(hits)
                if len(violations) >= 50:
                    break
        if len(violations) >= 50:
            break

    # 2. Scan explicit texts from cfg
    for idx, txt in enumerate(cfg.get("texts") or [], start=1):
        violations.extend(_scan_text_for_pii(str(txt), f"gates_input:texts[{idx}]"))

    # 3. Scan 05_delivery/report.md if present (unless disabled)
    if cfg.get("scan_report_pii", True):
        rep_path = workspace / "05_delivery" / "report.md"
        if rep_path.exists():
            violations.extend(_scan_text_for_pii(rep_path.read_text(encoding="utf-8"), "05_delivery/report.md"))

    # 4. Sample audit truthfulness check
    audit_mode = state.get("audit_mode", "unverified")
    if cfg.get("claims_human_audit") is True and audit_mode != "human_verified":
        violations.append(
            {
                "code": "PSEUDO_HUMAN_AUDIT_CLAIM",
                "audit_mode": audit_mode,
                "message": f"Cannot claim human semantic audit when state.audit_mode={audit_mode!r}",
            }
        )

    return {"passed": len(violations) == 0, "audit_mode": audit_mode, "violations": violations[:50]}


def _gate_low_n(state: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    n_eff = cfg.get("n_eff")
    if n_eff is None:
        n_eff = state.get("n_eff")
    methods = cfg.get("requested_methods") or cfg.get("methods") or []
    if isinstance(methods, str):
        methods = [methods]

    if n_eff is not None:
        n_val = int(n_eff)
        for m in methods:
            m_norm = str(m).strip().lower()
            if n_val < 15 and m_norm in _LOW_N_LT15_FORBIDDEN:
                violations.append(
                    {
                        "code": "LOW_N_ILLEGAL_METHOD",
                        "n_eff": n_val,
                        "method": m,
                        "message": (
                            f"N_eff={n_val} < 15 (Low-N M-Audit tier): method {m!r} is code-disabled; "
                            "use accounting/definition bridge + non_causal_descriptive label."
                        ),
                    }
                )
            elif 15 <= n_val < 30 and m_norm in _LOW_N_15_29_FORBIDDEN:
                violations.append(
                    {
                        "code": "LOW_N_ILLEGAL_METHOD",
                        "n_eff": n_val,
                        "method": m,
                        "message": f"N_eff={n_val} in [15, 29] (Non-Parametric tier): method {m!r} is disabled.",
                    }
                )
    return {"passed": len(violations) == 0, "n_eff": n_eff, "violations": violations}


def _gate_conservation_and_freshness(workspace: Path, state: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    if state.get("stale") is True:
        violations.append(
            {
                "code": "STALE_WORKSPACE_STATE",
                "stale_reasons": state.get("stale_reasons", []),
            }
        )
    track = str(state.get("track", "A")).upper()
    if track != "B" and cfg.get("require_conservation_bridge", False):
        cb = (state.get("gate_results") or {}).get("conservation_bridge")
        if not cb or not cb.get("passed"):
            violations.append(
                {
                    "code": "CONSERVATION_BRIDGE_NOT_PASSED",
                    "message": "Track A study requires conservation_bridge.py to pass before advancing.",
                }
            )
    return {"passed": len(violations) == 0, "track": track, "violations": violations}


ALL_GATE_NAMES = (
    "schema_and_pk_guard",
    "missing_semantics_guard",
    "denominator_and_coverage_guard",
    "weakest_evidence_cap",
    "hard_rule_before_opt_guard",
    "sample_audit_and_pii_guard",
    "low_n_guard",
    "conservation_and_freshness_guard",
)


def action_check_gates(
    workspace: Path,
    data_source: str | None = None,
    gates_input_path: Path | None = None,
    only: list[str] | None = None,
    read_only: bool = False,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    spec = common.load_spec(ws)
    state = common.load_state(ws)

    # Merge declarative gate config: study_spec.yaml -> gates_input overrides
    cfg: dict[str, Any] = {}
    if isinstance(spec.get("gates"), dict):
        cfg.update(spec["gates"])
    for top_key in ("hard_rules", "claims", "period_series", "intensity_checks", "methods"):
        if top_key in spec and spec[top_key]:
            cfg[top_key] = spec[top_key]

    if gates_input_path is not None:
        loaded = _normalize_json_value(common.load_structured_file(gates_input_path))
        if not isinstance(loaded, dict):
            raise ValueError(f"--gates-input must be a JSON/YAML object: {gates_input_path}")
        cfg.update(loaded)

    data_cols: list[str] = []
    data_rows: list[dict[str, Any]] = []
    if data_source:
        data_cols, data_rows = common.load_rows(data_source, workspace=ws)
    elif isinstance(cfg.get("records"), list) and cfg["records"]:
        data_rows = [dict(r) for r in cfg["records"] if isinstance(r, dict)]
        data_cols = list(dict.fromkeys(k for r in data_rows for k in r.keys()))

    selected_gates = only if only else list(ALL_GATE_NAMES)
    unknown = [g for g in selected_gates if g not in ALL_GATE_NAMES]
    if unknown:
        raise ValueError(f"Unknown gate name(s): {unknown}. Allowed: {ALL_GATE_NAMES}")

    runners = {
        "schema_and_pk_guard": lambda: _gate_schema_and_pk(data_cols, data_rows, cfg),
        "missing_semantics_guard": lambda: _gate_missing_semantics(data_cols, data_rows, cfg),
        "denominator_and_coverage_guard": lambda: _gate_denominator_and_coverage(cfg),
        "weakest_evidence_cap": lambda: _gate_weakest_evidence_cap(cfg),
        "hard_rule_before_opt_guard": lambda: _gate_hard_rule_before_opt(cfg),
        "sample_audit_and_pii_guard": lambda: _gate_sample_audit_and_pii(ws, state, data_rows, cfg),
        "low_n_guard": lambda: _gate_low_n(state, cfg),
        "conservation_and_freshness_guard": lambda: _gate_conservation_and_freshness(ws, state, cfg),
    }

    gate_results: dict[str, Any] = {}
    all_violations: list[dict[str, Any]] = []
    all_triggers: list[str] = []

    for g_name in selected_gates:
        res = runners[g_name]()
        gate_results[g_name] = res
        for v in res.get("violations", []):
            all_violations.append({"gate": g_name, **v})
        for t in res.get("triggers", []):
            if t not in all_triggers:
                all_triggers.append(t)

    passed = len(all_violations) == 0
    state.setdefault("gate_results", {})["declarative_gates"] = {
        "passed": passed,
        "checked_at": common.utc_now_iso(),
        "gates_run": selected_gates,
        "violation_count": len(all_violations),
        "triggers": all_triggers,
    }
    ro_fallback = read_only
    if not read_only:
        try:
            common.save_state(ws, state)
        except OSError as exc:
            if _is_readonly_os_error(exc):
                ro_fallback = True
            else:
                raise

    report: dict[str, Any] = {
        "ok": passed,
        "passed": passed,
        "action": "check_gates",
        "workspace": str(ws),
        "triggers": all_triggers,
        "gates": gate_results,
        "violation_count": len(all_violations),
        "violations": all_violations,
    }
    if ro_fallback:
        report["read_only_fallback"] = True
    return report, (0 if passed else 1)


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
    # approve
    p.add_argument("--statement", default="", help="[approve] Substantive human approval statement")
    p.add_argument("--approver", default="human", help="[approve] Approver identity (default: human)")
    p.add_argument(
        "--ref-lock",
        action="append",
        default=None,
        help="[approve|check_stale] Reference version lock JSON/file/key=value (repeatable)",
    )
    # record_acquisition
    p.add_argument("--source-id", default="", help="[record_acquisition] Unique acquired source ID")
    p.add_argument("--category", default=None, help="[record_acquisition] Scope category tag")
    p.add_argument("--path", default=None, help="[record_acquisition] Local acquired file path")
    p.add_argument("--url", default=None, help="[record_acquisition] Source HTTP/HTTPS URL")
    p.add_argument("--note", default="", help="[record_acquisition] Acquisition provenance note")
    # check_stale
    p.add_argument(
        "--current-ref-lock",
        action="append",
        default=None,
        help="[check_stale] Current external reference versions to compare against frozen lock",
    )
    # check_gates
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
            result, code = action_check_stale(workspace=ws, ref_lock_args=locks or None, read_only=args.read_only)
        else:
            only_list = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
            result, code = action_check_gates(
                workspace=ws,
                data_source=args.data,
                gates_input_path=Path(args.gates_input) if args.gates_input else None,
                only=only_list,
                read_only=args.read_only,
            )
    except Exception as exc:
        print(json.dumps({"ok": False, "action": args.action, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
