import sys
import json
import argparse
from typing import Dict, List, Optional
from mermaid_parser import parse_file, _summary
from validator import user_input_uniqueness, relationship_fk_checks, user_input_not_uniqueness


def _load_constraints(path: str) -> Dict[str, List[str]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError("the JSON root must be an object")

    unexpected = set(data) - {"uniqueness", "not_uniqueness", "correct output"}
    if unexpected:
        raise ValueError(f"unknown constraint field(s): {', '.join(sorted(unexpected))}")

    expected_output = data.get("correct output", [])
    if not isinstance(expected_output, list) or not all(isinstance(item, str) for item in expected_output):
        raise ValueError("'correct output' must be an array of strings")

    constraints = {}
    for key in ("uniqueness", "not_uniqueness"):
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError(f"'{key}' must be an array of entity.attribute strings")
        constraints[key] = value
    return constraints


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Parse a Mermaid erDiagram file.")
    ap.add_argument("file", help="path to a .mmd file")
    ap.add_argument("constraints_file", nargs="?",
                    help="optional JSON file containing uniqueness constraints")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--json", action="store_true", help="print the parsed schema as JSON")
    group.add_argument("--emit", action="store_true", help="print the schema re-serialized as Mermaid")
    ap.add_argument("--strict", action="store_true", help="exit with status 1 on any parse error")
    args = ap.parse_args(argv)

    try:
        schema = parse_file(args.file)
    except OSError as e:
        print(f"cannot read '{args.file}': {e}", file=sys.stderr)
        return 2

    constraints = None
    if args.constraints_file:
        try:
            constraints = _load_constraints(args.constraints_file)
        except OSError as e:
            print(f"cannot read constraints file '{args.constraints_file}': {e}", file=sys.stderr)
            return 2
        except (UnicodeError, ValueError) as e:
            print(f"invalid constraints file '{args.constraints_file}': {e}", file=sys.stderr)
            return 2

    if args.json:
        print(json.dumps(schema.to_dict(), indent=2))
    elif args.emit:
        print(schema.to_mermaid(), end="")
    else:
        print(_summary(schema))


    errors = []
    if constraints is None:
        errors = user_input_uniqueness(schema, errors)
        errors = user_input_not_uniqueness(schema, errors)
    else:
        errors = user_input_uniqueness(schema, errors, constraints["uniqueness"])
        errors = user_input_not_uniqueness(schema, errors, constraints["not_uniqueness"])
    errors = relationship_fk_checks(schema, errors)
    for error in errors:
        print(f"[ERROR] {error}")


    return 1 if (args.strict and schema.errors) else 0

    


if __name__ == "__main__":
    sys.exit(main())