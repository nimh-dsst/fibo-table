"""Linked role presets and compatibility-checked batch operations."""

from __future__ import annotations

import pandas as pd

from fibo_table.assignments import (
    SCHEMA,
    assignment_values,
    ensure_unique_recordings,
    group_definitions,
    validate,
)
from fibo_table.stores import Block


def apply_assignment_group(
    table: pd.DataFrame,
    name: str,
    values: dict,
    row_ids: list[str],
    blocks: dict[str, Block],
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Link compatible rows to a preset; return errors by row ID for skipped rows.

    Replace all role settings, including unassigned optional roles. Preserve
    recording IDs, subject/site IDs, datetimes, and datetime precision.
    """
    name = name.strip()
    if not name:
        raise ValueError("Enter an assignment group name.")
    selected = set(row_ids)
    if not selected.issubset(set(table["row_id"])):
        raise ValueError("A selected recording row no longer exists.")
    settings = {**assignment_values(values), "assignment_group": name}
    result = table.copy()
    failures = {}
    compatible = []
    for row in table[table["row_id"].isin(selected)].to_dict("records"):
        block = blocks.get(row["block_path"])
        errors, _ = (
            validate({**row, **settings}, block)
            if block
            else (["Upload this block's metadata to check compatibility."], [])
        )
        if errors:
            failures[row["row_id"]] = errors
        else:
            compatible.append(row["row_id"])
    selection = result["row_id"].isin(compatible)
    for field, value in settings.items():
        result.loc[selection, field] = value
    return result.astype(SCHEMA), failures


def create_assignment_group(
    table: pd.DataFrame,
    groups: dict[str, dict],
    name: str,
    source_row_id: str,
    blocks: dict[str, Block],
) -> tuple[pd.DataFrame, dict[str, dict]]:
    """Create a unique named preset from a configured row and link that row."""
    name = name.strip()
    if not name:
        raise ValueError("Enter an assignment group name.")
    if any(existing.casefold() == name.casefold() for existing in groups):
        raise ValueError("An assignment group with that name already exists.")
    source = table[table["row_id"] == source_row_id]
    if len(source) != 1:
        raise ValueError("Choose a saved recording row as the group's source.")
    values = assignment_values(source.iloc[0].to_dict())
    result, failures = apply_assignment_group(
        table, name, values, [source_row_id], blocks
    )
    if failures:
        raise ValueError(
            "Cannot create group: "
            + " ".join(error for errors in failures.values() for error in errors)
        )
    return result, {**groups, name: values}


def update_assignment_group(
    table: pd.DataFrame,
    groups: dict[str, dict],
    name: str,
    values: dict,
    blocks: dict[str, Block],
) -> tuple[pd.DataFrame, dict[str, dict], dict[str, list[str]]]:
    """Update every linked row atomically after validating all member blocks."""
    if name not in groups:
        raise ValueError("The assignment group no longer exists.")
    members = table.loc[table["assignment_group"] == name, "row_id"].tolist()
    if not members:
        raise ValueError(
            "Apply the group to a recording before editing its assignments."
        )
    result, failures = apply_assignment_group(table, name, values, members, blocks)
    if failures:
        return table.copy(), dict(groups), failures
    return result, {**groups, name: assignment_values(values)}, {}


def unlink_assignment_group(table: pd.DataFrame, row_ids: list[str]) -> pd.DataFrame:
    """Remove group links while retaining the rows' current role assignments."""
    result = table.copy()
    if not set(row_ids).issubset(set(table["row_id"])):
        raise ValueError("A selected recording row no longer exists.")
    result.loc[result["row_id"].isin(row_ids), "assignment_group"] = pd.NA
    return result


def delete_assignment_group(
    table: pd.DataFrame, groups: dict[str, dict], name: str
) -> tuple[pd.DataFrame, dict[str, dict]]:
    """Delete a preset and unlink its members, retaining all saved assignments.

    Both linked and unused groups can be deleted without source metadata.
    Other group definitions, recording rows, roles, and dtypes are preserved.
    The supplied table and group definitions are left unchanged.
    """
    if name not in groups:
        raise ValueError("The assignment group no longer exists.")
    members = table.loc[table["assignment_group"] == name, "row_id"].tolist()
    result = unlink_assignment_group(table, members)
    definitions = {
        group_name: settings
        for group_name, settings in groups.items()
        if group_name != name
    }
    return result, definitions


def merge_grouped_assignments(
    table: pd.DataFrame,
    incoming: pd.DataFrame,
    groups: dict[str, dict],
) -> tuple[pd.DataFrame, dict[str, dict]]:
    """Append a CSV table, restoring groups without overwriting existing presets."""
    combined = pd.concat([table, incoming], ignore_index=True)
    try:
        ensure_unique_recordings(combined)
    except ValueError as error:
        raise ValueError(f"The CSV overlaps existing rows. {error}") from error
    result_groups = dict(groups)
    existing_names = {name.casefold(): name for name in groups}
    replacements = {}
    for name, values in group_definitions(incoming).items():
        canonical = existing_names.get(name.casefold())
        if canonical is not None:
            if groups[canonical] != values:
                raise ValueError(
                    f"Group {name!r} has different assignments. "
                    "Rename the imported group or use a separate session."
                )
            replacements[name] = canonical
        else:
            result_groups[name] = values
    combined["assignment_group"] = combined["assignment_group"].replace(replacements)
    group_definitions(combined)
    return combined.astype(SCHEMA), result_groups
