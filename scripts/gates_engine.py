#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
8 Declarative Gate Primitives Engine (gates_engine.py) — L0 Pure Python Stdlib.

Hardened against:
  - False-green silent passes (P0-7): unconfigured gates return `status: "skipped"` (NEVER `passed: True`);
    if 0 gates executed across the request, overall_passed=False and exit 1 with actionable `next_step`.
  - Low-N guard & PII leaks (P1-12): safe float-string n_eff parsing (`'12.5'`), case-insensitive
    substring/synonym method blacklists (`'Propensity Score Matching'`, `'PSM'`, `'DID'`, `'Synthetic Control'`),
    formatted Chinese mobile PII regex (`138 1234 5678`, `138-1234-5678`, `+8613812345678`),
    and immutable report PII scanning (cannot be disabled via `gates_input`).
  - Domain Pack rule consumption (Round 4): auto-loads numeric thresholds & rule metadata from
    `domain_packs/<domain>/confounders_and_rules.yaml`.
"""
from __future__ import annotations

import errno
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import constants  # noqa: E402

ALL_GATE_NAMES = constants.ALL_GATE_NAMES

# PII detection patterns (covers continuous, space/hyphen separated, and +86 prefixed Chinese mobile numbers)
_CN_MOBILE_RE = re.compile(r"(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
_CN_ID_RE = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])")


def _is_readonly_os_error(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (
        errno.EACCES,
        errno.EPERM,
        errno.EROFS,
    )


def _gate_result(violations: list[dict[str, Any]], checks_executed: int, **extra: Any) -> dict[str, Any]:
    """Build standardized gate output with explicit status ('passed' | 'failed' | 'skipped')."""
    if checks_executed <= 0 and not violations:
        return {
            "status": "skipped",
            "passed": None,
            "checks_executed": 0,
            "violations": [],
            **extra,
        }
    passed = len(violations) == 0
    return {
        "status": "passed" if passed else "failed",
        "passed": passed,
        "checks_executed": checks_executed,
        "violations": violations,
        **extra,
    }


def load_domain_pack_gate_defaults(domain: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Auto-load declared numeric thresholds & rule metadata from domain_packs/<domain>/confounders_and_rules.yaml."""
    if not domain:
        return {}, {"loaded": False, "domain": None, "rule_count": 0}
    rules_yaml = _SCRIPT_DIR.parent / "domain_packs" / str(domain) / "confounders_and_rules.yaml"
    if not rules_yaml.exists():
        return {}, {"loaded": False, "domain": domain, "rule_count": 0}
    try:
        parsed = common.load_yaml(rules_yaml)
    except Exception:
        return {}, {"loaded": False, "domain": domain, "rule_count": 0}
    if not isinstance(parsed, dict):
        return {}, {"loaded": False, "domain": domain, "rule_count": 0}

    defaults: dict[str, Any] = {}
    hard_rules_meta = parsed.get("binary_hard_rules") or []
    rule_ids: list[str] = []
    if isinstance(hard_rules_meta, list):
        for r in hard_rules_meta:
            if not isinstance(r, dict):
                continue
            rid = str(r.get("rule_id") or r.get("id") or "").strip()
            if rid:
                rule_ids.append(rid)
            if "threshold_multiplier" in r:
                try:
                    defaults["cross_period_jump_threshold"] = str(r["threshold_multiplier"])
                except Exception:
                    pass
            if "tolerance_pct" in r:
                try:
                    pct = float(r["tolerance_pct"])
                    defaults["implied_denominator_tolerance"] = str(round(pct / 100.0 if pct > 1.0 else pct, 4))
                except (TypeError, ValueError):
                    pass
            if "min_coverage" in r:
                try:
                    defaults["min_coverage"] = float(r["min_coverage"])
                except (TypeError, ValueError):
                    pass

    meta = {
        "loaded": True,
        "domain": domain,
        "source": f"domain_packs/{domain}/confounders_and_rules.yaml",
        "evaluation_mode": "declarative_metadata_only",
        "note": "Thresholds and rule_ids are loaded as declarative metadata; YAML condition expressions are for Agent guidance and are not evaluated by script.",
        "rule_count": len(rule_ids),
        "rule_ids": rule_ids,
        "thresholds_applied": dict(defaults),
    }
    return defaults, meta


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

    checks_executed = 0
    if req_cols:
        checks_executed += 1
        if data_cols:
            missing = [c for c in req_cols if c not in data_cols]
            if missing:
                violations.append({"code": "MISSING_REQUIRED_COLUMNS", "missing": missing})
        else:
            violations.append({"code": "NO_DATA_FOR_SCHEMA_CHECK", "required_columns": req_cols})

    if pk_cols:
        checks_executed += 1
        if not data_rows:
            violations.append({"code": "NO_DATA_FOR_PK_CHECK", "pk_columns": pk_cols})
        else:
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

    extra = {"reason": "neither required_columns nor pk_columns configured"} if checks_executed == 0 else {}
    return _gate_result(violations, checks_executed, **extra)


def _gate_missing_semantics(data_cols: list[str], data_rows: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    na_tokens = constants.EXPLICIT_NA_TOKENS
    checks_executed = 0

    for item in cfg.get("missing_checks") or []:
        if not isinstance(item, dict):
            continue
        checks_executed += 1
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

    max_null_rate = cfg.get("max_null_rate")
    check_cols = cfg.get("missing_check_columns") or data_cols
    if data_rows and check_cols and max_null_rate is not None:
        total = len(data_rows)
        for col in check_cols:
            if col not in data_cols:
                continue
            checks_executed += 1
            nulls = 0
            for r in data_rows:
                s = str(r.get(col, "") or "").strip()
                if s == "" or s.lower() in na_tokens:
                    nulls += 1
            rate = nulls / total
            if rate > float(max_null_rate):
                violations.append(
                    {
                        "code": "COLUMN_NULL_RATE_EXCEEDED",
                        "column": col,
                        "null_rate": round(rate, 4),
                        "max_null_rate": max_null_rate,
                    }
                )

    extra = {"reason": "no missing_checks or max_null_rate + data configured"} if checks_executed == 0 else {}
    return _gate_result(violations, checks_executed, **extra)


def _gate_denominator_and_coverage(cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    triggers: list[str] = []
    checks_executed = 0

    min_cov = float(cfg.get("min_coverage", constants.DEFAULT_MIN_COVERAGE))
    jump_threshold = common.to_decimal(cfg.get("cross_period_jump_threshold", constants.DEFAULT_CROSS_PERIOD_JUMP_THRESHOLD))
    denom_tol = common.to_decimal(cfg.get("implied_denominator_tolerance", constants.DEFAULT_IMPLIED_DENOMINATOR_TOLERANCE))

    for cov in cfg.get("coverage_checks") or []:
        if not isinstance(cov, dict):
            continue
        checks_executed += 1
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

    for ratio_chk in cfg.get("ratio_checks") or []:
        if not isinstance(ratio_chk, dict):
            continue
        checks_executed += 1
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

    for series in cfg.get("period_series") or []:
        if not isinstance(series, dict):
            continue
        metric_name = str(series.get("metric", "unnamed_metric"))
        periods = series.get("periods") or []
        threshold = common.to_decimal(series.get("jump_threshold", jump_threshold))
        boundary_doc = bool(series.get("boundary_change_documented", False))
        dual_restated = bool(series.get("dual_restated_series", False))
        attempts_cagr = bool(series.get("attempts_cagr", True))

        if len(periods) >= 2:
            checks_executed += 1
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
                    triggers.append(constants.TRIGGER_REDLINE)
                    violations.append(
                        {
                            "code": "CROSS_PERIOD_JUMP_BLOCKER",
                            "trigger": constants.TRIGGER_REDLINE,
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

    for chk in cfg.get("intensity_checks") or []:
        if not isinstance(chk, dict):
            continue
        checks_executed += 1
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
            triggers.append(constants.TRIGGER_REDLINE)
            triggers.append(constants.TRIGGER_T2_LEGACY)
            violations.append(
                {
                    "code": "IMPLIED_DENOMINATOR_MISMATCH",
                    "trigger": constants.TRIGGER_REDLINE,
                    "legacy_trigger": constants.TRIGGER_T2_LEGACY,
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
                        f"{constants.TRIGGER_REDLINE} ({constants.TRIGGER_T2_LEGACY}) triggered (overrides high confidence score)."
                    ),
                }
            )

    extra: dict[str, Any] = {"triggers": sorted(set(triggers))}
    if checks_executed == 0:
        extra["reason"] = "no coverage_checks, ratio_checks, period_series, or intensity_checks configured"
    return _gate_result(violations, checks_executed, **extra)


def _gate_weakest_evidence_cap(cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    checks_executed = 0
    for claim in cfg.get("claims") or []:
        if not isinstance(claim, dict):
            continue
        checks_executed += 1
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
    extra = {"reason": "no claims configured"} if checks_executed == 0 else {}
    return _gate_result(violations, checks_executed, **extra)


def _gate_hard_rule_before_opt(cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    hard_rules = cfg.get("hard_rules") or []
    candidates = cfg.get("candidates") or []
    bom_edges = cfg.get("bom_edges") or []
    ranked_ids = set(str(x) for x in (cfg.get("ranked_or_selected_candidates") or cfg.get("selected_candidates") or []))
    fail_on_veto = bool(cfg.get("fail_on_veto", True))

    vetoed: list[dict[str, Any]] = []
    checks_executed = 0

    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        cid = str(cand.get("id", "unnamed"))
        attrs = dict(cand)
        if bom_edges:
            bom_substances = _bom_dfs_rollup(cid, bom_edges)
            for sub, conc in bom_substances.items():
                attrs[f"bom.{sub}"] = conc
                if sub not in attrs:
                    attrs[sub] = conc

        for rule in hard_rules:
            if not isinstance(rule, dict):
                continue
            checks_executed += 1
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

    extra: dict[str, Any] = {"vetoed_candidates": vetoed}
    if checks_executed == 0:
        extra["reason"] = "no hard_rules + candidates pair configured"
    return _gate_result(violations, checks_executed, **extra)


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
    warnings: list[str] = []
    checks_executed = 0

    if data_rows:
        checks_executed += 1
        for idx, r in enumerate(data_rows, start=1):
            for col, val in r.items():
                if val is None:
                    continue
                s = str(val)
                if len(s) >= 5:
                    hits = _scan_text_for_pii(s, f"data:row{idx}:{col}")
                    violations.extend(hits)
                    if len(violations) >= constants.MAX_PII_VIOLATIONS:
                        break
            if len(violations) >= constants.MAX_PII_VIOLATIONS:
                break

    cfg_texts = cfg.get("texts") or []
    if cfg_texts:
        checks_executed += 1
        for idx, txt in enumerate(cfg_texts, start=1):
            violations.extend(_scan_text_for_pii(str(txt), f"gates_input:texts[{idx}]"))

    # Mandatory report PII scan — NEVER allow gates_input to disable it!
    if cfg.get("scan_report_pii") is False:
        warnings.append("Attempt to disable scan_report_pii via gates_input was ignored (PII scan is mandatory).")
    rep_path = workspace / "05_delivery" / "report.md"
    if rep_path.exists():
        checks_executed += 1
        violations.extend(_scan_text_for_pii(rep_path.read_text(encoding="utf-8-sig"), "05_delivery/report.md"))

    audit_mode = state.get("audit_mode", "unverified")
    if "claims_human_audit" in cfg:
        checks_executed += 1
        if cfg.get("claims_human_audit") is True and audit_mode != "human_verified":
            violations.append(
                {
                    "code": "PSEUDO_HUMAN_AUDIT_CLAIM",
                    "audit_mode": audit_mode,
                    "message": f"Cannot claim human semantic audit when state.audit_mode={audit_mode!r}",
                }
            )

    extra: dict[str, Any] = {"audit_mode": audit_mode}
    if warnings:
        extra["warnings"] = warnings
    if checks_executed == 0:
        extra["reason"] = "no data_rows, texts, report.md, or claims_human_audit supplied"
    return _gate_result(violations[: constants.MAX_PII_VIOLATIONS], checks_executed, **extra)


def _normalize_method_name(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    s = re.sub(r"[-_/]+", " ", s)
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _matches_forbidden_method(norm_method: str, exact_set: frozenset[str], substrs: tuple[str, ...]) -> bool:
    if not norm_method:
        return False
    tokens = set(norm_method.split())
    if norm_method in exact_set or bool(tokens & exact_set):
        return True
    for sub in substrs:
        if sub in norm_method:
            return True
    return False


def _parse_n_eff(raw_n: Any) -> Decimal:
    """Safely parse int/float/numeric-string n_eff (including float strings like '12.5'); rejects bools/non-numbers."""
    if isinstance(raw_n, bool) or raw_n is None:
        raise ValueError(f"Invalid n_eff value: {raw_n!r}")
    d = common.to_decimal(str(raw_n).strip())
    if d < 0:
        raise ValueError(f"Negative n_eff value: {raw_n!r}")
    return d


def _gate_low_n(state: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    has_explicit_n_eff = "n_eff" in cfg
    n_eff_raw = cfg.get("n_eff") if has_explicit_n_eff else state.get("n_eff")
    methods = cfg.get("requested_methods") or cfg.get("methods") or []
    if isinstance(methods, str):
        methods = [methods]

    checks_executed = 0
    n_parsed: Decimal | None = None

    if has_explicit_n_eff or (n_eff_raw is not None and methods):
        try:
            n_parsed = _parse_n_eff(n_eff_raw)
        except ValueError:
            checks_executed += 1
            violations.append(
                {
                    "code": "INVALID_N_EFF",
                    "n_eff": n_eff_raw,
                    "message": f"Invalid n_eff value {n_eff_raw!r}; expected a non-negative integer or numeric string.",
                }
            )
            return _gate_result(violations, checks_executed, n_eff=n_eff_raw)

    if n_parsed is not None and methods:
        for m in methods:
            checks_executed += 1
            m_norm = _normalize_method_name(m)
            if n_parsed < Decimal("15") and _matches_forbidden_method(
                m_norm, constants.LOW_N_LT15_FORBIDDEN_EXACT, constants.LOW_N_LT15_FORBIDDEN_SUBSTRINGS
            ):
                violations.append(
                    {
                        "code": "LOW_N_ILLEGAL_METHOD",
                        "n_eff": str(n_parsed),
                        "method": m,
                        "message": (
                            f"N_eff={n_parsed} < 15 (Low-N M-Audit tier): method {m!r} is disallowed; "
                            "use accounting/definition bridge + non_causal_descriptive label."
                        ),
                    }
                )
            elif Decimal("15") <= n_parsed < Decimal("30") and _matches_forbidden_method(
                m_norm, constants.LOW_N_15_29_FORBIDDEN_EXACT, constants.LOW_N_15_29_FORBIDDEN_SUBSTRINGS
            ):
                violations.append(
                    {
                        "code": "LOW_N_ILLEGAL_METHOD",
                        "n_eff": str(n_parsed),
                        "method": m,
                        "message": f"N_eff={n_parsed} in [15, 29] (Non-Parametric tier): method {m!r} is disallowed.",
                    }
                )

    extra: dict[str, Any] = {"n_eff": str(n_parsed) if n_parsed is not None else n_eff_raw}
    if checks_executed == 0:
        extra["reason"] = "n_eff or requested_methods not provided"
    return _gate_result(violations, checks_executed, **extra)


def _gate_conservation_and_freshness(workspace: Path, state: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    checks_executed = 0
    track = str(state.get("track", "A")).upper()

    if state.get("stale") is True:
        checks_executed += 1
        violations.append(
            {
                "code": "STALE_WORKSPACE_STATE",
                "stale_reasons": state.get("stale_reasons", []),
            }
        )

    cb = (state.get("gate_results") or {}).get("conservation_bridge")
    require_cb = bool(cfg.get("require_conservation_bridge", False))
    if require_cb:
        checks_executed += 1
        if track != "B" and (not cb or not cb.get("passed")):
            violations.append(
                {
                    "code": "CONSERVATION_BRIDGE_NOT_PASSED",
                    "message": "Track A study requires conservation_bridge.py to pass before advancing.",
                }
            )
    elif isinstance(cb, dict):
        checks_executed += 1
        if track != "B" and not cb.get("passed"):
            violations.append(
                {
                    "code": "CONSERVATION_BRIDGE_FAILED",
                    "message": "Latest conservation_bridge run in state.json did not pass.",
                }
            )

    extra: dict[str, Any] = {"track": track}
    if checks_executed == 0:
        extra["reason"] = "workspace is not stale and no conservation_bridge requirement or prior bridge record exists"
    return _gate_result(violations, checks_executed, **extra)


def run_declarative_gates(
    workspace: Path,
    data_source: str | None = None,
    gates_input_path: Path | None = None,
    only: list[str] | None = None,
    read_only: bool = False,
    require_approved: bool = False,
) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    spec = common.load_spec(ws)
    state = common.load_state(ws)

    warnings: list[str] = []
    if not state.get("spec_approved"):
        if require_approved:
            return (
                common.format_error_payload(
                    "Workspace study_spec.yaml has not been approved yet (spec_approved=false).",
                    next_step="Fill decision_question/audience/reference_version_lock in _control/study_spec.yaml and run state_and_gates.py --action approve --statement '<human confirmation>'.",
                    code="SPEC_NOT_APPROVED",
                    action="check_gates",
                    passed=False,
                    overall_passed=False,
                ),
                1,
            )
        warnings.append(
            "SPEC_NOT_APPROVED: study_spec.yaml has not been frozen via `state_and_gates.py --action approve` yet."
        )

    # Layer 1: Auto-load domain pack defaults from confounders_and_rules.yaml
    domain = state.get("domain") or spec.get("domain")
    domain_defaults, domain_meta = load_domain_pack_gate_defaults(domain)

    # Layer 2: Merge study_spec.yaml -> Layer 3: --gates-input overrides
    cfg: dict[str, Any] = {}
    cfg.update(domain_defaults)
    if isinstance(spec.get("gates"), dict):
        cfg.update(common.normalize_json_value(spec["gates"]))
    for top_key in ("hard_rules", "claims", "period_series", "intensity_checks", "methods"):
        if top_key in spec and spec[top_key]:
            cfg[top_key] = common.normalize_json_value(spec[top_key])

    if gates_input_path is not None:
        loaded = common.normalize_json_value(common.load_structured_file(gates_input_path))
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
    executed_gates: list[str] = []
    skipped_gates: list[str] = []

    for g_name in selected_gates:
        res = runners[g_name]()
        gate_results[g_name] = res
        if res["status"] == "skipped":
            skipped_gates.append(g_name)
        else:
            executed_gates.append(g_name)
        for v in res.get("violations", []):
            all_violations.append({"gate": g_name, **v})
        for t in res.get("triggers", []):
            if t not in all_triggers:
                all_triggers.append(t)
        for w in res.get("warnings", []):
            warnings.append(w)

    zero_executed = len(executed_gates) == 0
    overall_passed = (not zero_executed) and (len(all_violations) == 0)
    if not zero_executed and skipped_gates:
        warnings.append(
            f"{len(skipped_gates)} gate(s) skipped (not configured): {', '.join(skipped_gates)}"
        )

    state.setdefault("gate_results", {})["declarative_gates"] = {
        "passed": overall_passed,
        "overall_passed": overall_passed,
        "checked_at": common.utc_now_iso(),
        "gates_run": selected_gates,
        "executed_gates": executed_gates,
        "skipped_gates": skipped_gates,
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
        "ok": overall_passed,
        "passed": overall_passed,
        "overall_passed": overall_passed,
        "action": "check_gates",
        "workspace": str(ws),
        "domain_rules": domain_meta,
        "executed_gate_count": len(executed_gates),
        "executed_gates": executed_gates,
        "skipped_gates": skipped_gates,
        "triggers": all_triggers,
        "warnings": warnings,
        "gates": gate_results,
        "violation_count": len(all_violations),
        "violations": all_violations,
    }
    if zero_executed:
        report["code"] = "NO_GATES_EXECUTED"
        report["error"] = (
            "All requested gates were skipped (0 checks executed) — refusing to emit a false-green pass."
        )
        report["next_step"] = (
            "Provide --gates-input <gates.json> (e.g. pk_columns/claims/period_series/requested_methods) and/or "
            "--data <csv|sqlite://table>, or generate 05_delivery/report.md before running check_gates."
        )
    elif not overall_passed:
        report["next_step"] = "Inspect `violations` and resolve each failed gate before proceeding to report compilation."
    if ro_fallback:
        report["read_only_fallback"] = True
    return report, (0 if overall_passed else 1)
