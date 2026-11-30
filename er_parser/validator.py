from typing import List

from models import Schema


def user_input_uniqueness (schema: Schema, errors: List[str]) -> Schema:
    # This function adds additional uniqueness constraints not explicitly defined in the Mermaid diagram
    constraints = input("Enter additional uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): ")
    uniqueness_constraints = [constraint.strip() for constraint in constraints.split(",") if constraint.strip()]
    for entity in schema.entities.values():
        for attr in entity.attributes.values():
            if f"{entity.name}.{attr.name}" in uniqueness_constraints:
                if "UK" not in attr.keys:
                    errors.append(f"Uniqueness constraint for {entity.name}.{attr.name} is not explicitly defined in the Mermaid diagram.")

    return errors