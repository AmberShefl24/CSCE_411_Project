"""
llm_validator.py - Method B: check a Mermaid ER diagram for uniqueness errors with an LLM.

The LLM (Google Gemini) gets the raw diagram text (not the parser's output), the
user's uniqueness lists, and the same rules Method A checks. It answers with a
JSON list of errors. An empty list means the diagram passes.

Setup: put your key on one line in er_parser/gemini_key.txt (that file is in
.gitignore, so it is never committed), or run:  export GEMINI_API_KEY=your_key

Usage (same arguments as main.py; the JSON file is optional):
  python3 er_parser/llm_validator.py diagrams/broken/broken_one_to_many.mmd
  python3 er_parser/llm_validator.py diagrams/correct/university.mmd jsons/user_only/university.json
  python3 er_parser/llm_validator.py FILE [JSON] --model gemini-3.5-flash-lite
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Dict, List, Tuple

DEFAULT_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPT = """You are checking a Mermaid ER diagram for uniqueness errors.

Keys: PK = primary key (always unique), UK = unique key, FK = foreign key.
"Unique" means the attribute is tagged PK or UK.

Check ONLY these rules:
1. fk_target: the attribute a foreign key points to (in the other entity) must be unique.
2. one_to_one: in a 1:1 relationship (||--|| or |o--o|), the FK must be unique.
3. one_to_many: in a 1:M relationship (||--o{{, ||--|{{, }}o--||, }}|--||), the FK on the
   "many" side must NOT be tagged UK.
4. user_unique: each attribute in the user's UNIQUE list must be unique.
5. user_not_unique: each attribute in the user's NOT-UNIQUE list must NOT be unique.
6. missing_attribute: an attribute in either list that does not exist in the diagram.
We don't check if the FK is actually pointing to the right attribute or is there, just whether it is unique or not.
Do not report anything else. Skip many-to-many relationships.

User's UNIQUE list (ENTITY.attribute, may be empty):
{unique_list}

User's NOT-UNIQUE list (ENTITY.attribute, may be empty):
{not_unique_list}

Diagram:
{diagram}

Answer with ONLY a JSON list, no other text. One object per error, where "reason"
is one short sentence explaining why it is an error:
[{{"entity": "ENTITY", "attribute": "attribute", "rule": "one_to_many",
   "reason": "patient_id is the FK on the many side of PATIENT-APPOINTMENT but is tagged UK, so each patient could only have one appointment."}}]
If there are no errors, answer exactly: []"""


def build_prompt(diagram: str, unique_list: List[str], not_unique_list: List[str]) -> str:
    return PROMPT.format(diagram=diagram,
                         unique_list=", ".join(unique_list) or "(none)",
                         not_unique_list=", ".join(not_unique_list) or "(none)")


def load_constraints(path: str) -> Dict[str, List[str]]:
    """Read the 'uniqueness' and 'not_uniqueness' lists from a jsons/*.json file."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {"uniqueness": data.get("uniqueness", []),
            "not_uniqueness": data.get("not_uniqueness", [])}


def get_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        key_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gemini_key.txt")
        if os.path.exists(key_file):
            with open(key_file) as f:
                key = f.read().strip()
    if not key:
        raise RuntimeError("No Gemini key. Put it in er_parser/gemini_key.txt "
                           "or run: export GEMINI_API_KEY=your_key")
    return key


def call_gemini(prompt: str, model: str) -> str:
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }).encode()
    req = urllib.request.Request(GEMINI_URL.format(model=model), data=body,
                                 headers={"Content-Type": "application/json",
                                          "x-goog-api-key": get_key()})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Gemini returned HTTP {e.code}: {e.read().decode()[:300]}")
    return data["candidates"][0]["content"]["parts"][0]["text"]


def parse_answer(text: str) -> List[dict]:
    """Pull the JSON list out of the model's reply, even if it added extra text."""
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if not match:
        raise ValueError(f"no JSON list in model reply: {text[:200]!r}")
    errors = json.loads(match.group(0))
    return [{"entity": str(e.get("entity", "")).upper(),
             "attribute": str(e.get("attribute", "")).lower(),
             "rule": str(e.get("rule", "")),
             "reason": str(e.get("reason", "")).strip()}
            for e in errors if isinstance(e, dict)]


def llm_check(diagram: str, unique_list: List[str] = (), not_unique_list: List[str] = (),
              model: str = DEFAULT_MODEL) -> Tuple[List[dict], float]:
    """Run Method B on one diagram. Returns (errors, seconds taken)."""
    prompt = build_prompt(diagram, list(unique_list), list(not_unique_list))
    start = time.perf_counter()
    reply = call_gemini(prompt, model)
    seconds = time.perf_counter() - start
    return parse_answer(reply), seconds


def main() -> int:
    ap = argparse.ArgumentParser(description="Method B: LLM uniqueness check (Gemini).")
    ap.add_argument("file", help="path to a .mmd file")
    ap.add_argument("constraints_file", nargs="?",
                    help="optional JSON file with 'uniqueness' and 'not_uniqueness' lists")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini model (default {DEFAULT_MODEL})")
    args = ap.parse_args()

    try:
        with open(args.file, encoding="utf-8") as f:
            diagram = f.read()
        constraints = (load_constraints(args.constraints_file) if args.constraints_file
                       else {"uniqueness": [], "not_uniqueness": []})
        errors, seconds = llm_check(diagram, constraints["uniqueness"],
                                    constraints["not_uniqueness"], args.model)
    except Exception as e:
        print(f"LLM check failed: {e}", file=sys.stderr)
        return 2

    for e in errors:
        print(f"[ERROR] {e['entity']}.{e['attribute']} breaks {e['rule']}")
        if e["reason"]:
            print(f"        {e['reason']}")
    print(f"Result: {'FAIL' if errors else 'PASS'}  ({seconds:.2f}s, {args.model})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
