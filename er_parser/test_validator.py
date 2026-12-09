"""Tests for validator.py. Run with: python -m pytest test_validator.py (or: python test_validator.py)."""
from unittest.mock import patch

from mermaid_parser import parse
from models import Attribute, Entity, Schema
from validator import (
    check_one_to_many_fk_not_unique,
    check_one_to_one_fk_unique,
    check_parent_attribute_unique,
    relationship_fk_checks,
    user_input_not_uniqueness,
    user_input_uniqueness,
)


USER_INPUT_SCHEMA = """erDiagram
    CUSTOMER {
        int customer_id PK
        string email UK
        string display_name
    }
"""


def test_additional_unique_constraints_flags_unmarked_attribute():
    schema = parse(USER_INPUT_SCHEMA)
    with patch("builtins.input", return_value=" CUSTOMER.EMAIL , customer.display_name "):
        errors = user_input_uniqueness(schema, [])

    assert len(errors) == 1
    assert "CUSTOMER.display_name" in errors[0]
    assert "not explicitly defined" in errors[0]


def test_additional_unique_constraints_reports_unknown_attribute():
    schema = parse(USER_INPUT_SCHEMA)
    with patch("builtins.input", return_value="customer.email, customer.unknown"):
        errors = user_input_uniqueness(schema, [])

    assert len(errors) == 1
    assert "customer.unknown" in errors[0]
    assert "not defined" in errors[0]


def test_not_unique_constraints_flags_pk_or_uk():
    schema = parse(USER_INPUT_SCHEMA)
    with patch("builtins.input", return_value="customer.display_name, CUSTOMER.EMAIL"):
        errors = user_input_not_uniqueness(schema, [])

    assert len(errors) == 1
    assert "CUSTOMER.email" in errors[0]
    assert "explicitly defined" in errors[0]


def test_not_unique_constraints_returns_errors_list_for_unknown_attribute():
    schema = parse(USER_INPUT_SCHEMA)
    with patch("builtins.input", return_value="customer.unknown"):
        errors = user_input_not_uniqueness(schema, [])

    assert isinstance(errors, list)
    assert len(errors) == 1
    assert "customer.unknown" in errors[0]


def test_parent_column_must_be_unique():
    schema = Schema(entities={
        "PARENT": Entity(name="PARENT", attributes={
            "code": Attribute(name="code", type="string")
        })
    })
    fk = Attribute(
        name="parent_code",
        type="string",
        keys=["FK"],
        references="PARENT",
        references_column="code",
        line=12,
    )

    errors = check_parent_attribute_unique(schema, "CHILD", fk, [])

    assert len(errors) == 1
    assert "PARENT.code" in errors[0]
    assert "not PK or UK" in errors[0]


def test_parent_column_must_exist():
    schema = Schema(entities={
        "PARENT": Entity(name="PARENT", attributes={})
    })
    fk = Attribute(
        name="parent_id",
        type="int",
        keys=["FK"],
        references="PARENT",
        references_column=None,
        line=8,
    )

    errors = check_parent_attribute_unique(schema, "CHILD", fk, [])

    assert len(errors) == 1
    assert "no matching attribute" in errors[0]


def test_one_to_one_foreign_key_must_be_unique():
    schema = parse("""erDiagram
    PARENT {
        int id PK
    }
    CHILD {
        int child_id PK
        int parent_id FK "references PARENT"
    }
    PARENT ||--|| CHILD : has
""")

    errors = relationship_fk_checks(schema, [])

    assert len(errors) == 1
    assert "CHILD.parent_id" in errors[0]
    assert "1:1" in errors[0]


def test_one_to_many_foreign_key_must_not_be_unique():
    schema = parse("""erDiagram
    PARENT {
        int id PK
    }
    CHILD {
        int child_id PK
        int parent_id FK, UK "references PARENT"
    }
    PARENT ||--o{ CHILD : has
""")

    errors = relationship_fk_checks(schema, [])

    assert len(errors) == 1
    assert "CHILD.parent_id" in errors[0]
    assert "tagged UK" in errors[0]


def test_many_to_many_relationship_is_skipped():
    schema = parse("""erDiagram
    LEFT_ENTITY {
        int right_id FK "references RIGHT_ENTITY"
    }
    RIGHT_ENTITY {
        int left_id FK "references LEFT_ENTITY"
    }
    LEFT_ENTITY }o--o{ RIGHT_ENTITY : connects
""")

    assert relationship_fk_checks(schema, []) == []


def test_fk_helper_functions_preserve_the_errors_list():
    fk = Attribute(name="parent_id", type="int", keys=["FK"])
    errors = ["existing error"]

    assert check_one_to_one_fk_unique("CHILD", fk, errors) is errors
    assert "CHILD.parent_id" in errors[-1]

    fk.keys.append("UK")
    assert check_one_to_many_fk_not_unique("CHILD", fk, errors) is errors
    assert "tagged UK" in errors[-1]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
