"""Reviewable batch recording drafts, independent of Streamlit."""

from __future__ import annotations

from uuid import uuid4

import pandas as pd

from fibo_table.assignments import RECORD_FIELDS, empty_table, is_set
from fibo_table.session import DEFAULT_DATETIME_PRECISION, parse_synapse_datetime
from fibo_table.stores import Block

BATCH_FIELDS = (*RECORD_FIELDS, "assignment_group", "include")
BATCH_SCHEMA = {**dict.fromkeys(BATCH_FIELDS, "string"), "include": "boolean"}


def single_site(table: pd.DataFrame) -> str | None:
    """Return the sole saved site, or no default when sites are ambiguous."""
    sites = table.loc[table["site_id"].map(is_set), "site_id"].unique()
    return str(sites[0]) if len(sites) == 1 else None


def _same(left, right) -> bool:
    return (not is_set(left) and not is_set(right)) or (
        is_set(left) and is_set(right) and left == right
    )


def _new_draft(
    block: Block, site: str | None, group: str | None, table: pd.DataFrame
) -> dict:
    session = parse_synapse_datetime(block.path, DEFAULT_DATETIME_PRECISION)
    saved = table[table["block_path"] == block.path]
    latest = saved.iloc[-1].to_dict() if not saved.empty else {}
    return {
        "row_id": str(uuid4()),
        "tank_path": block.tank,
        "block_path": block.path,
        "subject_id": latest.get("subject_id", block.subject_id),
        "site_id": site,
        "session_datetime": latest.get(
            "session_datetime", session.isoformat() if session else None
        ),
        "session_datetime_precision": latest.get(
            "session_datetime_precision", DEFAULT_DATETIME_PRECISION
        ),
        "assignment_group": group,
        "include": True,
    }


def sync_saved_batch_groups(drafts: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """Mirror saved group memberships by row ID, including ungrouped rows.

    The assignment table used by Summary overrides every saved row's batch
    group. Group choices on new drafts and all other pending cells are retained.
    """
    result = drafts.copy()
    groups = table.set_index("row_id")["assignment_group"]
    saved = result["row_id"].isin(groups.index)
    result.loc[saved, "assignment_group"] = result.loc[saved, "row_id"].map(groups)
    return result


def reconcile_batch_rows(
    drafts: pd.DataFrame | None,
    table: pd.DataFrame,
    blocks: dict[str, Block],
    group_names: list[str],
    *,
    previous_table: pd.DataFrame | None = None,
    previous_groups: list[str] | None = None,
) -> pd.DataFrame:
    """Add discovered blocks and saved rows while retaining pending edits.

    Saved details take precedence over detection. External recording edits
    refresh recording fields that have no pending batch edit. Saved group
    memberships always match the assignment table, including null memberships.
    Removed saved rows disappear.
    A sole group/site supplies new defaults; adding a second group clears the
    automatic choice on unsaved rows so a group must be chosen explicitly.
    """
    previous_table = empty_table() if previous_table is None else previous_table
    previous_groups = [] if previous_groups is None else previous_groups
    previous = previous_table.set_index("row_id").to_dict("index")
    saved = table.set_index("row_id").to_dict("index")
    group = group_names[0] if len(group_names) == 1 else None
    old_group = previous_groups[0] if len(previous_groups) == 1 else None
    site, old_site = single_site(table), single_site(previous_table)
    rows = []
    for row in [] if drafts is None else drafts.to_dict("records"):
        row_id = row["row_id"]
        if row["block_path"] not in blocks or (
            row_id in previous and row_id not in saved
        ):
            continue
        if row_id in saved:
            for field in RECORD_FIELDS[1:]:
                if row_id in previous and _same(row[field], previous[row_id][field]):
                    row[field] = saved[row_id][field]
        else:
            if not _same(group, old_group) and _same(
                row["assignment_group"], old_group
            ):
                row["assignment_group"] = group
            if not _same(site, old_site) and _same(row["site_id"], old_site):
                row["site_id"] = site
        if (
            is_set(row["assignment_group"])
            and row["assignment_group"] not in group_names
        ):
            row["assignment_group"] = None
        rows.append(row)
    known_ids = {row["row_id"] for row in rows}
    for row_id, row in saved.items():
        if row_id not in known_ids and row["block_path"] in blocks:
            rows.append(
                {
                    **{field: row[field] for field in RECORD_FIELDS[1:]},
                    "row_id": row_id,
                    "assignment_group": row["assignment_group"],
                    "include": True,
                }
            )
    represented = {row["block_path"] for row in rows}
    for path in sorted(blocks):
        if path not in represented:
            rows.append(_new_draft(blocks[path], site, group, table))
    return sync_saved_batch_groups(
        pd.DataFrame(rows, columns=BATCH_FIELDS).astype(BATCH_SCHEMA), table
    )


def expand_batch_rows(
    drafts: pd.DataFrame,
    block_paths: list[str],
    count: int,
    table: pd.DataFrame,
    blocks: dict[str, Block],
    group_names: list[str],
) -> pd.DataFrame:
    """Append ``count`` extra subject/site drafts per selected recording block.

    New rows retain detected subject/session and unambiguous group/site defaults.
    Users must edit the subject or site to distinguish otherwise duplicate rows.
    No saved recordings or group memberships change here.
    """
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError(
            "Enter a positive integer number of additional subjects/sites."
        )
    if not block_paths or not set(block_paths).issubset(blocks):
        raise ValueError("Choose uploaded recording blocks to expand.")
    site = single_site(table)
    group = group_names[0] if len(group_names) == 1 else None
    rows = [
        _new_draft(blocks[path], site, group, table)
        for path in sorted(blocks)
        if path in block_paths
        for _ in range(count)
    ]
    return pd.concat([drafts, pd.DataFrame(rows)], ignore_index=True).astype(
        BATCH_SCHEMA
    )
