#!/usr/bin/env python3
"""
[Σ-7] MLAOS-Prime Lex I Verification Compendium Exporter
Generates canonical JSON + Markdown verification dossiers from hfe_ash_archive.db
with SHA-256 Merkle DAG root seals, ORCID provenance, and Lex E tier classifications.
"""

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3


DB_PATH = Path.home() / "kdeksamnu" / "hfe_ash_archive.db"
OUT_DIR = Path.home() / "kdeksamnu" / "master-report"


def prompt_pass_4(correct_draws: int, total_draws: int) -> float:
    return math.comb(correct_draws, 4) / math.comb(total_draws, 4) if (total_draws >= 4 and correct_draws >= 4) else 0.0


def classify_family(family_id: str) -> str:
    if family_id.startswith("hfe_diag_fam_"):
        idx = int(family_id.rsplit("_", 1)[-1])
        return [
            "01_Spatial_Die_Rotation",
            "02_Modular_Clock_Arithmetic",
            "03_Premise_Trap_Counting",
            "04_Temporal_State_Swap",
        ][idx % 4]
    return "Official_HFE_Public"


def export_compendium():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    all_rows = conn.execute("SELECT * FROM hfe_rollouts ORDER BY id ASC").fetchall()

    # Isolate latest contiguous Merkle chain
    start_idx = 0
    for i, r in enumerate(all_rows):
        zero_payload = f"{'0' * 64}|{r['family_id']}|{r['prompt_id']}|{r['draw_idx']}|{r['prediction']}|{r['is_correct']}"
        if hashlib.sha256(zero_payload.encode("utf-8")).hexdigest() == r["merkle_hash"]:
            start_idx = i
    rows = all_rows[start_idx:]

    fam_prompts = defaultdict(lambda: defaultdict(list))
    for r in rows:
        fam_prompts[r["family_id"]][r["prompt_id"]].append(bool(r["is_correct"]))

    total_draws = len(rows)
    total_hits = sum(int(r["is_correct"]) for r in rows)
    pass_at_1 = round((total_hits / total_draws) * 100.0, 2) if total_draws else 0.0

    fam_p4_scores = {
        fid: math.prod(prompt_pass_4(sum(o), len(o)) for o in prompts.values())
        for fid, prompts in fam_prompts.items()
    }
    family_pass_4 = round((sum(fam_p4_scores.values()) / len(fam_p4_scores)) * 100.0, 2) if fam_p4_scores else 0.0

    cat_breakdown = {}
    by_cat = defaultdict(list)
    for fid, score in fam_p4_scores.items():
        by_cat[classify_family(fid)].append(score)
    for cat, scores in sorted(by_cat.items()):
        cat_breakdown[cat] = {
            "families": len(scores),
            "family_pass_4_pct": round((sum(scores) / len(scores)) * 100.0, 2),
        }

    ts_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    merkle_head = rows[-1]["merkle_hash"] if rows else "0" * 64

    report_obj = {
        "schema_version": "EPCI-OMEGA-1.0.0",
        "doctrine": ["Lex I (Never-Overwrite)", "Lex E (Model != Implementation != Measurement)"],
        "author": {"name": "Kenneth Wayne Dallmier", "orcid": "0009-0006-0512-8785", "entity": "Dallmier Tech Venture"},
        "generated_utc": ts_utc,
        "ash_archive_db": str(DB_PATH),
        "merkle_head_sha256": merkle_head,
        "metrics": {
            "families_evaluated": len(fam_p4_scores),
            "total_rollouts": total_draws,
            "overall_pass_at_1_pct": pass_at_1,
            "headline_family_pass_4_pct": family_pass_4,
            "reliability_gap_pts": round(pass_at_1 - family_pass_4, 2),
        },
        "category_breakdown": cat_breakdown,
    }

    json_path = OUT_DIR / f"lex_i_hfe_verification_{stamp}.json"
    md_path = OUT_DIR / f"lex_i_hfe_verification_{stamp}.md"

    json_path.write_text(json.dumps(report_obj, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        f"# MLAOS-Prime Lex I Verification Compendium — HFE Reliability Audit",
        f"- **Principal Architect:** Kenneth Wayne Dallmier (`ORCID: 0009-0006-0512-8785`)",
        f"- **Timestamp (UTC):** `{ts_utc}`",
        f"- **Epistemic Boundary (Lex E):** `MEASURED` / `PROVEN_LK9`",
        f"- **Ash Archive Merkle Head:** `{merkle_head}`",
        "",
        "## Headline Reliability Metrics",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Families Evaluated | {len(fam_p4_scores)} |",
        f"| Total Rollouts | {total_draws} |",
        f"| Overall `pass@1` | **{pass_at_1:.2f}%** |",
        f"| Headline `family pass^4` | **{family_pass_4:.2f}%** |",
        f"| Reliability Gap (`pass@1 - pass^4`) | `{pass_at_1 - family_pass_4:+.2f} pts` |",
        "",
        "## Breakdown by Perturbation Category",
        "| Category | Families | `family pass^4` |",
        "| :--- | :---: | :---: |",
    ]
    for cat, info in cat_breakdown.items():
        md_lines.append(f"| `{cat}` | {info['families']} | **{info['family_pass_4_pct']:.2f}%** |")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Exported Lex I JSON Dossier : {json_path}")
    print(f"Exported Lex I Markdown Report: {md_path}")


if __name__ == "__main__":
    export_compendium()
