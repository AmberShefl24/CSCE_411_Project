#!/usr/bin/env python3
"""
mermaid_parser.py - Parser for Mermaid erDiagram source files.

Turns .mmd text into a Schema object (entities, attributes, key tags,
relationships with cardinalities, and resolved foreign-key targets) that a
validator can inspect. It can also write a Schema back out as Mermaid, so an
offense-line generator can parse a diagram, mutate it, and save the result.

Nothing is dropped silently: every line the parser cannot understand becomes a
Diagnostic with a line number.

Usage:
    python mermaid_parser.py diagram.mmd            # readable summary
    python mermaid_parser.py diagram.mmd --json     # JSON dump of the schema
    python mermaid_parser.py diagram.mmd --emit     # re-serialize to Mermaid
    python mermaid_parser.py diagram.mmd --strict   # exit 1 on any parse error

Library use:
    from mermaid_parser import parse_file
    schema = parse_file("diagrams/hospital.mmd")
    for rel in schema.relationships:
        print(rel.kind, schema.foreign_keys_for(rel))
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional
from models import ATTR_RE, COMMENT_RE, ENTITY_BARE_RE, ENTITY_OPEN_RE, FK_HINT_RE, LEFT_SYMBOLS, LOOKS_LIKE_REL_RE, RIGHT_SYMBOLS, SKIP_PREFIXES, SYMBOL_REL_RE, VALID_KEYS, WORD_ALIASES, WORD_REL_RE, Schema, Entity, Attribute, Relationship, Diagnostic

# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------
class _Parser:
    def __init__(self) -> None:
        self.schema = Schema()

    def diag(self, line: int, severity: str, msg: str) -> None:
        self.schema.diagnostics.append(Diagnostic(line, severity, msg))

    def get_entity(self, raw_name: str, line: int, declared: bool) -> Entity:
        name = raw_name.strip('"')
        ent = self.schema.entities.get(name)
        if ent is None:
            ent = Entity(name=name, line=line, declared=declared)
            self.schema.entities[name] = ent
        elif declared and not ent.declared:
            ent.declared, ent.line = True, line
        return ent

    def parse(self, text: str) -> Schema:
        lines = text.splitlines()
        start = 0
        if lines and lines[0].strip() == "---":            # YAML front matter
            for j in range(1, len(lines)):
                if lines[j].strip() == "---":
                    start = j + 1
                    break

        seen_header = False
        current: Optional[Entity] = None

        for idx in range(start, len(lines)):
            n = idx + 1
            line = lines[idx].strip()
            if not line or line.startswith("%%"):
                continue

            if not seen_header:
                if line.split()[0] == "erDiagram":
                    seen_header = True
                    continue
                self.diag(n, "error", "expected 'erDiagram' header before any content")
                seen_header = True   # report once, keep going

            if current is not None:
                if line == "}":
                    current = None
                elif ENTITY_OPEN_RE.match(line):
                    self.diag(current.line, "error",
                              f"entity block '{current.name}' is never closed with '}}'")
                    current = self.open_entity(line, n)
                else:
                    self.parse_attribute(current, line, n)
                continue

            if line.startswith(SKIP_PREFIXES):
                continue
            if line == "}":
                self.diag(n, "error", "'}' without a matching entity block")
                continue
            if ENTITY_OPEN_RE.match(line):
                current = self.open_entity(line, n)
                continue
            if self.parse_relationship(line, n):
                continue
            m = ENTITY_BARE_RE.match(line)
            if m:
                ent = self.get_entity(m.group("name"), n, declared=True)
                ent.alias = m.group("alias") or ent.alias
                continue
            if LOOKS_LIKE_REL_RE.search(line):
                self.diag(n, "error",
                          f"unrecognized relationship syntax: '{line}'. Left-side markers are "
                          f"|o || }}o }}| and right-side markers are o| || o{{ |{{")
            else:
                self.diag(n, "error", f"unrecognized line: '{line}'")

        if current is not None:
            self.diag(current.line, "error",
                      f"entity block '{current.name}' is never closed with '}}'")
        if not seen_header:
            self.diag(0, "error", "empty diagram: no 'erDiagram' header found")

        resolve_foreign_keys(self.schema)
        return self.schema

    def open_entity(self, line: str, n: int) -> Optional[Entity]:
        m = ENTITY_OPEN_RE.match(line)
        ent = self.get_entity(m.group("name"), n, declared=True)
        if m.group("alias"):
            ent.alias = m.group("alias")
        rest = m.group("rest").strip()
        if rest == "}":                      # empty block: NAME { }
            return None
        if rest:
            self.diag(n, "error", "attributes must start on the line after '{'")
        return ent

    def parse_attribute(self, ent: Entity, line: str, n: int) -> None:
        m = ATTR_RE.match(line)
        if not m:
            self.diag(n, "error", f"entity '{ent.name}': cannot parse attribute '{line}' "
                                  f"(expected: type name [PK|FK|UK] [\"comment\"])")
            return
        rest = m.group("rest").strip()
        comment = None
        cm = COMMENT_RE.search(rest)
        if cm:
            comment = cm.group("comment")
            rest = rest[:cm.start()].strip()

        keys: List[str] = []
        for tok in filter(None, re.split(r"[,\s]+", rest)):
            key = tok.upper()
            if key not in VALID_KEYS:
                self.diag(n, "error", f"entity '{ent.name}', attribute '{m.group('name')}': "
                                      f"unknown key '{tok}' (allowed: PK, FK, UK)")
            elif key in keys:
                self.diag(n, "warning", f"entity '{ent.name}', attribute '{m.group('name')}': "
                                        f"key '{key}' listed twice")
            else:
                keys.append(key)
        if len(keys) > 1 and re.search(r"\b(PK|FK|UK)\s+(PK|FK|UK)\b", rest, re.IGNORECASE):
            self.diag(n, "warning", f"entity '{ent.name}', attribute '{m.group('name')}': "
                                    f"Mermaid documents multiple keys as comma-separated "
                                    f"(e.g. 'FK, UK'); '{rest}' may not render")

        name = m.group("name")
        if name in ent.attributes:
            self.diag(n, "warning", f"entity '{ent.name}': attribute '{name}' declared twice; "
                                    f"keeping the later one")
        ent.attributes[name] = Attribute(name=name, type=m.group("type"), keys=keys,
                                         comment=comment, line=n)

    def parse_relationship(self, line: str, n: int) -> bool:
        m = SYMBOL_REL_RE.match(line)
        if m:
            lc, rc = LEFT_SYMBOLS[m.group("lc")], RIGHT_SYMBOLS[m.group("rc")]
            identifying = m.group("line") == "--"
        else:
            m = WORD_REL_RE.match(line)
            if not m:
                return False
            lc, rc = WORD_ALIASES[m.group("lc").lower()], WORD_ALIASES[m.group("rc").lower()]
            identifying = m.group("line").lower() == "to"

        label = (m.group("label") or "").strip().strip('"')
        if not label:
            self.diag(n, "warning", "relationship has no label (Mermaid expects ': label')")
        left = self.get_entity(m.group("left"), n, declared=False)
        right = self.get_entity(m.group("right"), n, declared=False)
        self.schema.relationships.append(Relationship(
            left=left.name, right=right.name, left_card=lc, right_card=rc,
            identifying=identifying, label=label, line=n))
        return True


# --------------------------------------------------------------------------
# Foreign-key resolution
# --------------------------------------------------------------------------
def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def resolve_foreign_keys(schema: Schema) -> None:
    """Work out which entity (and column) each FK attribute points to.

    Mermaid has no syntax for FK targets, so this uses, in order:
      1. an explicit hint in the comment: "references CUSTOMER" / "-> CUSTOMER"
      2. a connected entity whose PK has the same name (customer_id = customer_id)
      3. a connected entity whose UK has the same name (country_code = country_code UK)
      4. a connected entity named like the column (customer_id -> CUSTOMER)
      5. rules 2-4 against UNCONNECTED entities (reported: relationship line missing)
    A rule only applies when it gives exactly one candidate. Zero candidates moves
    on to the next rule; two or more stops with an "ambiguous" warning.
    """
    ents = schema.entities
    neighbors: Dict[str, set] = {name: set() for name in ents}
    for r in schema.relationships:
        neighbors[r.left].add(r.right)
        neighbors[r.right].add(r.left)

    # Each rule returns a list of (entity name, matched column name or None).
    def pk_match(cands, attr):
        return [(c, attr.name) for c in cands
                if any(pk.name == attr.name for pk in ents[c].primary_keys())]

    def uk_match(cands, attr):
        return [(c, attr.name) for c in cands
                if any(a.name == attr.name and a.is_uk for a in ents[c].attributes.values())]

    def name_match(cands, attr):
        stem = _norm(re.sub(r"_?id$", "", attr.name, flags=re.IGNORECASE))
        return [(c, _single_pk(ents[c])) for c in cands if stem and _norm(c) == stem]

    rules = (pk_match, uk_match, name_match)

    def first_match(cands, attr):
        """Run the rules in order. Returns (match or None, ambiguous list or None)."""
        for rule in rules:
            found = rule(cands, attr)
            if len(found) == 1:
                return found[0], None
            if len(found) > 1:
                return None, [c for c, _ in found]
        return None, None

    for ent in ents.values():
        for attr in ent.foreign_keys():
            where = f"entity '{ent.name}', FK '{attr.name}'"

            if attr.comment:
                hint = FK_HINT_RE.search(attr.comment)
                if hint:
                    target = next((e for e in ents if e.lower() == hint.group("target").lower()), None)
                    if target:
                        attr.references = target
                        col = ents[target].attributes.get(attr.name)
                        attr.references_column = (col.name if col and col.is_unique
                                                  else _single_pk(ents[target]))
                        if target not in neighbors[ent.name]:
                            schema.diagnostics.append(Diagnostic(attr.line, "warning",
                                f"{where} references '{target}' but no relationship line "
                                f"connects them"))
                        continue
                    schema.diagnostics.append(Diagnostic(attr.line, "warning",
                        f"{where}: comment names unknown entity '{hint.group('target')}'"))

            match, ambiguous = first_match(sorted(neighbors[ent.name]), attr)
            if ambiguous:
                schema.diagnostics.append(Diagnostic(attr.line, "warning",
                    f"{where} is ambiguous between {ambiguous}; add a comment like "
                    f"\"references {ambiguous[0]}\""))
                continue
            if match:
                attr.references, attr.references_column = match
                continue

            far = sorted(e for e in ents if e != ent.name and e not in neighbors[ent.name])
            match, _ = first_match(far, attr)
            if match:
                attr.references, attr.references_column = match
                schema.diagnostics.append(Diagnostic(attr.line, "warning",
                    f"{where} appears to reference '{match[0]}' but no relationship line "
                    f"connects them"))
            else:
                schema.diagnostics.append(Diagnostic(attr.line, "warning",
                    f"{where}: could not determine which entity it references"))


def _single_pk(ent: Entity) -> Optional[str]:
    """The entity's PK column name if it has exactly one, else None."""
    pks = ent.primary_keys()
    return pks[0].name if len(pks) == 1 else None


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def parse(text: str) -> Schema:
    """Parse Mermaid erDiagram source text into a Schema."""
    return _Parser().parse(text)


def parse_file(path: str) -> Schema:
    with open(path, "r", encoding="utf-8") as f:
        return parse(f.read())


def _summary(schema: Schema) -> str:
    out = [f"Entities: {len(schema.entities)}   Relationships: {len(schema.relationships)}"]
    for ent in schema.entities.values():
        out.append(f"\n  {ent.name}" + ("" if ent.declared else "  (from relationship only)"))
        for a in ent.attributes.values():
            ref = ""
            if a.references:
                ref = f"  -> {a.references}" + (f".{a.references_column}" if a.references_column else "")
            keys = ",".join(a.keys)
            out.append(f"    {a.type:<10} {a.name:<24} {keys:<8}{ref}")
    if schema.relationships:
        out.append("")
    for r in schema.relationships:
        style = "solid" if r.identifying else "dashed"
        out.append(f"  {r.left} [{r.left_card}] --{r.kind}-- [{r.right_card}] {r.right}"
                   f"  : {r.label}  ({style}, line {r.line})")
    if schema.diagnostics:
        out.append("")
        out.extend(f"  {d}" for d in schema.diagnostics)
    return "\n".join(out)



