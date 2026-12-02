from typing import List

from models import Schema


def user_input_uniqueness (schema: Schema, errors: List[str]) -> Schema:
    # This function adds additional uniqueness constraints not explicitly defined in the Mermaid diagram
    constraints = input("Enter additional uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): ")
    constraints = constraints.lower()
    uniqueness_constraints = [constraint.strip() for constraint in constraints.split(",") if constraint.strip()]
    for entity in schema.entities.values():
        for attr in entity.attributes.values():
            if f"{entity.name.lower()}.{attr.name.lower()}" in uniqueness_constraints:
                if "UK" not in attr.keys and "PK" not in attr.keys:
                    errors.append(f"Uniqueness constraint for {entity.name}.{attr.name} is not explicitly defined in the Mermaid diagram.")
                uniqueness_constraints.remove(f"{entity.name.lower()}.{attr.name.lower()}")
    if len(uniqueness_constraints) > 0:
        errors.append(f"Entity(s) and/or attribute(s) {', '.join(uniqueness_constraints)} is/are not defined in the Mermaid diagram.")
                

    return errors

def user_input_not_uniqueness (schema: Schema, errors: List[str]) -> Schema:
    # This function checks for attributes that are unique but shouldn't be in the Mermaid diagram
    constraints = input("Enter not uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): ")
    constraints = constraints.lower()
    uniqueness_constraints = [constraint.strip() for constraint in constraints.split(",") if constraint.strip()]
    for entity in schema.entities.values():
        for attr in entity.attributes.values():
            if f"{entity.name.lower()}.{attr.name.lower()}" in uniqueness_constraints:
                if "UK" in attr.keys or "PK" in attr.keys:
                    errors.append(f"Uniqueness constraint for {entity.name}.{attr.name} is explicitly defined when it shouldn't be in the Mermaid diagram.")
                uniqueness_constraints.remove(f"{entity.name.lower()}.{attr.name.lower()}")
    if len(uniqueness_constraints) > 0:
        errors.append(f"Entity(s) and/or attribute(s) {', '.join(uniqueness_constraints)} is/are not defined in the Mermaid diagram.")
                

    return errors