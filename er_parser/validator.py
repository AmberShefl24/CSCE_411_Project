from typing import List, Optional

from models import Schema


def user_input_uniqueness (schema: Schema, errors: List[str],
                          constraints: Optional[List[str]] = None) -> List[str]:
    # This function adds additional uniqueness constraints not explicitly defined in the Mermaid diagram
    if constraints is None:
        constraints = input("Enter additional uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): ").split(",")
    uniqueness_constraints = [constraint.strip().lower() for constraint in constraints if constraint.strip()]
    for entity in schema.entities.values():
        for attr in entity.attributes.values():
            if f"{entity.name.lower()}.{attr.name.lower()}" in uniqueness_constraints:
                if "UK" not in attr.keys and "PK" not in attr.keys:
                    errors.append(f"Uniqueness constraint for {entity.name}.{attr.name} is not explicitly defined in the Mermaid diagram.")
                uniqueness_constraints.remove(f"{entity.name.lower()}.{attr.name.lower()}")
    if len(uniqueness_constraints) > 0:
        errors.append(f"Entity(s) and/or attribute(s) {', '.join(uniqueness_constraints)} is/are not defined in the Mermaid diagram.")
                

    return errors

def user_input_not_uniqueness (schema: Schema, errors: List[str],
                               constraints: Optional[List[str]] = None) -> List[str]:
    # This function checks for attributes that are unique but shouldn't be in the Mermaid diagram
    if constraints is None:
        constraints = input("Enter not uniqueness constraints (comma-separated, e.g., 'entity1.attribute1, entity2.attribute2'): ").split(",")
    uniqueness_constraints = [constraint.strip().lower() for constraint in constraints if constraint.strip()]
    for entity in schema.entities.values():
        for attr in entity.attributes.values():
            if f"{entity.name.lower()}.{attr.name.lower()}" in uniqueness_constraints:
                if "UK" in attr.keys or "PK" in attr.keys:
                    errors.append(f"Uniqueness constraint for {entity.name}.{attr.name} is explicitly defined when it shouldn't be in the Mermaid diagram.")
                uniqueness_constraints.remove(f"{entity.name.lower()}.{attr.name.lower()}")
    if len(uniqueness_constraints) > 0:
        errors.append(f"Entity(s) and/or attribute(s) {', '.join(uniqueness_constraints)} is/are not defined in the Mermaid diagram.")

    return errors
                

def relationship_fk_checks(schema: Schema, errors: List[str]) -> List[str]:
    # Runs the FK checks on every 1:1, 1:M and M:1 relationship. M:N is skipped.
    for relationship in schema.relationships:
        if relationship.kind not in ("1:1", "1:N", "N:1"):
            continue

        for child_entity_name, fk_attribute in schema.foreign_keys_for(relationship):
            errors = check_parent_attribute_unique(schema, child_entity_name, fk_attribute, errors)

            if relationship.kind == "1:1":
                errors = check_one_to_one_fk_unique(child_entity_name, fk_attribute, errors)

            if relationship.kind in ("1:N", "N:1"):
                errors = check_one_to_many_fk_not_unique(child_entity_name, fk_attribute, errors)

    return errors


#Checks if the attribute that a foreign key points to in the parent entity is unique (PK or UK)
def check_parent_attribute_unique(schema: Schema, child_entity_name: str,
                                  fk_attribute, errors: List[str]) -> List[str]:
    # The attribute the FK points to (in the parent entity) must be PK or UK.
    parent_entity = schema.entities[fk_attribute.references]
    parent_attribute = parent_entity.attributes.get(fk_attribute.references_column or "")

    if parent_attribute is None:
        errors.append(f"{child_entity_name}.{fk_attribute.name} references {parent_entity.name}, "
                      f"but no matching attribute was found there (line {fk_attribute.line}).")
        
    elif not parent_attribute.is_unique:
        errors.append(f"{child_entity_name}.{fk_attribute.name} references "
                      f"{parent_entity.name}.{parent_attribute.name}, which is not PK or UK "
                      f"(line {fk_attribute.line}).")
    return errors


#Checks that the FK in a 1:1 relationship is unique (PK or UK)
def check_one_to_one_fk_unique(child_entity_name: str, fk_attribute,
                               errors: List[str]) -> List[str]:
    if not fk_attribute.is_unique:
        errors.append(f"{child_entity_name}.{fk_attribute.name} is the FK of a 1:1 relationship "
                      f"but is not PK or UK (line {fk_attribute.line}).")
    return errors

#Checks that the FK in a 1:M or M:1 relationship is not UK
def check_one_to_many_fk_not_unique(child_entity_name: str, fk_attribute,
                                    errors: List[str]) -> List[str]:
    if fk_attribute.is_uk:
        errors.append(f"{child_entity_name}.{fk_attribute.name} is the FK of a 1:M relationship "
                      f"but is tagged UK, which only allows one per parent (line {fk_attribute.line}).")
    return errors