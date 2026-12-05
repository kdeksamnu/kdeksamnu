import base64
import hashlib
import json
import math
import os
import sqlite3
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

MCP_ENDPOINT = "http://127.0.0.1:8765/mcp"
MCP_TOKEN = os.getenv("MLAOS_MCP_TOKEN", "dev-sovereign-token")

def init_ash_archive(db_path: str = "hfe_ash_archive.db") -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hfe_rollouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp REAL NOT NULL,
            family_id TEXT NOT NULL,
            prompt_id TEXT NOT NULL,
            variant_idx INTEGER NOT NULL,
            draw_idx INTEGER NOT NULL,
            prediction TEXT NOT NULL,
            ground_truth TEXT NOT NULL,
            is_correct INTEGER NOT NULL,
            state_handle TEXT,
            merkle_hash TEXT NOT NULL
        )
    """)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(hfe_rollouts)").fetchall()}
    if "state_handle" not in cols:
        conn.execute("ALTER TABLE hfe_rollouts ADD COLUMN state_handle TEXT DEFAULT ''")
    conn.commit()
    return conn

def log_rollout(conn: sqlite3.Connection, prev_hash: str, row: dict) -> str:
    payload = f"{prev_hash}|{row['family_id']}|{row['prompt_id']}|{row['draw_idx']}|{row['prediction']}|{row['is_correct']}"
    merkle_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    conn.execute(
        """INSERT INTO hfe_rollouts
           (timestamp, family_id, prompt_id, variant_idx, draw_idx, prediction, ground_truth, is_correct, state_handle, merkle_hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            time.time(),
            row["family_id"],
            row["prompt_id"],
            row["variant_idx"],
            row["draw_idx"],
            row["prediction"],
            row["ground_truth"],
            int(row["is_correct"]),
            row.get("state_handle", ""),
            merkle_hash,
        ),
    )
    return merkle_hash

def run_mlaos_inference(prompt_text: str, image_path: str | None = None) -> tuple[str, str]:
    """Calls sovereign_inference_dispatch via MCP 2026-07-28 JSON-RPC 2.0 on 127.0.0.1:8765/mcp."""
    args = {
        "prompt": f"Answer concisely with only the final value or exact phrase.\n\n{prompt_text}",
        "tools_enabled": False,
    }
    if image_path and Path(image_path).exists():
        args["image_base64"] = base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")

    rpc_body = {
        "jsonrpc": "2.0",
        "id": int(time.time_ns() % 1_000_000),
        "method": "tools/call",
        "params": {
            "name": "sovereign_inference_dispatch",
            "arguments": args,
        },
    }

    req = urllib.request.Request(
        MCP_ENDPOINT,
        data=json.dumps(rpc_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {MCP_TOKEN}",
            "Mcp-Method": "tools/call",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        res = data.get("result", {})
        content = res.get("content", [{}])
        text = content[0].get("text", "") if content else ""
        handle = res.get("stateHandle", "")
        return text.strip(), handle

def prompt_pass_4(correct_draws: int, total_draws: int = 6) -> float:
    return math.comb(correct_draws, 4) / math.comb(total_draws, 4) if correct_draws >= 4 else 0.0

def evaluate_records(records: list[dict], draws_per_prompt: int = 6):
    conn = init_ash_archive()
    prev_hash = "0" * 64
    families = defaultdict(lambda: defaultdict(list))
    sample_outputs = []

    for item in records:
        fam_id = item["family_id"]
        pid = item["prompt_id"]
        v_idx = item.get("variant_idx", 0)
        gt = str(item["answer"]).strip().lower()

        for d in range(draws_per_prompt):
            pred, handle = run_mlaos_inference(item["prompt"], item.get("image_path"))
            correct = (pred.lower() == gt)
            families[fam_id][pid].append(correct)
            if d == 0:
                sample_outputs.append((pid, v_idx, pred, gt, handle))
            prev_hash = log_rollout(conn, prev_hash, {
                "family_id": fam_id,
                "prompt_id": pid,
                "variant_idx": v_idx,
                "draw_idx": d,
                "prediction": pred,
                "ground_truth": gt,
                "is_correct": correct,
                "state_handle": handle,
            })
    conn.commit()

    total_draws = sum(len(o) for p in families.values() for o in p.values())
    total_correct = sum(sum(o) for p in families.values() for o in p.values())
    fam_scores = [
        math.prod(prompt_pass_4(sum(o), len(o)) for o in prompts.values())
        for prompts in families.values()
    ]
    num_fams = len(families)
    pass_at_1 = (total_correct / total_draws * 100) if total_draws else 0.0
    fam_pass_4 = (sum(fam_scores) / num_fams * 100) if num_fams else 0.0

    print("=== ROLLOUT SAMPLES (DRAW 0) ===")
    for pid, v_idx, pred, gt, handle in sample_outputs:
        print(f"  {pid} (v{v_idx}) | Handle: {handle} | Pred: '{pred}' | Expected: '{gt}'")

    print("\n=== HFE BENCHMARK SUMMARY ===")
    print(f"Families Evaluated : {num_fams}")
    print(f"Overall pass@1     : {pass_at_1:.2f}%")
    print(f"Family pass^4 (HFE): {fam_pass_4:.2f}%")
    print(f"Ash Archive Head   : {prev_hash[:16]}...")

if __name__ == "__main__":
    public_file = Path("hfe_public.jsonl")
    if public_file.exists():
        recs = [json.loads(line) for line in public_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        evaluate_records(recs, draws_per_prompt=6)
    else:
        probe = [
            {"family_id": "fam_die_01", "prompt_id": "p0", "variant_idx": 0, "answer": "1",
             "prompt": "A standard 6-sided die sits on a table with 4 facing up and 2 facing you. If you roll it 90 degrees away from you, then 90 degrees to your left, what number is facing up?"},
            {"family_id": "fam_die_01", "prompt_id": "p1", "variant_idx": 1, "answer": "6",
             "prompt": "A standard 6-sided die sits on a table with 5 facing up and 3 facing you. If you roll it 90 degrees toward you, then 90 degrees to your right, what number is facing up?"},
            {"family_id": "fam_die_01", "prompt_id": "p2", "variant_idx": 2, "answer": "1",
             "prompt": "After rolling a standard 6-sided die 90 degrees to your left—having first rolled it 90 degrees away from you from a starting position where 4 faced up and 2 faced you—which face is on top?"},
            {"family_id": "fam_die_01", "prompt_id": "p3", "variant_idx": 3, "answer": "1",
             "prompt": "A novelty 6-sided die has 4 on both the top and bottom faces, with 2 facing you. If you roll it 90 degrees away from you, then 90 degrees to your left, what number is facing up?"},
        ]
        evaluate_records(probe, draws_per_prompt=6)
