from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import re

VALID_KEYS = ("PK", "FK", "UK")


# --------------------------------------------------------------------------
# Cardinality
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Cardinality:
    min: int                 # 0 or 1
    max: Optional[int]       # 1, or None for "many"

    @property
    def is_many(self) -> bool:
        return self.max is None

    @property
    def is_optional(self) -> bool:
        return self.min == 0

    def __str__(self) -> str:
        return f"{self.min}..{'N' if self.max is None else self.max}"


ZERO_OR_ONE = Cardinality(0, 1)
EXACTLY_ONE = Cardinality(1, 1)
ZERO_OR_MANY = Cardinality(0, None)
ONE_OR_MANY = Cardinality(1, None)

# Mermaid uses different symbols on each side of the line.
LEFT_SYMBOLS = {"|o": ZERO_OR_ONE, "||": EXACTLY_ONE, "}o": ZERO_OR_MANY, "}|": ONE_OR_MANY}
RIGHT_SYMBOLS = {"o|": ZERO_OR_ONE, "||": EXACTLY_ONE, "o{": ZERO_OR_MANY, "|{": ONE_OR_MANY}
LEFT_OUT = {v: k for k, v in LEFT_SYMBOLS.items()}
RIGHT_OUT = {v: k for k, v in RIGHT_SYMBOLS.items()}

# Mermaid's word-based alternative syntax, e.g. "CAR 1 to zero or more DRIVER : allows"
WORD_ALIASES = {
    "one or zero": ZERO_OR_ONE, "zero or one": ZERO_OR_ONE,
    "only one": EXACTLY_ONE, "1": EXACTLY_ONE,
    "zero or more": ZERO_OR_MANY, "zero or many": ZERO_OR_MANY,
    "many(0)": ZERO_OR_MANY, "0+": ZERO_OR_MANY,
    "one or more": ONE_OR_MANY, "one or many": ONE_OR_MANY,
    "many(1)": ONE_OR_MANY, "1+": ONE_OR_MANY,
}


# --------------------------------------------------------------------------
# Schema model
# --------------------------------------------------------------------------
@dataclass
class Attribute:
    name: str
    type: str
    keys: List[str] = field(default_factory=list)
    comment: Optional[str] = None
    line: int = 0
    references: Optional[str] = None          # FK target entity, set by resolve_foreign_keys()
    references_column: Optional[str] = None   # column in that entity the FK matches, if known

    @property
    def is_pk(self) -> bool:
        return "PK" in self.keys

    @property
    def is_fk(self) -> bool:
        return "FK" in self.keys

    @property
    def is_uk(self) -> bool:
        return "UK" in self.keys

    @property
    def is_unique(self) -> bool:
        """PK implies uniqueness, so either tag makes the column unique."""
        return self.is_pk or self.is_uk

    def to_dict(self) -> dict:
        return {"name": self.name, "type": self.type, "keys": self.keys,
                "comment": self.comment, "references": self.references,
                "references_column": self.references_column, "line": self.line}


@dataclass
class Entity:
    name: str
    alias: Optional[str] = None
    attributes: Dict[str, Attribute] = field(default_factory=dict)
    line: int = 0
    declared: bool = True   # False if it only appears inside a relationship

    def primary_keys(self) -> List[Attribute]:
        return [a for a in self.attributes.values() if a.is_pk]

    def foreign_keys(self) -> List[Attribute]:
        return [a for a in self.attributes.values() if a.is_fk]

    def to_dict(self) -> dict:
        return {"name": self.name, "alias": self.alias, "line": self.line,
                "declared": self.declared,
                "attributes": [a.to_dict() for a in self.attributes.values()]}


@dataclass
class Relationship:
    left: str
    right: str
    left_card: Cardinality
    right_card: Cardinality
    identifying: bool        # True for solid "--", False for dashed ".."
    label: str = ""
    line: int = 0

    @property
    def kind(self) -> str:
        """'1:1', '1:N', 'N:1' or 'M:N', reading left to right.

        Note the marker next to an entity describes how many of THAT entity
        take part, so in A ||--o{ B the 'o{' means many B per A.
        """
        l_many, r_many = self.left_card.is_many, self.right_card.is_many
        if l_many and r_many:
            return "M:N"
        if r_many:
            return "1:N"
        if l_many:
            return "N:1"
        return "1:1"

    def parent_child(self) -> Optional[Tuple[str, str]]:
        """For a one-to-many relationship, return (parent, child), else None."""
        if self.kind == "1:N":
            return self.left, self.right
        if self.kind == "N:1":
            return self.right, self.left
        return None

    def to_dict(self) -> dict:
        return {"left": self.left, "right": self.right,
                "left_card": str(self.left_card), "right_card": str(self.right_card),
                "kind": self.kind, "identifying": self.identifying,
                "label": self.label, "line": self.line}


@dataclass
class Diagnostic:
    line: int
    severity: str            # "error" or "warning"
    message: str

    def __str__(self) -> str:
        where = f"line {self.line}" if self.line else "file"
        return f"[{self.severity.upper()}] {where}: {self.message}"


@dataclass
class Schema:
    entities: Dict[str, Entity] = field(default_factory=dict)
    relationships: List[Relationship] = field(default_factory=list)
    diagnostics: List[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> List[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]

    @property
    def warnings(self) -> List[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "warning"]

    def foreign_keys_for(self, rel: Relationship) -> List[Tuple[str, Attribute]]:
        """FK attributes that implement this relationship, as (entity, attribute).

        Validators should use this instead of looking at every FK in an
        entity, otherwise an unrelated FK (e.g. SHIPMENT.warehouse_id) gets
        blamed for the ORDER ||--|| SHIPMENT relationship.
        """
        found = []
        for owner, target in ((rel.left, rel.right), (rel.right, rel.left)):
            ent = self.entities.get(owner)
            if ent is None:
                continue
            for attr in ent.foreign_keys():
                if attr.references == target:
                    found.append((owner, attr))
            if owner == target:   # self-relationship: don't count twice
                break
        return found

    def to_dict(self) -> dict:
        return {"entities": [e.to_dict() for e in self.entities.values()],
                "relationships": [r.to_dict() for r in self.relationships],
                "diagnostics": [vars(d) for d in self.diagnostics]}

    def to_mermaid(self) -> str:
        """Serialize back to Mermaid erDiagram source."""
        out = ["erDiagram"]
        in_rels = {r.left for r in self.relationships} | {r.right for r in self.relationships}
        for ent in self.entities.values():
            head = _quote_name(ent.name) + (f'["{ent.alias}"]' if ent.alias else "")
            if ent.attributes:
                out.append(f"    {head} {{")
                for a in ent.attributes.values():
                    parts = [a.type, a.name]
                    if a.keys:
                        parts.append(", ".join(a.keys))
                    if a.comment is not None:
                        parts.append(f'"{a.comment}"')
                    out.append("        " + " ".join(parts))
                out.append("    }")
            elif ent.alias or ent.name not in in_rels:
                out.append(f"    {head}")
        for r in self.relationships:
            line = "--" if r.identifying else ".."
            label = r.label if re.fullmatch(r"[\w-]+", r.label or "") else f'"{r.label}"'
            out.append(f"    {_quote_name(r.left)} {LEFT_OUT[r.left_card]}{line}"
                       f"{RIGHT_OUT[r.right_card]} {_quote_name(r.right)} : {label}")
        return "\n".join(out) + "\n"


def _quote_name(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_][\w-]*", name) else f'"{name}"'


# --------------------------------------------------------------------------
# Line patterns
# --------------------------------------------------------------------------
NAME = r'(?:"[^"]+"|[A-Za-z_][\w-]*)'
ALIAS = r'(?:\[\s*"?(?P<alias>[^"\]]*)"?\s*\])?'

ENTITY_OPEN_RE = re.compile(rf'^(?P<name>{NAME})\s*{ALIAS}\s*\{{\s*(?P<rest>.*)$')
ENTITY_BARE_RE = re.compile(rf'^(?P<name>{NAME})\s*{ALIAS}$')

_LSYM = "|".join(re.escape(s) for s in LEFT_SYMBOLS)
_RSYM = "|".join(re.escape(s) for s in RIGHT_SYMBOLS)
_LABEL = r'(?:\s*:\s*(?P<label>.*))?'
SYMBOL_REL_RE = re.compile(
    rf'^(?P<left>{NAME})\s*(?P<lc>{_LSYM})(?P<line>--|\.\.)(?P<rc>{_RSYM})\s*(?P<right>{NAME}){_LABEL}$')

_WORDS = "|".join(re.escape(w) for w in sorted(WORD_ALIASES, key=len, reverse=True))
WORD_REL_RE = re.compile(
    rf'^(?P<left>{NAME})\s+(?P<lc>{_WORDS})\s+(?P<line>optionally to|to)\s+'
    rf'(?P<rc>{_WORDS})\s+(?P<right>{NAME}){_LABEL}$', re.IGNORECASE)

# Anything that looks like it was meant to be a relationship line.
LOOKS_LIKE_REL_RE = re.compile(r'[|}{o]{1,2}\s*(--|\.\.)\s*[|}{o]{1,2}')

ATTR_RE = re.compile(r'^(?P<type>[^\s"]+)\s+(?P<name>[^\s",]+)(?P<rest>.*)$')
COMMENT_RE = re.compile(r'"(?P<comment>[^"]*)"\s*$')
FK_HINT_RE = re.compile(r'(?:references|refs?|->)\s*:?\s*"?(?P<target>[A-Za-z_][\w-]*)', re.IGNORECASE)

SKIP_PREFIXES = ("direction ", "style ", "classDef ", "class ", "accTitle", "accDescr", "title ")
