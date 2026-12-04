#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
End-to-End Runnable Demo: Chinese Home Appliance Orders (Pure Python 3.9+ Stdlib).

Executes the full S0-S5 workflow into /tmp/qrp_demo_ws (or --workspace):
  1. init_study.py
  2. eda_probe_v2.py --stage-table orders
  3. align_apply.py -> aligned_orders + auto bridge_spec.json
  4. conservation_bridge.py (anti-fanout + row + Decimal value conservation)
  5. stratified_audit_v2.py (sample + score, stays rule_only honestly)
  6. state_and_gates.py (approve --statement + check_gates)
  7. compile_report.py (report.md + offline single-file IBCS SVG report.html)
  8. verify_factsheet_v2.py --isolation-level degraded_single_session + check_stale --read-only
  9. pack_relay.py (pack + unpack --bundle + capsule)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

EXAMPLE_DIR = Path(__file__).resolve().parent
PACK_ROOT = EXAMPLE_DIR.parent.parent
SCRIPTS_DIR = PACK_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import common  # noqa: E402


def run_step(step_name: str, args: list[str]) -> str:
    cmd = [sys.executable, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(PACK_ROOT))
    if proc.returncode != 0:
        raise RuntimeError(
            f"[{step_name}] failed (exit {proc.returncode}):\n"
            f"CMD: {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\n"
            f"STDERR:\n{proc.stderr}"
        )
    print(f"[PASS] {step_name}")
    return proc.stdout


def fill_study_spec(ws: Path) -> None:
    """Replace draft TBD fields in _control/study_spec.yaml before formal approval."""
    spec_path = ws / "_control" / "study_spec.yaml"
    spec = common.load_yaml(spec_path)
    spec["title"] = "2026 Q1 家电渠道订单净实付额与国补折让诊断"
    spec["decision_question"] = "评估 2026 Q1 剔除测试单、重复单与退款冲销后的各渠道净实付营收与国补占比"
    spec["audience"] = "家电事业部渠道与财务评审组"
    spec["decision_use"] = "核定 2026 Q2 渠道促销折让上限与主推机型配额"
    spec["metrics"] = ["net_paid_total", "gov_subsidy_total", "refund_rate"]
    spec["hard_rules"] = ["ccc_and_gb_12021_2_2025"]
    common.dump_yaml(spec, spec_path)


def run_demo(workspace: Path, mode: str = "compact") -> int:
    ws = workspace.resolve()
    if ws.exists():
        shutil.rmtree(ws)
    ws.mkdir(parents=True, exist_ok=True)

    # 1. Initialize workspace
    run_step(
        "1/9 init_study",
        [
            str(SCRIPTS_DIR / "init_study.py"),
            "--workspace", str(ws),
            "--mode", mode,
            "--track", "A",
            "--tier", "T1",
            "--domain", "china_appliance_market_access",
            "--urgency", "normal",
        ],
    )
    fill_study_spec(ws)

    # Copy raw input & mapping inputs into workspace cleanly (00_raw remains read-only thereafter)
    raw_csv = ws / "00_raw" / "orders.csv"
    shutil.copy2(EXAMPLE_DIR / "orders.csv", raw_csv)
    mappings_dir = ws / "02_mappings"
    mappings_dir.mkdir(parents=True, exist_ok=True)
    align_rules = mappings_dir / "align_rules.json"
    audit_rules = mappings_dir / "audit_rules.yaml"
    shutil.copy2(EXAMPLE_DIR / "align_rules.json", align_rules)
    shutil.copy2(EXAMPLE_DIR / "audit_rules.yaml", audit_rules)

    # 2. Read-only EDA probe + stage clean rows into sqlite://staged_orders
    eda_out = run_step(
        "2/9 eda_probe_v2",
        [
            str(SCRIPTS_DIR / "eda_probe_v2.py"),
            "--workspace", str(ws),
            "--input", str(raw_csv),
            "--pk-col", "order_id",
            "--date-col", "order_date",
            "--stage-table", "orders",
        ],
    )
    eda_card = json.loads(eda_out)
    print(
        f"       valid_rows={eda_card['row_summary']['valid_rows']}, "
        f"rejected_rows={eda_card['row_summary']['rejected_rows']}"
    )

    # 3. Declarative alignment + auto bridge_spec.json
    bridge_spec = mappings_dir / "bridge_spec.json"
    align_out = run_step(
        "3/9 align_apply",
        [
            str(SCRIPTS_DIR / "align_apply.py"),
            "--workspace", str(ws),
            "--input", "sqlite://staged_orders",
            "--rules", str(align_rules),
            "--out-table", "aligned_orders",
            "--out-bridge-spec", str(bridge_spec),
        ],
    )
    align_res = json.loads(align_out)
    print(f"       aligned_rows={align_res['counts']['n_aligned']}, adjustments={align_res['value_adjustments']}")

    # 4. Mathematical conservation bridge (anti-fanout + row + exact Decimal value)
    bridge_out = run_step(
        "4/9 conservation_bridge",
        [
            str(SCRIPTS_DIR / "conservation_bridge.py"),
            "--workspace", str(ws),
            "--raw", "sqlite://staged_orders",
            "--aligned", "sqlite://aligned_orders",
            "--spec", str(bridge_spec),
        ],
    )
    print(f"       conservation_passed={json.loads(bridge_out)['passed']}")

    # 5. Stratified regex audit (sample + score; stays rule_only because human_verdict is unedited)
    run_step(
        "5a/9 stratified_audit_v2 (sample)",
        [
            str(SCRIPTS_DIR / "stratified_audit_v2.py"),
            "--workspace", str(ws),
            "--mode", "sample",
            "--input", "sqlite://aligned_orders",
            "--rules", str(audit_rules),
            "--text-col", "note",
            "--id-col", "order_id",
            "--n-pos", "8",
            "--n-neg", "8",
            "--seed", "20261104",
        ],
    )
    score_out = run_step(
        "5b/9 stratified_audit_v2 (score)",
        [
            str(SCRIPTS_DIR / "stratified_audit_v2.py"),
            "--workspace", str(ws),
            "--mode", "score",
            "--input", "sqlite://aligned_orders",
            "--rules", str(audit_rules),
            "--seed", "20261104",
        ],
    )
    print(f"       audit_mode={json.loads(score_out)['audit_mode']}")

    # 6. Substantive approval + declarative gates check
    run_step(
        "6a/9 state_and_gates (approve)",
        [
            str(SCRIPTS_DIR / "state_and_gates.py"),
            "--workspace", str(ws),
            "--action", "approve",
            "--statement", "确认剔除内部测试单与重复推送单、单列退款红冲并采用 2026 国补仅限一级能效口径开展净实付分析",
            "--approver", "demo_reviewer",
        ],
    )
    gates_input = ws / "04_analysis" / "gates_input.json"
    gates_input.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(EXAMPLE_DIR / "gates_input.json", gates_input)
    gates_out = run_step(
        "6b/9 state_and_gates (check_gates)",
        [
            str(SCRIPTS_DIR / "state_and_gates.py"),
            "--workspace", str(ws),
            "--action", "check_gates",
            "--data", "sqlite://aligned_orders",
            "--gates-input", str(gates_input),
        ],
    )
    print(f"       gates_passed={json.loads(gates_out)['passed']}")

    # 7. Compile template report -> Markdown + offline single-file IBCS SVG HTML
    factsheet_path = ws / "04_analysis" / "factsheet.json"
    tpl_path = ws / "05_delivery" / "report.tpl.md"
    out_md = ws / "05_delivery" / "report.md"
    out_html = ws / "05_delivery" / "report.html"
    tpl_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(EXAMPLE_DIR / "factsheet.json", factsheet_path)
    shutil.copy2(EXAMPLE_DIR / "report.tpl.md", tpl_path)
    run_step(
        "7/9 compile_report",
        [
            str(SCRIPTS_DIR / "compile_report.py"),
            "--workspace", str(ws),
            "--template", str(tpl_path),
            "--factsheet", str(factsheet_path),
            "--out-md", str(out_md),
            "--out-html", str(out_html),
        ],
    )

    # 8. Deterministic verification (explicit degraded_single_session) + read-only staleness check
    audit_path = ws / "04_analysis" / "audit_report.json"
    ver_out = run_step(
        "8a/9 verify_factsheet_v2",
        [
            str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
            "--workspace", str(ws),
            "--report", str(out_md),
            "--factsheet", str(factsheet_path),
            "--template", str(tpl_path),
            "--isolation-level", "degraded_single_session",
            "--out", str(audit_path),
        ],
    )
    ver_res = json.loads(ver_out)
    print(
        f"       verify_passed={ver_res['passed']}, "
        f"isolation_level={ver_res['isolation_level']}, violations={len(ver_res.get('violations', []))}"
    )
    run_step(
        "8b/9 state_and_gates (check_stale --read-only)",
        [
            str(SCRIPTS_DIR / "state_and_gates.py"),
            "--workspace", str(ws),
            "--action", "check_stale",
            "--read-only",
        ],
    )

    # 9. Ephemeral Relay pack -> unpack (verified by bundle_sha256) -> cold relay verification -> capsule
    relay_zip = ws.parent / "qrp_demo_relay_snapshot.zip"
    relay_unpacked = ws.parent / "qrp_demo_relay_unpacked"
    if relay_unpacked.exists():
        shutil.rmtree(relay_unpacked)
    pack_out = run_step(
        "9a/9 pack_relay (pack)",
        [
            str(SCRIPTS_DIR / "pack_relay.py"),
            "--workspace", str(ws),
            "--action", "pack",
            "--out", str(relay_zip),
        ],
    )
    pack_meta = json.loads(pack_out)
    bundle_sha = str(pack_meta.get("bundle_sha256") or common.sha256_file(relay_zip))
    try:
        run_step(
            "9b/9 pack_relay (unpack with expected-bundle-sha256)",
            [
                str(SCRIPTS_DIR / "pack_relay.py"),
                "--workspace", str(relay_unpacked),
                "--action", "unpack",
                "--bundle", str(relay_zip),
                "--expected-bundle-sha256", bundle_sha,
                "--out", str(relay_unpacked),
            ],
        )
        run_step(
            "9c/9 relay cold check (check_stale --read-only --relay-mode)",
            [
                str(SCRIPTS_DIR / "state_and_gates.py"),
                "--workspace", str(relay_unpacked),
                "--action", "check_stale",
                "--read-only",
                "--relay-mode",
            ],
        )
        relay_ver_out = run_step(
            "9d/9 relay cold verify (verify_factsheet_v2 --isolation-level ephemeral_relay --relay-mode)",
            [
                str(SCRIPTS_DIR / "verify_factsheet_v2.py"),
                "--workspace", str(relay_unpacked),
                "--report", str(relay_unpacked / "05_delivery" / "report.md"),
                "--factsheet", str(relay_unpacked / "04_analysis" / "factsheet.json"),
                "--isolation-level", "ephemeral_relay",
                "--relay-mode",
                "--read-only",
            ],
        )
        relay_ver = json.loads(relay_ver_out)
        print(
            f"       relay_verify_passed={relay_ver['passed']}, "
            f"isolation_level={relay_ver['isolation_level']}"
        )
    finally:
        if relay_unpacked.exists():
            shutil.rmtree(relay_unpacked)
            print(f"       cleaned temporary relay unpack dir: {relay_unpacked}")

    cap_out = run_step(
        "9e/9 pack_relay (capsule)",
        [
            str(SCRIPTS_DIR / "pack_relay.py"),
            "--workspace", str(ws),
            "--action", "capsule",
        ],
    )
    print(f"       capsule_bytes={len(cap_out.encode('utf-8'))}")

    print("\nDemo completed successfully:")
    print(f"  workspace:     {ws}")
    print(f"  report_md:     {out_md}")
    print(f"  report_html:   {out_html}")
    print(f"  audit_report:  {audit_path}")
    print(f"  relay_bundle:  {relay_zip} (sha256={bundle_sha[:16]}...)")
    print(f"  temp_cleanup:  removed {relay_unpacked}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Run the end-to-end appliance_orders demo pipeline (pure Python 3.9+ stdlib)."
    )
    p.add_argument(
        "--workspace",
        default="/tmp/qrp_demo_ws",
        help="Target demo workspace directory (default: /tmp/qrp_demo_ws)",
    )
    p.add_argument(
        "--mode",
        choices=("standard", "compact"),
        default="compact",
        help="Workspace storage mode (default: compact)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return run_demo(Path(args.workspace), mode=args.mode)


if __name__ == "__main__":
    sys.exit(main())
