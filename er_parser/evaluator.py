"""
evaluate.py - Compare Method A (rule-based validator) with Method B (Gemini LLM).

For every diagram in diagrams/correct/ and diagrams/broken/ that has a matching
jsons/<name>.json, it runs both methods with that file's uniqueness lists and
scores each against the file's "correct output".

Scoring is by flagged attribute (ENTITY.attribute), because the two methods word
their errors differently. An attribute flagged by two rules counts once.

  precision = correct flags / all flags          (how many reports were real)
  recall    = correct flags / expected flags     (how many real errors were found)
  exact     = the method flagged exactly the expected attributes for that diagram

Results go to results/results.csv (one row per method, diagram and run) and
results/summary.csv (one row per method).

Usage (from the project folder):
  python3 er_parser/evaluate.py                 # both methods, 3 LLM runs per diagram
  python3 er_parser/evaluate.py --runs 1        # quicker
  python3 er_parser/evaluate.py --skip-llm      # Method A only, no API calls
"""
import argparse
import csv
import glob
import json
import os
import re
import sys
import time
from typing import List, Set

from mermaid_parser import parse_file
from validator import user_input_uniqueness, user_input_not_uniqueness, relationship_fk_checks
from llm_validator import llm_check, DEFAULT_MODEL

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
ATTR_IN_TEXT = re.compile(r"([A-Za-z_][\w-]*)\.([A-Za-z_]\w*)")


def flagged_attributes(messages: List[str]) -> Set[str]:
    """Turn error sentences into a set of 'entity.attribute' (first one named in each)."""
    found = set()
    for msg in messages:
        m = ATTR_IN_TEXT.search(msg)
        if m:
            found.add(f"{m.group(1)}.{m.group(2)}".lower())
    return found


def run_method_a(mmd_path: str, unique: List[str], not_unique: List[str]):
    start = time.perf_counter()
    schema = parse_file(mmd_path)
    errors: List[str] = []
    errors = user_input_uniqueness(schema, errors, unique)
    errors = user_input_not_uniqueness(schema, errors, not_unique)
    errors = relationship_fk_checks(schema, errors)
    seconds = time.perf_counter() - start
    return flagged_attributes(errors), seconds


def run_method_b(mmd_path: str, unique: List[str], not_unique: List[str], model: str):
    with open(mmd_path, encoding="utf-8") as f:
        diagram = f.read()
    errors, seconds = llm_check(diagram, unique, not_unique, model)
    return {f"{e['entity']}.{e['attribute']}".lower() for e in errors}, seconds


def score(predicted: Set[str], expected: Set[str]) -> dict:
    tp = len(predicted & expected)
    fp = len(predicted - expected)
    fn = len(expected - predicted)
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else 1.0,
            "recall": tp / (tp + fn) if tp + fn else 1.0,
            "exact": int(predicted == expected),
            "false_positives": " ".join(sorted(predicted - expected)),
            "missed": " ".join(sorted(expected - predicted))}


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare Method A and Method B.")
    ap.add_argument("--runs", type=int, default=3, help="LLM runs per diagram (default 3)")
    ap.add_argument("--delay", type=float, default=4.0,
                    help="seconds to wait between LLM calls, for free-tier rate limits (default 4)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--skip-llm", action="store_true", help="only run Method A")
    args = ap.parse_args()

    cases = []
    for folder in ("correct", "broken"):
        for mmd in sorted(glob.glob(os.path.join(ROOT, "diagrams", folder, "*.mmd"))):
            name = os.path.splitext(os.path.basename(mmd))[0]
            key_path = os.path.join(ROOT, "jsons", f"{name}.json")
            if not os.path.exists(key_path):
                print(f"skipping {name}: no jsons/{name}.json")
                continue
            with open(key_path, encoding="utf-8") as f:
                key = json.load(f)
            cases.append((folder, name, mmd, key))

    rows = []
    for folder, name, mmd, key in cases:
        unique = key.get("uniqueness", [])
        not_unique = key.get("not_uniqueness", [])
        expected = flagged_attributes(key.get("correct output", []))

        predicted, seconds = run_method_a(mmd, unique, not_unique)
        rows.append({"method": "A_rules", "diagram": name, "folder": folder, "run": 1,
                     "seconds": round(seconds, 4), "error": "", **score(predicted, expected)})
        print(f"A  {name:<22} exact={rows[-1]['exact']}  {seconds:.4f}s")

        if args.skip_llm:
            continue
        for run in range(1, 11):
            try:
                predicted, seconds = run_method_b(mmd, unique, not_unique, args.model)
                row = {"seconds": round(seconds, 4), "error": "", **score(predicted, expected)}
            except Exception as e:                       # API error: record it, keep going
                row = {"seconds": "", "error": str(e)[:200], "tp": "", "fp": "", "fn": "",
                       "precision": "", "recall": "", "exact": "",
                       "false_positives": "", "missed": ""}
            rows.append({"method": "B_llm", "diagram": name, "folder": folder, "run": run, **row})
            status = f"exact={row['exact']}  {row['seconds']}s" if not row["error"] else f"ERROR {row['error'][:60]}"
            print(f"B  {name:<22} run {run}  {status}")
            time.sleep(args.delay)

    out_dir = os.path.join(ROOT, "results")
    os.makedirs(out_dir, exist_ok=True)
    fields = ["method", "diagram", "folder", "run", "tp", "fp", "fn", "precision", "recall",
              "exact", "seconds", "false_positives", "missed", "error"]
    with open(os.path.join(out_dir, "results.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    # Summary: totals across all diagrams and runs (failed API calls left out).
    summary = []
    for method in ("A_rules", "B_llm"):
        ok = [r for r in rows if r["method"] == method and not r["error"]]
        if not ok:
            continue
        tp, fp, fn = (sum(r[k] for r in ok) for k in ("tp", "fp", "fn"))
        summary.append({
            "method": method,
            "checks": len(ok),
            "failed_calls": sum(1 for r in rows if r["method"] == method and r["error"]),
            "precision": round(tp / (tp + fp), 3) if tp + fp else 1.0,
            "recall": round(tp / (tp + fn), 3) if tp + fn else 1.0,
            "exact_accuracy": round(sum(r["exact"] for r in ok) / len(ok), 3),
            "avg_seconds": round(sum(r["seconds"] for r in ok) / len(ok), 4),
        })
    with open(os.path.join(out_dir, "summary.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)

    print("\nmethod   checks  precision  recall  exact_accuracy  avg_seconds")
    for s in summary:
        print(f"{s['method']:<8} {s['checks']:>6}  {s['precision']:>9}  {s['recall']:>6}  "
              f"{s['exact_accuracy']:>14}  {s['avg_seconds']:>11}")
    print("\nWrote results/results.csv and results/summary.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
