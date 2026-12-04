#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ephemeral Relay Packer & State Capsule Exporter (pack_relay.py) — L0 Pure Python Stdlib.

Supports cross-session zero-history verification in ephemeral cloud sandboxes:
  - pack:    Bundles `_control/`, `02_mappings/`, `03_aligned/reconciliation_bridge.json`,
             `04_analysis/factsheet.json`, `04_analysis/audit_report.json`, `05_delivery/report.md`,
             `05_delivery/report.tpl.md`, and `05_delivery/report.html` (whichever exist)
             plus a per-file SHA-256 `relay_manifest.json` into `relay_snapshot.zip`.
  - unpack:  Verifies optional out-of-band `--expected-bundle-sha256`, extracts into a temporary staging
             directory with streaming zip-bomb ceilings (100MB total, 100x compression ratio), rejects
             Zip-Slip paths and ANY undeclared member outside `relay_manifest.json`, verifies per-file
             SHA-256 against `relay_manifest.json`, and atomically swaps files into the target directory
             only after all checks pass.
  - capsule: Exports a compact plain-text state handoff capsule strictly <= 2,000 UTF-8 bytes
             with formatted core metric summaries.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import common  # noqa: E402
import compile_report  # noqa: E402
import constants  # noqa: E402

MANIFEST_NAME = constants.RELAY_MANIFEST_NAME


def _collect_relay_files(ws: Path) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        rp = p.resolve()
        if rp not in seen and rp.is_file():
            seen.add(rp)
            files.append(p)

    for folder in ("_control", "02_mappings"):
        d = ws / folder
        if d.exists() and d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file():
                    if folder == "_control" and p.name == MANIFEST_NAME:
                        continue
                    _add(p)

    for rel in (
        "03_aligned/reconciliation_bridge.json",
        "04_analysis/factsheet.json",
        "04_analysis/audit_report.json",
        "05_delivery/report.md",
        "05_delivery/report.tpl.md",
        "05_delivery/report.html",
    ):
        cand = ws / rel
        if cand.exists() and cand.is_file():
            _add(cand)
    return files


def action_pack(workspace: Path, out_zip: Path | None = None) -> tuple[dict[str, Any], int]:
    ws = workspace.resolve()
    files = _collect_relay_files(ws)
    if not files:
        return (
            common.format_error_payload(
                f"No relayable control/analysis files found in {ws}",
                next_step="Initialize workspace with init_study.py and generate analysis artifacts before packing.",
                action="pack",
            ),
            1,
        )

    target_zip = (out_zip or (ws / "relay_snapshot.zip")).resolve()
    target_zip.parent.mkdir(parents=True, exist_ok=True)

    manifest_entries: dict[str, dict[str, Any]] = {}
    for p in files:
        rel = p.relative_to(ws).as_posix()
        manifest_entries[rel] = {
            "sha256": common.sha256_file(p),
            "size_bytes": p.stat().st_size,
        }

    manifest = {
        "schema_version": constants.SCHEMA_VERSION,
        "packed_at": common.utc_now_iso(),
        "study_id": ws.name,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            rel = p.relative_to(ws).as_posix()
            zf.write(p, arcname=rel)
        zf.writestr(MANIFEST_NAME, manifest_bytes)

    bundle_sha = common.sha256_file(target_zip)
    return (
        {
            "ok": True,
            "action": "pack",
            "bundle": str(target_zip),
            "bundle_size_bytes": target_zip.stat().st_size,
            "bundle_sha256": bundle_sha,
            "file_count": len(manifest_entries),
            "files": sorted(manifest_entries.keys()),
            "next_step": f"Transfer {target_zip.name} and record out-of-band SHA-256 ({bundle_sha}) for unpack --expected-bundle-sha256.",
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


def _stream_extract_member(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    out_path: Path,
    total_written_so_far: int,
) -> int:
    """Stream-extract a single zip member while enforcing total size (100MB) & compression ratio (100x) ceilings."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    member_written = 0
    comp_size = max(info.compress_size, 1)

    with zf.open(info, "r") as src, out_path.open("wb") as dst:
        while True:
            chunk = src.read(constants.RELAY_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            member_written += len(chunk)
            running_total = total_written_so_far + member_written
            if running_total > constants.RELAY_MAX_UNCOMPRESSED_BYTES:
                raise ValueError(
                    f"ZIP_BOMB_DETECTED: uncompressed payload exceeds {constants.RELAY_MAX_UNCOMPRESSED_BYTES} bytes limit"
                )
            if member_written >= constants.RELAY_RATIO_CHECK_MIN_BYTES:
                ratio = member_written / comp_size
                if ratio > constants.RELAY_MAX_COMPRESSION_RATIO:
                    raise ValueError(
                        f"ZIP_BOMB_DETECTED: member {info.filename!r} compression ratio {ratio:.1f}x "
                        f"exceeds {constants.RELAY_MAX_COMPRESSION_RATIO:.0f}x limit"
                    )
            dst.write(chunk)
    return member_written


def _commit_staged_files(stage_dir: Path, dest_dir: Path, rel_paths: list[str]) -> None:
    """Atomically move verified staged files into destination directory."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for rel in rel_paths:
        src = _safe_member_path(stage_dir, rel)
        dst = _safe_member_path(dest_dir, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(src), str(dst))


def action_unpack(
    target_dir: Path,
    bundle_zip: Path,
    expected_bundle_sha256: str | None = None,
    allow_unverified: bool = False,
) -> tuple[dict[str, Any], int]:
    dest = target_dir.resolve()
    bundle = bundle_zip.resolve()
    if not bundle.exists() or not bundle.is_file():
        return (
            common.format_error_payload(
                f"Bundle zip not found: {bundle}",
                next_step="Provide a valid relay_snapshot.zip via --bundle <path>.",
                code="BUNDLE_NOT_FOUND",
                action="unpack",
            ),
            1,
        )

    actual_bundle_sha = common.sha256_file(bundle)
    warnings: list[str] = []
    if expected_bundle_sha256:
        exp_clean = expected_bundle_sha256.strip().lower()
        if actual_bundle_sha.lower() != exp_clean:
            return (
                common.format_error_payload(
                    f"Out-of-band bundle SHA-256 mismatch: expected {exp_clean}, got {actual_bundle_sha}",
                    next_step="Re-transfer relay_snapshot.zip from the trusted source; do not unpack a tampered archive.",
                    code="BUNDLE_SHA256_MISMATCH",
                    action="unpack",
                    expected_bundle_sha256=exp_clean,
                    actual_bundle_sha256=actual_bundle_sha,
                    verified=False,
                ),
                1,
            )
    elif not allow_unverified:
        return (
            common.format_error_payload(
                "Missing --expected-bundle-sha256 for out-of-band integrity verification.",
                next_step=(
                    "Pass `--expected-bundle-sha256 <bundle_sha256>` printed by `pack_relay.py --action pack` "
                    "(or pass `--allow-unverified` explicitly for local non-adversarial testing only)."
                ),
                code="BUNDLE_SHA256_REQUIRED",
                action="unpack",
                actual_bundle_sha256=actual_bundle_sha,
                verified=False,
            ),
            1,
        )
    else:
        warnings.append("Unpacking without out-of-band --expected-bundle-sha256 because --allow-unverified was passed.")

    # Create staging temp dir next to dest (same filesystem for atomic os.replace)
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=".relay_unpack_", dir=str(dest.parent)))

    try:
        with zipfile.ZipFile(bundle, "r") as zf:
            infos = zf.infolist()
            names = [zi.filename for zi in infos]

            # Reject duplicate member names inside zip archive
            seen_names: set[str] = set()
            dup_names: list[str] = []
            for nm in names:
                if nm in seen_names and nm not in dup_names:
                    dup_names.append(nm)
                seen_names.add(nm)
            if dup_names:
                return (
                    common.format_error_payload(
                        f"Archive contains duplicate zip member name(s): {dup_names}",
                        next_step="Reject ambiguous/crafted archive and re-pack cleanly via pack_relay.py --action pack.",
                        code="DUPLICATE_ZIP_MEMBER",
                        action="unpack",
                        duplicate_members=dup_names,
                        verified=False,
                    ),
                    1,
                )

            if MANIFEST_NAME not in names:
                return (
                    common.format_error_payload(
                        f"Missing {MANIFEST_NAME} in relay bundle",
                        next_step="Re-pack the workspace using `pack_relay.py --action pack`.",
                        code="MISSING_MANIFEST",
                        action="unpack",
                        verified=False,
                    ),
                    1,
                )

            # Pre-flight header size & ratio check against zip bombs
            declared_total = 0
            for zi in infos:
                if zi.is_dir():
                    continue
                _safe_member_path(stage_dir, zi.filename)
                declared_total += zi.file_size
                if declared_total > constants.RELAY_MAX_UNCOMPRESSED_BYTES:
                    return (
                        common.format_error_payload(
                            f"ZIP_BOMB_DETECTED: declared archive size {declared_total} exceeds {constants.RELAY_MAX_UNCOMPRESSED_BYTES} bytes",
                            next_step="Inspect the archive; refuse to unpack oversized bundles.",
                            code="ZIP_BOMB_DETECTED",
                            action="unpack",
                            verified=False,
                        ),
                        1,
                    )
                if zi.file_size >= constants.RELAY_RATIO_CHECK_MIN_BYTES:
                    ratio = zi.file_size / max(zi.compress_size, 1)
                    if ratio > constants.RELAY_MAX_COMPRESSION_RATIO:
                        return (
                            common.format_error_payload(
                                f"ZIP_BOMB_DETECTED: member {zi.filename!r} declared compression ratio {ratio:.1f}x > {constants.RELAY_MAX_COMPRESSION_RATIO:.0f}x",
                                next_step="Inspect the archive; refuse to unpack suspiciously high-ratio bundles.",
                                code="ZIP_BOMB_DETECTED",
                                action="unpack",
                                verified=False,
                            ),
                            1,
                        )

            manifest_info = zf.getinfo(MANIFEST_NAME)
            if manifest_info.file_size > constants.RELAY_MAX_MANIFEST_BYTES:
                return (
                    common.format_error_payload(
                        f"{MANIFEST_NAME} exceeds {constants.RELAY_MAX_MANIFEST_BYTES} bytes",
                        next_step="Verify relay_manifest.json is a valid small JSON manifest.",
                        code="MANIFEST_TOO_LARGE",
                        action="unpack",
                        verified=False,
                    ),
                    1,
                )
            manifest_raw_bytes = zf.read(MANIFEST_NAME)
            manifest = json.loads(manifest_raw_bytes.decode("utf-8"))
            expected_files = manifest.get("files") or {}
            if not isinstance(expected_files, dict) or not expected_files:
                return (
                    common.format_error_payload(
                        "Invalid or empty relay_manifest.json",
                        next_step="Re-pack using `pack_relay.py --action pack`.",
                        code="INVALID_MANIFEST",
                        action="unpack",
                        verified=False,
                    ),
                    1,
                )

            # Reject ANY undeclared zip member outside relay_manifest.json!
            actual_members = {zi.filename for zi in infos if not zi.is_dir() and zi.filename != MANIFEST_NAME}
            declared_members = set(expected_files.keys())
            extra_members = sorted(actual_members - declared_members)
            if extra_members:
                return (
                    common.format_error_payload(
                        f"Bundle contains {len(extra_members)} undeclared member(s) outside {MANIFEST_NAME}: {extra_members}",
                        next_step="Reject tampered/injected archive and re-pack cleanly via pack_relay.py --action pack.",
                        code="UNDECLARED_ZIP_MEMBERS",
                        action="unpack",
                        extra_members=extra_members,
                        verified=False,
                    ),
                    1,
                )

            # Stream-extract all declared members into isolated staging dir
            total_written = 0
            for zi in infos:
                if zi.is_dir() or zi.filename == MANIFEST_NAME:
                    continue
                out_p = _safe_member_path(stage_dir, zi.filename)
                total_written += _stream_extract_member(zf, zi, out_p, total_written)

        # Verify SHA-256 of EVERY declared file inside staging dir BEFORE touching dest!
        mismatches: list[dict[str, Any]] = []
        for rel_path, meta in expected_files.items():
            p = _safe_member_path(stage_dir, rel_path)
            if not p.exists():
                mismatches.append({"file": rel_path, "code": "MISSING_FILE"})
                continue
            actual_sha = common.sha256_file(p)
            expected_sha = str((meta or {}).get("sha256", ""))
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
                common.format_error_payload(
                    f"Manifest integrity check failed on {len(mismatches)} file(s); destination left untouched.",
                    next_step="Re-transfer an untampered relay_snapshot.zip and verify with --expected-bundle-sha256.",
                    code="MANIFEST_SHA256_MISMATCH",
                    action="unpack",
                    target_dir=str(dest),
                    verified=False,
                    mismatches=mismatches,
                ),
                1,
            )

        # Persist _control/relay_manifest.json inside staging so check_stale & verify_factsheet_v2
        # auto-detect ephemeral relay verification mode cleanly (raw 00_raw/* intentionally omitted).
        rel_files_to_commit = sorted(expected_files.keys())
        manifest_ctrl_rel = f"_control/{MANIFEST_NAME}"
        manifest_ctrl_stage = _safe_member_path(stage_dir, manifest_ctrl_rel)
        manifest_ctrl_stage.parent.mkdir(parents=True, exist_ok=True)
        manifest_ctrl_stage.write_bytes(manifest_raw_bytes)
        if manifest_ctrl_rel not in rel_files_to_commit:
            rel_files_to_commit.append(manifest_ctrl_rel)

        # All checks passed -> atomically move staged files into dest
        _commit_staged_files(stage_dir, dest, rel_files_to_commit)

        res: dict[str, Any] = {
            "ok": True,
            "action": "unpack",
            "bundle": str(bundle),
            "bundle_sha256": actual_bundle_sha,
            "out_of_band_verified": bool(expected_bundle_sha256),
            "target_dir": str(dest),
            "relay_manifest_marker": manifest_ctrl_rel,
            "verified": True,
            "restored_count": len(expected_files),
            "files": sorted(expected_files.keys()),
        }
        if warnings:
            res["warnings"] = warnings
        return res, 0
    except ValueError as exc:
        code = "ZIP_BOMB_DETECTED" if "ZIP_BOMB_DETECTED" in str(exc) else "UNSAFE_RELAY_BUNDLE"
        return (
            common.format_error_payload(
                str(exc),
                next_step="Inspect or re-generate relay_snapshot.zip from a trusted workspace.",
                code=code,
                action="unpack",
                verified=False,
            ),
            1,
        )
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def _extract_capsule_metrics(ws: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Extract concise real metrics summary from factsheet.json (falling back to state eda/gate summary)."""
    top_metrics: dict[str, Any] = {}
    fs_path = ws / "04_analysis" / "factsheet.json"
    if fs_path.exists():
        try:
            fs = json.loads(fs_path.read_text(encoding="utf-8-sig"))
            for k, v in list((fs.get("metrics") or {}).items())[:8]:
                try:
                    top_metrics[str(k)] = compile_report.format_metric_value(v)
                except Exception:
                    top_metrics[str(k)] = v.get("display", v.get("value")) if isinstance(v, dict) else v
        except Exception:
            pass
    if not top_metrics:
        eda = state.get("eda_summary") or {}
        if isinstance(eda, dict):
            if eda.get("valid_rows") is not None:
                top_metrics["valid_rows"] = eda["valid_rows"]
            if eda.get("rejected_rows") is not None:
                top_metrics["rejected_rows"] = eda["rejected_rows"]
        if state.get("n_eff") is not None:
            top_metrics["n_eff"] = state["n_eff"]
    return top_metrics


def action_capsule(
    workspace: Path,
    out_path: Path | None = None,
    max_bytes: int = constants.CAPSULE_DEFAULT_MAX_BYTES,
) -> tuple[str, dict[str, Any], int]:
    """Generate a compact plain-text handoff capsule strictly <= max_bytes (default 2,000 UTF-8 bytes)."""
    ws = workspace.resolve()
    state = common.load_state(ws)
    spec = common.load_spec(ws) if (common.control_dir(ws) / "study_spec.yaml").exists() else {}

    top_metrics = _extract_capsule_metrics(ws, state)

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
        "capsule": f"quant-relay-v{constants.SCHEMA_VERSION}",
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

    while len(text.encode("utf-8")) > max_bytes:
        if payload.get("ref_lock"):
            last_k = list(payload["ref_lock"].keys())[-1]
            del payload["ref_lock"][last_k]
        elif len(str(payload.get("question", ""))) > 40:
            payload["question"] = str(payload["question"])[: max(0, len(str(payload["question"])) - 30)]
        elif payload.get("metrics") and len(payload["metrics"]) > 1:
            last_k = list(payload["metrics"].keys())[-1]
            del payload["metrics"][last_k]
        elif "question" in payload:
            del payload["question"]
        elif "ref_lock" in payload:
            del payload["ref_lock"]
        elif payload.get("metrics"):
            last_k = list(payload["metrics"].keys())[-1]
            del payload["metrics"][last_k]
        elif "metrics" in payload:
            del payload["metrics"]
        else:
            break
        text = _encode_capsule(payload)

    byte_len = len(text.encode("utf-8"))
    if byte_len > max_bytes:
        return (
            "",
            common.format_error_payload(
                f"Unable to fit capsule within {max_bytes} bytes (got {byte_len})",
                next_step="Increase --max-bytes or shorten study_id/reference_version_lock.",
                action="capsule",
            ),
            1,
        )

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")

    return text, {"ok": True, "action": "capsule", "bytes": byte_len, "max_bytes": max_bytes}, 0


def render_summary(action: str, res: dict[str, Any]) -> str:
    status = "OK" if res.get("ok") else "FAIL"
    if action == "pack":
        return (
            f"[RELAY PACK {status}] files={res.get('file_count')} size={res.get('bundle_size_bytes')}B "
            f"bundle_sha256={res.get('bundle_sha256', '')} bundle={res.get('bundle')}"
        )
    if action == "unpack":
        if res.get("ok"):
            return (
                f"[RELAY UNPACK OK] restored={res.get('restored_count')} oob_verified={res.get('out_of_band_verified')} "
                f"target={res.get('target_dir')}"
            )
        return f"[RELAY UNPACK FAIL] {res.get('code')}: {res.get('error')}\n  next_step: {res.get('next_step', '')}"
    return f"[RELAY CAPSULE {status}] bytes={res.get('bytes')}/{res.get('max_bytes')}"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Ephemeral Relay Snapshot Packer / Safe Unpacker / <=2KB State Capsule Generator."
    )
    p.add_argument("--workspace", required=True, help="Workspace directory (source for pack/capsule, default dest for unpack)")
    p.add_argument("--action", choices=("pack", "unpack", "capsule"), required=True, help="Relay action")
    p.add_argument("--out", default=None, help="Output zip path (pack), target directory (unpack), or text file (capsule)")
    p.add_argument("--bundle", default=None, help="[unpack] Path to relay_snapshot.zip bundle")
    p.add_argument(
        "--expected-bundle-sha256",
        default=None,
        help="[unpack] Required out-of-band SHA-256 digest of relay_snapshot.zip (unless --allow-unverified is passed)",
    )
    p.add_argument(
        "--allow-unverified",
        action="store_true",
        help="[unpack] Explicitly allow unpacking without --expected-bundle-sha256 (for local non-adversarial testing only)",
    )
    p.add_argument(
        "--max-bytes",
        type=int,
        default=constants.CAPSULE_DEFAULT_MAX_BYTES,
        help=f"[capsule] Strict UTF-8 byte ceiling (default: {constants.CAPSULE_DEFAULT_MAX_BYTES})",
    )
    p.add_argument("--summary", action="store_true", help="Print concise summary instead of full JSON (pack/unpack)")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ws = Path(args.workspace)
    try:
        if args.action == "pack":
            res, code = action_pack(ws, Path(args.out) if args.out else None)
            print(render_summary("pack", res) if args.summary else json.dumps(res, ensure_ascii=False, indent=2))
            return code
        if args.action == "unpack":
            if not args.bundle:
                raise ValueError("--bundle <zip> is required for --action unpack")
            dest = Path(args.out) if args.out else ws
            res, code = action_unpack(
                dest,
                Path(args.bundle),
                expected_bundle_sha256=args.expected_bundle_sha256,
                allow_unverified=args.allow_unverified,
            )
            print(render_summary("unpack", res) if args.summary else json.dumps(res, ensure_ascii=False, indent=2))
            return code
        capsule_text, meta, code = action_capsule(
            ws, out_path=Path(args.out) if args.out else None, max_bytes=args.max_bytes
        )
        if code != 0:
            print(json.dumps(meta, ensure_ascii=False, indent=2), file=sys.stderr)
            return code
        print(render_summary("capsule", meta) if args.summary else capsule_text)
        return 0
    except Exception as exc:
        err = common.format_error_payload(
            str(exc),
            next_step="Verify --workspace and --bundle (for unpack) paths; run with --help to inspect required options.",
            action=args.action,
        )
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
