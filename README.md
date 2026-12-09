# Mermaid ER Diagram Uniqueness Validator

CSCE 411 Final Project, Fall 2026 (Defense Line)

**Team:** Amber Shefl, Ryan Bussom, Bryce Closman

Checks Mermaid ER diagrams for uniqueness errors, and compares two ways of
finding them: a rule-based validator (Method A) and a Gemini LLM (Method B).

## Commands

Run everything from the `CSCE_411_Project` folder. On macOS use `python3`.

### Validate a diagram (Method A)

```
python3 er_parser/main.py diagrams/correct/university.mmd
```

It prints the parsed diagram, then asks for two lists. Type any attributes you
want checked as `ENTITY.attribute`, separated by commas, or press Enter to skip
a list:

```
Enter additional uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): course.title, student.email
Enter not uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): professor.department
```

- **Unique list:** attributes that should be unique (PK or UK).
- **Not-unique list:** attributes that shouldn't be.

The structural checks always run, whatever you type. Any errors are printed at
the end as `[ERROR] ...` lines.

To skip the prompts, pass a JSON file with the lists as a second argument (the
format is under [Input files](#input-files)):

```
python3 er_parser/main.py diagrams/correct/university.mmd jsons/user_only/university.json
```

| Option | Effect |
| --- | --- |
| `--json` | print the parsed diagram as JSON |
| `--emit` | print the diagram rewritten as Mermaid |
| `--strict` | exit with status 1 if the diagram has syntax errors |

### Validate a diagram with the LLM (Method B)

```
python3 er_parser/llm_validator.py diagrams/broken/broken_one_to_many.mmd jsons/both/broken_one_to_many.json
```

**Needs a Gemini API key:** put it on one line in `er_parser/gemini_key.txt`, or
run `export GEMINI_API_KEY=your_key`. Use `--model NAME` to pick a different
Gemini model (default `gemini-3.5-flash-lite`).

### Compare both methods on every test case

```
python3 er_parser/evaluator.py               # both methods, 5 LLM runs per case
python3 er_parser/evaluator.py --skip-llm    # Method A only, no API calls
python3 er_parser/evaluator.py --runs 1      # quicker
```

| Option | Effect |
| --- | --- |
| `--runs N` | LLM runs per test case (default 5) |
| `--delay S` | seconds between LLM calls, for the free tier's rate limit (default 10) |
| `--model NAME` | Gemini model to use |
| `--skip-llm` | run Method A only |

Writes `results/results.csv` (one row per method, case and run) and
`results/summary.csv` (precision, recall, exact accuracy and average time per
method and category). A full run makes 70 Gemini calls and takes about 12
minutes. If calls fail with HTTP 429, the free tier's limit was hit: wait and
run again.

### Run the tests

```
python3 er_parser/test_parser.py      # 15 parser tests
python3 er_parser/test_validator.py   # 10 validator tests
```

Each test prints a line starting with `ok`.

## Requirements

- Python 3.8 or newer (tested on 3.13)
- No packages to install
- Method B only: a Google Gemini API key and an internet connection

## What it checks

**Structural rules** apply to every diagram:

| Rule | Example of an error |
| --- | --- |
| The attribute an FK points to must be PK or UK | `EMPLOYEE.dept_name FK` points to `DEPT.dept_name`, which has no UK |
| In a 1:1 relationship, the FK must be PK or UK | `ORDER \|\|--\|\| PAYMENT` with `PAYMENT.order_id FK` |
| In a 1:M relationship, the FK must not be UK | `PATIENT \|\|--o{ APPOINTMENT` with `APPOINTMENT.patient_id FK, UK` |

Many-to-many relationships, and relationships with no FK, are skipped.

**User rules** come from two optional lists, since whether an attribute should
be unique depends on what the database is for:

| Rule | Example of an error |
| --- | --- |
| Attributes on the `uniqueness` list must be PK or UK | `BOOK.title` is listed but has no UK |
| Attributes on the `not_uniqueness` list must not be PK or UK | `BOOK.isbn` is listed but is tagged UK |
| Every listed attribute must exist in the diagram | `STUDENT.gpa` is listed but doesn't exist |

Attributes on neither list aren't checked. Names are matched without regard to
case.

## Input files

**Diagrams** are Mermaid `erDiagram` files (`.mmd`). Keys go after the
attribute name, separated by commas:

```
erDiagram
    PATIENT {
        int patient_id PK
        string full_name
    }
    APPOINTMENT {
        int appointment_id PK
        int patient_id FK, UK
        datetime scheduled_time
    }
    PATIENT ||--o{ APPOINTMENT : attends
```

The parser works out which entity each FK points to from its name
(`patient_id` matches `PATIENT.patient_id`). For an unusual name, add a hint:
`string dept_name FK "references DEPT"`.

**Test case files** are JSON. The first two lists are the user's input;
`correct output` is the hand-checked answer key the evaluator scores against,
one line per expected error, starting with `ENTITY.attribute`:

```json
{
  "uniqueness": ["APPOINTMENT.scheduled_time"],
  "not_uniqueness": ["PATIENT.full_name"],
  "correct output": [
    "APPOINTMENT.patient_id - FK on the many side of PATIENT/APPOINTMENT 1:M but tagged UK",
    "APPOINTMENT.scheduled_time - on the unique list but has no UK"
  ]
}
```

## Project structure

```
CSCE_411_Project/
├── README.md
├── diagrams/
│   ├── correct/         diagrams with correct keys and relationships
│   └── broken/          diagrams with one structural error each
├── jsons/               test cases, one folder per category
│   ├── clean/           correct diagram, no lists (should report nothing)
│   ├── structural_only/ broken diagram, no lists
│   ├── user_only/       correct diagram, lists with errors
│   └── both/            broken diagram, lists with errors
├── er_parser/
│   ├── main.py          runs Method A on one diagram
│   ├── mermaid_parser.py   reads a .mmd file and works out FK targets
│   ├── models.py        data classes (entities, attributes, relationships)
│   ├── validator.py     Method A: the rule checks
│   ├── llm_validator.py Method B: Gemini
│   ├── evaluator.py     runs both methods on every test case and scores them
│   ├── test_parser.py
│   └── test_validator.py
└── results/             output of evaluator.py
```

## Test cases

| Category | Cases | Diagrams | Expected errors |
| --- | --- | --- | --- |
| clean | 3 | bookstore, enterprise_erp, university | 0 |
| structural_only | 4 | broken_fk_target, broken_one_to_many, broken_one_to_one, large_diagram | 4 |
| user_only | 3 | bookstore, enterprise_erp, university | 8 |
| both | 4 | broken_fk_target, broken_one_to_many, broken_one_to_one, large_diagram | 9 |

Scoring is by flagged attribute, since the two methods word their errors
differently:

- **Precision:** of the attributes a method flagged, how many were real errors
- **Recall:** of the real errors, how many it flagged
- **Exact accuracy:** share of runs that flagged exactly the right attributes

## Known limitations

- FK targets are worked out from names, so unusually named FKs need a
  `"references ..."` hint.
- If two relationship lines connect the same two entities, each FK is checked
  against both.
- Only uniqueness is checked: a relationship with no FK, or an FK on the wrong
  side of a 1:M, isn't reported.
- Mermaid has no syntax for uniqueness across several attributes together, so
  that can't be checked.
- Method B's answers can change between runs, even with temperature 0.
