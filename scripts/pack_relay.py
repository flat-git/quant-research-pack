#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ephemeral Relay Packer & State Capsule Exporter (pack_relay.py) — L0 Pure Python Stdlib.

Supports cross-session zero-history blind verification in ephemeral cloud sandboxes (Doubao/Coze/Manus):
  - pack:    Bundles `_control/`, `04_analysis/factsheet.json`, `05_delivery/report.md`,
             `05_delivery/report.tpl.md`, and `04_analysis/audit_report.json` (whichever exist)
             plus a SHA-256 `relay_manifest.json` into single `relay_snapshot.zip`.
  - unpack:  Safely restores `relay_snapshot.zip` into a clean directory/container (Zip-Slip guarded)
             and cryptographically verifies SHA-256 of EVERY extracted file (exit 1 on mismatch).
  - capsule: Exports a compact plain-text state handoff capsule strictly <= 2,000 UTF-8 bytes
             for copy-paste relay in Track B or no-file-transfer sandboxes.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402

MANIFEST_NAME = "relay_manifest.json"


def _collect_relay_files(ws: Path) -> list[Path]:
    files: list[Path] = []
    ctrl = ws / "_control"
    if ctrl.exists():
        for p in sorted(ctrl.rglob("*")):
            if p.is_file():
                files.append(p)
    for rel in (
        "04_analysis/factsheet.json",
        "04_analysis/audit_report.json",
        "05_delivery/report.md",
        "05_delivery/report.tpl.md",
    ):
        cand = ws / rel
        if cand.exists() and cand.is_file():
            files.append(cand)
    return files


def action_pack(workspace: Path, out_zip: Path | None = None) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    files = _collect_relay_files(ws)
    if not files:
        return ({"ok": False, "action": "pack", "error": f"No relayable control/analysis files found in {ws}"}, 1)

    target_zip = (out_zip or (ws / "relay_snapshot.zip")).resolve()
    target_zip.parent.mkdir(parents=True, exist_ok=True)

    manifest_entries: dict[str, dict[str, Any]] = {}
    for p in files:
        rel = str(p.relative_to(ws)).replace("\\", "/")
        manifest_entries[rel] = {
            "sha256": common.sha256_file(p),
            "size_bytes": p.stat().st_size,
        }

    manifest = {
        "schema_version": "1.2",
        "packed_at": common.utc_now_iso(),
        "study_id": ws.name,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            rel = str(p.relative_to(ws)).replace("\\", "/")
            zf.write(p, arcname=rel)
        zf.writestr(MANIFEST_NAME, manifest_bytes)

    return (
        {
            "ok": True,
            "action": "pack",
            "bundle": str(target_zip),
            "bundle_size_bytes": target_zip.stat().st_size,
            "bundle_sha256": common.sha256_file(target_zip),
            "file_count": len(manifest_entries),
            "files": sorted(manifest_entries.keys()),
        },
        0,
    )


def _safe_member_path(dest_root: Path, member_name: str) -> Path:
    if member_name.startswith("/") or member_name.startswith("\\") or ".." in Path(member_name).parts:
        raise ValueError(f"Unsafe zip member path (Zip Slip blocked): {member_name!r}")
    target = (dest_root / member_name).resolve()
    if not target.is_relative_to(dest_root.resolve()):
        raise ValueError(f"Zip member escapes target directory: {member_name!r}")
    return target


def action_unpack(target_dir: Path, bundle_zip: Path) -> tuple[dict[str, Any], int]:
    dest = target_dir.resolve()
    bundle = bundle_zip.resolve()
    if not bundle.exists() or not bundle.is_file():
        return ({"ok": False, "action": "unpack", "error": f"Bundle zip not found: {bundle}"}, 1)

    dest.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(bundle, "r") as zf:
        names = zf.namelist()
        if MANIFEST_NAME not in names:
            return ({"ok": False, "action": "unpack", "error": f"Missing {MANIFEST_NAME} in relay bundle"}, 1)

        manifest = json.loads(zf.read(MANIFEST_NAME).decode("utf-8"))
        expected_files = manifest.get("files") or {}
        if not isinstance(expected_files, dict) or not expected_files:
            return ({"ok": False, "action": "unpack", "error": "Invalid or empty relay_manifest.json"}, 1)

        # Validate ALL zip members before writing anything
        for nm in names:
            if nm.endswith("/"):
                continue
            _safe_member_path(dest, nm)

        extracted: list[str] = []
        for nm in names:
            if nm.endswith("/") or nm == MANIFEST_NAME:
                continue
            out_p = _safe_member_path(dest, nm)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(zf.read(nm))
            extracted.append(nm)

    # Verify SHA-256 of EVERY file declared in manifest
    mismatches: list[dict[str, Any]] = []
    for rel_path, meta in expected_files.items():
        p = _safe_member_path(dest, rel_path)
        if not p.exists():
            mismatches.append({"file": rel_path, "code": "MISSING_FILE"})
            continue
        actual_sha = common.sha256_file(p)
        expected_sha = str(meta.get("sha256", ""))
        if actual_sha != expected_sha:
            mismatches.append(
                {
                    "file": rel_path,
                    "code": "SHA256_MISMATCH",
                    "expected": expected_sha,
                    "actual": actual_sha,
                }
            )

    if mismatches:
        return (
            {
                "ok": False,
                "action": "unpack",
                "target_dir": str(dest),
                "verified": False,
                "mismatches": mismatches,
            },
            1,
        )

    return (
        {
            "ok": True,
            "action": "unpack",
            "bundle": str(bundle),
            "target_dir": str(dest),
            "verified": True,
            "restored_count": len(expected_files),
            "files": sorted(expected_files.keys()),
        },
        0,
    )


def action_capsule(workspace: Path, out_path: Path | None = None, max_bytes: int = 2000) -> tuple[str, dict[str, Any], int]:
    """Generate a compact plain-text handoff capsule strictly <= max_bytes (default 2,000 UTF-8 bytes)."""
    ws = workspace.resolve()
    state = common.load_state(ws)
    spec = common.load_spec(ws) if (common.control_dir(ws) / "study_spec.yaml").exists() else {}

    # Optional compact factsheet metrics preview
    top_metrics: dict[str, Any] = {}
    fs_path = ws / "04_analysis" / "factsheet.json"
    if fs_path.exists():
        try:
            fs = json.loads(fs_path.read_text(encoding="utf-8"))
            for k, v in list((fs.get("metrics") or {}).items())[:8]:
                top_metrics[str(k)] = v.get("display", v.get("value")) if isinstance(v, dict) else v
        except Exception:
            pass

    audit_summary: dict[str, Any] | None = None
    audit_path = ws / "04_analysis" / "audit_report.json"
    if audit_path.exists():
        try:
            ar = json.loads(audit_path.read_text(encoding="utf-8"))
            audit_summary = {
                "passed": ar.get("passed"),
                "iso": ar.get("isolation_level"),
                "v": (ar.get("summary") or {}).get("violation_count", 0),
            }
        except Exception:
            pass

    payload: dict[str, Any] = {
        "capsule": "quant-relay-v1.2",
        "ts": common.utc_now_iso(),
        "study": state.get("study_id"),
        "domain": state.get("domain"),
        "mode": state.get("mode"),
        "track": state.get("track"),
        "tier": state.get("tier"),
        "stage": state.get("current_stage"),
        "approved": bool(state.get("spec_approved")),
        "spec_sha": (state.get("spec_sha256") or "")[:16],
        "n_eff": state.get("n_eff"),
        "stat_tier": state.get("stat_tier"),
        "audit_mode": state.get("audit_mode"),
        "stale": bool(state.get("stale")),
        "ref_lock": state.get("reference_version_lock") or {},
        "question": str(spec.get("decision_question", ""))[:160],
        "audit": audit_summary,
        "metrics": top_metrics,
    }

    def _encode_capsule(obj: dict[str, Any]) -> str:
        compact_json = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        return f"```quant-relay-capsule\n{compact_json}\n```"

    text = _encode_capsule(payload)

    # Progressively trim optional fields so UTF-8 byte length is GUARANTEED <= max_bytes
    while len(text.encode("utf-8")) > max_bytes:
        if payload.get("metrics"):
            # Drop one metric at a time
            last_k = list(payload["metrics"].keys())[-1]
            del payload["metrics"][last_k]
        elif payload.get("ref_lock"):
            last_k = list(payload["ref_lock"].keys())[-1]
            del payload["ref_lock"][last_k]
        elif len(str(payload.get("question", ""))) > 40:
            payload["question"] = str(payload["question"])[: max(0, len(str(payload["question"])) - 30)]
        elif "question" in payload:
            del payload["question"]
        elif "metrics" in payload:
            del payload["metrics"]
        elif "ref_lock" in payload:
            del payload["ref_lock"]
        else:
            break
        text = _encode_capsule(payload)

    byte_len = len(text.encode("utf-8"))
    if byte_len > max_bytes:
        return (
            "",
            {"ok": False, "action": "capsule", "error": f"Unable to fit capsule within {max_bytes} bytes (got {byte_len})"},
            1,
        )

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")

    return text, {"ok": True, "action": "capsule", "bytes": byte_len, "max_bytes": max_bytes}, 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Ephemeral Relay Snapshot Packer / Unpacker / <=2KB State Capsule Generator."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory (source for pack/capsule, default dest for unpack)")
    p.add_argument("--action", choices=("pack", "unpack", "capsule"), required=True, help="Relay action")
    p.add_argument("--out", default=None, help="Output zip path (pack), target directory (unpack), or text file (capsule)")
    p.add_argument("--bundle", default=None, help="[unpack] Path to relay_snapshot.zip bundle")
    p.add_argument("--max-bytes", type=int, default=2000, help="[capsule] Strict UTF-8 byte ceiling (default: 2000)")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ws = Path(args.workspace)
    try:
        if args.action == "pack":
            res, code = action_pack(ws, Path(args.out) if args.out else None)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return code
        if args.action == "unpack":
            if not args.bundle:
                raise ValueError("--bundle <zip> is required for --action unpack")
            dest = Path(args.out) if args.out else ws
            res, code = action_unpack(dest, Path(args.bundle))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return code
        # capsule
        capsule_text, meta, code = action_capsule(
            ws, out_path=Path(args.out) if args.out else None, max_bytes=args.max_bytes
        )
        if code != 0:
            print(json.dumps(meta, ensure_ascii=False, indent=2), file=sys.stderr)
            return code
        print(capsule_text)
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "action": args.action, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
