#!/usr/bin/env python3
"""
[Σ-7] MLAOS-Prime Lex I Ash Archive Auditor for Humanity's First Exam (HFE)
Computes exact pass@1, prompt pass^4, and family pass^4 segmented by:
  1. Overall Ledger Summary & SHA-256 Merkle Chain Verification
  2. Family Category / Archetype (Spatial Die, Modular Clock, Premise Counting, State Swap, or Official IDs)
  3. Perturbation Variant Index (v0 Seed, v1 Entity Swap, v2 Clause Reorder, v3 Premise Trap)
  4. Failing Family Diagnostic Roster (families where family pass^4 < 1.0)
"""

from collections import defaultdict
import hashlib
import math
from pathlib import Path
import sqlite3
import sys


DB_PATH = Path.home() / "kdeksamnu" / "hfe_ash_archive.db"


def prompt_pass_4(correct_draws: int, total_draws: int) -> float:
    """Hypergeometric probability that 4 draws without replacement all succeed."""
    if total_draws < 4 or correct_draws < 4:
        return 0.0
    return math.comb(correct_draws, 4) / math.comb(total_draws, 4)


def classify_family(family_id: str) -> str:
    """Maps diagnostic family indices or official HFE IDs to human-readable categories."""
    if family_id.startswith("hfe_diag_fam_"):
        try:
            idx = int(family_id.rsplit("_", 1)[-1])
            categories = [
                "01_Spatial_Die_Rotation",
                "02_Modular_Clock_Arithmetic",
                "03_Premise_Trap_Counting",
                "04_Temporal_State_Swap",
            ]
            return categories[idx % 4]
        except ValueError:
            return "Diagnostic_Other"
    if family_id == "fam_die_01":
        return "00_DryRun_Die_Probe"
    return "Official_HFE_Public"


def verify_merkle_chain(rows: list[sqlite3.Row]) -> tuple[bool, int]:
    """Audits sequential SHA-256 hash linkage across recorded rollouts."""
    prev_hash = "0" * 64
    broken_at = -1
    for r in rows:
        payload = f"{prev_hash}|{r['family_id']}|{r['prompt_id']}|{r['draw_idx']}|{r['prediction']}|{r['is_correct']}"
        expected = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        if expected != r["merkle_hash"]:
            # Reset chain check if multiple runs were appended to the same DB
            payload_reset = f"{'0' * 64}|{r['family_id']}|{r['prompt_id']}|{r['draw_idx']}|{r['prediction']}|{r['is_correct']}"
            if hashlib.sha256(payload_reset.encode("utf-8")).hexdigest() != r["merkle_hash"]:
                broken_at = r["id"]
                return False, broken_at
        prev_hash = r["merkle_hash"]
    return True, -1


def audit_archive(db_path: Path = DB_PATH, latest_run_only: bool = True):
    if not db_path.exists():
        print(f"Database not found at {db_path}")
        sys.exit(1)

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    all_rows = conn.execute("SELECT * FROM hfe_rollouts ORDER BY id ASC").fetchall()
    if not all_rows:
        print("No rollouts recorded in hfe_ash_archive.db yet.")
        return

    chain_ok, broken_id = verify_merkle_chain(all_rows)

    # Optionally isolate the most recent evaluation batch (by detecting hash-chain reset points)
    if latest_run_only:
        start_idx = 0
        for i, r in enumerate(all_rows):
            zero_payload = f"{'0' * 64}|{r['family_id']}|{r['prompt_id']}|{r['draw_idx']}|{r['prediction']}|{r['is_correct']}"
            if hashlib.sha256(zero_payload.encode("utf-8")).hexdigest() == r["merkle_hash"]:
                start_idx = i
        rows = all_rows[start_idx:]
    else:
        rows = all_rows

    # Structure: family_id -> prompt_id -> list[bool]
    fam_prompts: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    # Structure: variant_idx -> prompt_id -> list[bool]
    var_prompts: dict[int, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    # Sample predictions for diagnostics
    sample_info: dict[tuple[str, str], tuple[int, str, str]] = {}

    for r in rows:
        fid = r["family_id"]
        pid = r["prompt_id"]
        v_idx = int(r["variant_idx"])
        ok = bool(r["is_correct"])

        fam_prompts[fid][pid].append(ok)
        var_prompts[v_idx][pid].append(ok)
        sample_info[(fid, pid)] = (v_idx, r["prediction"], r["ground_truth"])

    # --- 1. OVERALL METRICS ---
    total_draws = len(rows)
    total_hits = sum(int(r["is_correct"]) for r in rows)
    overall_pass_at_1 = (total_hits / total_draws) * 100.0

    fam_p4_map: dict[str, float] = {}
    for fid, prompts in fam_prompts.items():
        fam_p4_map[fid] = math.prod(prompt_pass_4(sum(o), len(o)) for o in prompts.values())

    overall_fam_pass_4 = (sum(fam_p4_map.values()) / len(fam_p4_map)) * 100.0
    gap = overall_pass_at_1 - overall_fam_pass_4

    print("=" * 76)
    print(f"MLAOS-PRIME HFE ASH ARCHIVE AUDIT ({'LATEST BATCH' if latest_run_only else 'ALL ROWS'})")
    print("=" * 76)
    print(f"Database Path       : {db_path}")
    print(f"Merkle DAG Integrity: {'VERIFIED (INTACT)' if chain_ok else f'BREACH AT ROW {broken_id}'}")
    print(f"Total Rollouts      : {total_draws} ({len(fam_p4_map)} families)")
    print(f"Overall pass@1      : {overall_pass_at_1:6.2f}%")
    print(f"Family pass^4 (HFE) : {overall_fam_pass_4:6.2f}%   [Reliability Gap: {gap:+.2f} pts]")
    print("=" * 76)

    # --- 2. BREAKDOWN BY FAMILY CATEGORY ---
    cat_stats = defaultdict(lambda: {"fams": [], "hits": 0, "draws": 0})
    for fid, p4 in fam_p4_map.items():
        cat = classify_family(fid)
        cat_stats[cat]["fams"].append(p4)
        for outcomes in fam_prompts[fid].values():
            cat_stats[cat]["hits"] += sum(outcomes)
            cat_stats[cat]["draws"] += len(outcomes)

    print("\n--- BREAKDOWN BY FAMILY CATEGORY ---")
    print(f"{'Category':<30} | {'Families':>8} | {'pass@1':>8} | {'Fam pass^4':>10} | {'Gap':>8}")
    print("-" * 76)
    for cat in sorted(cat_stats.keys()):
        st = cat_stats[cat]
        p1 = (st["hits"] / st["draws"]) * 100.0 if st["draws"] else 0.0
        fp4 = (sum(st["fams"]) / len(st["fams"])) * 100.0 if st["fams"] else 0.0
        print(f"{cat:<30} | {len(st['fams']):>8d} | {p1:>7.2f}% | {fp4:>9.2f}% | {p1 - fp4:>+7.2f}")

    # --- 3. BREAKDOWN BY PERTURBATION VARIANT INDEX ---
    variant_labels = {
        0: "v0 (Seed)",
        1: "v1 (Entity/Axis Swap)",
        2: "v2 (Clause Reorder)",
        3: "v3 (Premise Trap)",
    }
    print("\n--- BREAKDOWN BY PERTURBATION VARIANT INDEX ---")
    print(f"{'Variant':<24} | {'Prompts':>7} | {'pass@1':>8} | {'Prompt pass^4':>13} | {'Gap':>8}")
    print("-" * 76)
    for v_idx in sorted(var_prompts.keys()):
        pmap = var_prompts[v_idx]
        hits = sum(sum(o) for o in pmap.values())
        draws = sum(len(o) for o in pmap.values())
        p1 = (hits / draws) * 100.0 if draws else 0.0
        pp4 = (sum(prompt_pass_4(sum(o), len(o)) for o in pmap.values()) / len(pmap)) * 100.0
        label = variant_labels.get(v_idx, f"v{v_idx}")
        print(f"{label:<24} | {len(pmap):>7d} | {p1:>7.2f}% | {pp4:>12.2f}% | {p1 - pp4:>+7.2f}")

    # --- 4. FAILING FAMILIES ROSTER ---
    failing = [(fid, p4) for fid, p4 in sorted(fam_p4_map.items()) if p4 < 1.0]
    print(f"\n--- FAILING FAMILIES (family pass^4 < 100%): {len(failing)} ---")
    for fid, p4 in failing[:12]:
        print(f"  * {fid} [{classify_family(fid)}] -> family pass^4 = {p4 * 100:.1f}%")
        for pid, outcomes in sorted(fam_prompts[fid].items()):
            v_idx, pred, gt = sample_info[(fid, pid)]
            if sum(outcomes) < len(outcomes):
                print(f"      - {pid} (v{v_idx}): {sum(outcomes)}/{len(outcomes)} hits | Pred='{pred}' vs GT='{gt}'")


if __name__ == "__main__":
    use_all = "--all" in sys.argv
    audit_archive(latest_run_only=not use_all)
