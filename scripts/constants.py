#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Centralized Constants & Governance Registries (constants.py) — L0 Pure Python Stdlib.

Single source of truth for magic numbers, trigger codes (TR-U / TR-R / TR-K),
evidence grading tables, rubber-stamp approval phrases, and declarative gate names.
"""
from __future__ import annotations

SCHEMA_VERSION = "1.2"
PACK_VERSION = "1.2.0"

# ---------------------------------------------------------------------------
# IO, Encoding & CSV Limits
# ---------------------------------------------------------------------------

ENCODING_SAMPLE_BYTES = 131072  # 128 KB head sample window
ENCODING_SCAN_EXTRA_BYTES = 2 * 1024 * 1024  # Up to 2 MB scan when head is pure ASCII
CSV_FIELD_SIZE_LIMIT = 10 * 1024 * 1024  # 10 MB max single CSV cell
EDA_ENCODING_SCAN_LINES = 2000  # Multi-segment non-ASCII line budget for EDA auto-detect
EDA_MULTILINE_QUOTE_MAX_LINES = 20

# ---------------------------------------------------------------------------
# Relay Bundle & State Capsule Limits
# ---------------------------------------------------------------------------

RELAY_MANIFEST_NAME = "relay_manifest.json"
CAPSULE_DEFAULT_MAX_BYTES = 2000
RELAY_MAX_MANIFEST_BYTES = 10 * 1024 * 1024  # 10 MB
RELAY_MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB zip-bomb ceiling
RELAY_MAX_COMPRESSION_RATIO = 100.0  # 100x compression ratio ceiling
RELAY_RATIO_CHECK_MIN_BYTES = 1024 * 1024  # Enforce ratio limit once member > 1 MB
RELAY_STREAM_CHUNK_BYTES = 65536  # 64 KB streaming chunk

# ---------------------------------------------------------------------------
# Verifier & Audit Defaults
# ---------------------------------------------------------------------------

ENTITY_CONFLICT_WINDOW = 20
EXPLICIT_YEAR_MIN = 1990
EXPLICIT_YEAR_MAX = 2035
DEFAULT_ISOLATION_LEVEL = "degraded_single_session"
ISOLATION_LEVELS: tuple[str, ...] = (
    "cold_subagent",
    "ephemeral_relay",
    "degraded_single_session",
)

# ---------------------------------------------------------------------------
# Gates, Bridges & Trigger Codes (Unified TR-U / TR-R / TR-K)
# ---------------------------------------------------------------------------

MAX_PII_VIOLATIONS = 50
DEFAULT_CROSS_PERIOD_JUMP_THRESHOLD = "3.0"
DEFAULT_IMPLIED_DENOMINATOR_TOLERANCE = "0.05"
DEFAULT_MIN_COVERAGE = 0.85

BRIDGE_DEFAULT_VALUE_TOLERANCE = "0.01"
BRIDGE_MAX_VALUE_TOLERANCE = "1000000"  # 1e6 upper bound
BRIDGE_CANONICAL_VALUE_ADJUSTMENTS: tuple[str, ...] = (
    "delta_fx_unit_deflator",
    "delta_fx",
    "delta_unit_deflator",
    "delta_commodity_pass_through",
    "v_coupon_subsidy_rebate",
    "v_volume_rebate_accrual",
    "v_reversals_masked",
    "v_excluded",
)

ALL_GATE_NAMES: tuple[str, ...] = (
    "schema_and_pk_guard",
    "missing_semantics_guard",
    "denominator_and_coverage_guard",
    "weakest_evidence_cap",
    "hard_rule_before_opt_guard",
    "sample_audit_and_pii_guard",
    "low_n_guard",
    "conservation_and_freshness_guard",
)

TRIGGER_UNCERTAINTY = "TR-U"
TRIGGER_REDLINE = "TR-R"
TRIGGER_KILL = "TR-K"
TRIGGER_T2_LEGACY = "TRIGGER_T2_REQUIRED"

TRIGGER_DESCRIPTIONS: dict[str, str] = {
    TRIGGER_UNCERTAINTY: "Uncertainty gray zone requiring human clarification or stratified triage",
    TRIGGER_REDLINE: "Statutory / materiality redline halt (overrides AI confidence)",
    TRIGGER_KILL: "Preset kill-gate / anti-sycophancy challenge requiring written waiver",
}

# ---------------------------------------------------------------------------
# Known Domain Packs
# ---------------------------------------------------------------------------

KNOWN_DOMAINS: tuple[str, ...] = (
    "public_opinion",
    "china_appliance_market_access",
    "competitive_benchmarking",
    "strategy_management",
    "esg_sustainability",
    "innovation_management",
)

# ---------------------------------------------------------------------------
# Evidence Grading & Anti-Rubber-Stamp Single Source of Truth
# ---------------------------------------------------------------------------

EVIDENCE_GRADES: tuple[str, ...] = ("S", "A", "B", "C", "D", "Z")

EVIDENCE_RANK: dict[str, int] = {
    "S": 5,  # Statutory/audited filing or official regulator direct record
    "A": 4,  # Official company primary report / unadjusted primary disclosure
    "B": 3,  # Reputable third-party / cross-verified secondary disclosure
    "C": 2,  # Proxy metric, partial scope, or indirect inference with documented assumptions
    "D": 1,  # Single unverified claim, media report, or anecdotal signal
    "Z": 0,  # No valid evidence / unknown / unsubstantiated
}

OPERATING_LEVEL_RANK: dict[str, int] = {
    "E0": 0,
    "E1": 1,
    "E2": 2,
    "E3": 3,
    "E4": 4,
    "E5": 5,
    "E6": 6,
}

OPERATING_LEVEL_MIN_EVIDENCE: dict[str, str] = {
    "E0": "D",
    "E1": "C",
    "E2": "C",
    "E3": "B",
    "E4": "A",
    "E5": "A",
    "E6": "S",
}

CONCLUSION_STATUSES: tuple[str, ...] = ("holds", "conditional", "not_holds", "undetermined")

RUBBER_STAMP_PHRASES: frozenset[str] = frozenset(
    {
        "继续",
        "好的",
        "好",
        "好吧",
        "是",
        "是的",
        "可以",
        "行",
        "行吧",
        "收到",
        "没问题",
        "同意",
        "批准",
        "通过",
        "确认",
        "就这样",
        "开始",
        "开始吧",
        "继续吧",
        "ok",
        "okay",
        "yes",
        "y",
        "yep",
        "yeah",
        "sure",
        "continue",
        "go",
        "go ahead",
        "proceed",
        "lgtm",
        "approve",
        "approved",
        "pass",
        "fine",
        "looks good",
        "sounds good",
        "confirmed",
        "confirm",
    }
)

EXPLICIT_NA_TOKENS: frozenset[str] = frozenset(
    {
        "na",
        "n/a",
        "null",
        "none",
        "nan",
        "nil",
        "-",
        "--",
        "未知",
        "暂无",
        "无",
        "不适用",
        "未披露",
        "缺失",
        "not_found",
        "explicitly_absent",
    }
)

# ---------------------------------------------------------------------------
# Low-N Statistical Guard Method Blacklists (Normalized Substring / Alias Tokens)
# ---------------------------------------------------------------------------

LOW_N_LT15_FORBIDDEN_EXACT: frozenset[str] = frozenset(
    {
        "psm",
        "did",
        "scm",
        "rdd",
        "iv",
        "dowhy",
        "permutation",
        "split sample",
        "high dim sca",
        "sca high dim",
        "did asymptotic",
    }
)

LOW_N_LT15_FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "split sample",
    "permutation",
    "dowhy",
    "high dim sca",
    "sca high dim",
    "causal inference",
    "causal graph",
    "propensity score",
    "difference in difference",
    "synthetic control",
    "regression discontinuity",
    "instrumental variable",
    "composite esg score regression",
    "倾向得分匹配",
    "倾向性得分匹配",
    "倾向值匹配",
    "双重差分",
    "合成控制",
    "工具变量",
    "断点回归",
    "样本切分",
    "置换检验",
    "因果推断",
)

LOW_N_15_29_FORBIDDEN_EXACT: frozenset[str] = frozenset(
    {
        "psm",
        "dowhy",
        "scm",
        "split sample",
        "asymptotic causal",
    }
)

LOW_N_15_29_FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "split sample",
    "dowhy",
    "asymptotic causal",
    "causal inference",
    "propensity score",
    "synthetic control",
    "倾向得分匹配",
    "倾向性得分匹配",
    "倾向值匹配",
    "合成控制",
    "样本切分",
    "因果推断",
)
