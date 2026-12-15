"""DataFrame schema and validation independent of the Streamlit interface."""

from __future__ import annotations

from datetime import datetime
from io import StringIO
from uuid import uuid4

import pandas as pd

from fibo_table.data_streams import (
    data_stream_assignments,
    data_stream_references,
    validate_data_streams,
)
from fibo_table.session import DEFAULT_DATETIME_PRECISION, truncate_datetime
from fibo_table.stores import Block
from fibo_table.timebases import (
    LEGACY_FIELDS,
    reference_assignments,
    timebase_references,
    validate_references,
)

SIGNAL_ROLES = {
    "experimental_signal": "Experimental signal",
    "isosbestic_signal": "Isosbestic signal",
    "experimental_raw_signal": "Experimental raw signal",
    "experimental_modulating_signal": "Experimental modulating signal",
    "isosbestic_raw_signal": "Isosbestic raw signal",
    "isosbestic_modulating_signal": "Isosbestic modulating signal",
}
STREAM_ROLES = (*SIGNAL_ROLES, "timebase_stream")
TIMEBASES = ("timebase_epoc", "timebase_stream")

RECORD_FIELDS = (
    "row_id",
    "tank_path",
    "block_path",
    "subject_id",
    "site_id",
    "session_datetime",
    "session_datetime_precision",
)
RECORDING_KEY = ("block_path", "subject_id", "site_id", "session_datetime")
#: Assignment column names mapped to their pandas nullable dtype names.
SCHEMA = dict.fromkeys(RECORD_FIELDS, "string")
for role in STREAM_ROLES:
    SCHEMA[f"{role}_store"] = "string"
    SCHEMA[f"{role}_channel"] = "Int64"
SCHEMA["timebase_epoc_store"] = "string"
for role in TIMEBASES:
    SCHEMA[f"{role}_label"] = "string"
    SCHEMA[f"{role}_edge"] = "string"
    SCHEMA[f"{role}_event"] = "Int64"  # One-based event number in the UI and export.
SCHEMA["timebase_stream_trim"] = "string"
SCHEMA["timebase_references"] = "string"
SCHEMA["data_streams"] = "string"
ASSIGNMENT_FIELDS = tuple(field for field in SCHEMA if field not in RECORD_FIELDS)
SCHEMA["assignment_group"] = "string"


def assignment_values(row: dict) -> dict:
    """Extract all role settings, keeping recording metadata outside a group."""
    values = {
        field: row.get(field) if is_set(row.get(field)) else None
        for field in ASSIGNMENT_FIELDS
    }
    values.update(reference_assignments(timebase_references(row)))
    values.update(data_stream_assignments(data_stream_references(row)))
    return values


def group_definitions(table: pd.DataFrame) -> dict[str, dict]:
    """Reconstruct linked groups, rejecting conflicting member assignments."""
    groups: dict[str, dict] = {}
    names: dict[str, str] = {}
    for row in table.to_dict("records"):
        name = row.get("assignment_group")
        if not is_set(name):
            continue
        name = str(name).strip()
        canonical = names.setdefault(name.casefold(), name)
        if canonical != name:
            raise ValueError(
                "Assignment group names must use consistent capitalization."
            )
        values = assignment_values(row)
        if name in groups and groups[name] != values:
            raise ValueError(
                f"Assignment group {name!r} has conflicting role assignments."
            )
        groups[name] = values
    return groups


def empty_table() -> pd.DataFrame:
    return pd.DataFrame(
        {name: pd.Series(dtype=dtype) for name, dtype in SCHEMA.items()}
    )


def is_set(value: object) -> bool:
    return value is not None and not pd.isna(value) and str(value).strip() != ""


def ensure_unique_recordings(table: pd.DataFrame) -> None:
    """Reject repeated row IDs or block/subject/site/session combinations."""
    if table["row_id"].duplicated().any():
        raise ValueError("The table contains duplicate row IDs.")
    if table.duplicated(subset=list(RECORDING_KEY)).any():
        raise ValueError(
            "The table contains duplicate recording rows for the same block, "
            "subject, site, and session. Use Edit Existing to correct the existing row."
        )


def create_row(
    table: pd.DataFrame,
    block: Block,
    subject: str,
    site: str,
    session: datetime | None,
    *,
    precision: str = DEFAULT_DATETIME_PRECISION,
) -> pd.DataFrame:
    if not subject.strip() or not site.strip() or session is None:
        raise ValueError("Enter subject ID, site ID, and both session date and time.")
    row = {
        "row_id": str(uuid4()),
        "tank_path": block.tank,
        "block_path": block.path,
        "subject_id": subject.strip(),
        "site_id": site.strip(),
        "session_datetime": truncate_datetime(session, precision).isoformat(
            timespec="seconds"
        ),
        "session_datetime_precision": precision,
    }
    addition = pd.DataFrame([row]).reindex(columns=SCHEMA).astype(SCHEMA)
    result = pd.concat([table, addition], ignore_index=True).astype(SCHEMA)
    ensure_unique_recordings(result)
    return result


def remove_row(table: pd.DataFrame, row_id: str) -> pd.DataFrame:
    """Remove exactly one saved row by ID, preserving every other assignment.

    Recording files and shared block metadata are unaffected. Group definitions
    are managed separately, so removing a group's last member need not delete
    its session preset. The returned table has a fresh positional index.
    """
    selection = table["row_id"].eq(row_id).fillna(False)
    if selection.sum() != 1:
        raise ValueError(
            "The selected recording row no longer exists or is not unique."
        )
    return table.loc[~selection].copy().reset_index(drop=True)


def validate(row: dict, block: Block) -> tuple[list[str], list[str]]:
    """Return configuration errors and checks requiring recording data."""
    errors: list[str] = []
    pending: list[str] = []
    for field, label in (("subject_id", "Subject ID"), ("site_id", "Site ID")):
        if not is_set(row.get(field)):
            errors.append(f"{label} is required.")
    try:
        session = datetime.fromisoformat(str(row.get("session_datetime", "")))
    except ValueError:
        errors.append("A valid session date and time are required.")
    else:
        try:
            if session != truncate_datetime(
                session, row.get("session_datetime_precision", "second")
            ):
                errors.append(
                    "Session date/time does not match its selected precision."
                )
        except ValueError as error:
            errors.append(str(error))
    if not is_set(row.get("experimental_signal_store")):
        errors.append("Choose an experimental signal.")

    for role in SIGNAL_ROLES:
        name = row.get(f"{role}_store")
        if not is_set(name):
            continue
        title = SIGNAL_ROLES[role]
        store = block.store(str(name))
        expected = "streams"
        if store is None or store.kind != expected or not store.available:
            errors.append(
                f"{title}: the selected source is not an available {expected} store."
            )
            continue
        if store.stream_verification_note:
            pending.append(f"{title}: {store.stream_verification_note}")
        channel = row.get(f"{role}_channel")
        if not is_set(channel) or int(channel) != channel or int(channel) < 1:
            errors.append(f"{title}: choose a positive channel number.")
        elif store.channels and int(channel) not in store.channels:
            errors.append(f"{title}: channel {channel} is not in this store.")
        elif not store.channels:
            pending.append(f"{title}: channel availability is not in the listing.")
    try:
        timebase_errors, timebase_pending = validate_references(
            timebase_references(row), block
        )
    except ValueError as error:
        errors.append(str(error))
    else:
        errors.extend(timebase_errors)
        pending.extend(timebase_pending)
    try:
        data_errors, data_pending = validate_data_streams(
            data_stream_references(row), block
        )
    except ValueError as error:
        errors.append(str(error))
    else:
        errors.extend(data_errors)
        pending.extend(data_pending)
    return errors, pending


def update_assignments(table: pd.DataFrame, row_id: str, values: dict) -> pd.DataFrame:
    result = table.copy()
    selection = result["row_id"] == row_id
    if selection.sum() != 1:
        raise ValueError("The selected recording row no longer exists.")
    values = dict(values)
    if is_set(values.get("data_streams")):
        values.update(data_stream_assignments(data_stream_references(values)))
    if is_set(values.get("timebase_references")):
        values.update(reference_assignments(timebase_references(values)))
    elif set(LEGACY_FIELDS) & values.keys() and is_set(
        result.loc[selection, "timebase_references"].iloc[0]
    ):
        # Earlier callers edit the first reference of each type through scalar fields.
        previous = result.loc[selection].iloc[0].to_dict()
        references = timebase_references(previous)
        patched = {**previous, **values, "timebase_references": None}
        for kind in ("epoc", "stream"):
            if not any(field.startswith(f"timebase_{kind}_") for field in values):
                continue
            replacement = next(
                (r for r in timebase_references(patched) if r["type"] == kind), None
            )
            index = next(
                (i for i, r in enumerate(references) if r["type"] == kind),
                len(references),
            )
            if index < len(references):
                references.pop(index)
            if replacement is not None:
                references.insert(index, replacement)
        values.update(reference_assignments(references))
    for field, value in values.items():
        if field not in SCHEMA:
            raise ValueError(f"Unknown assignment field: {field}")
        result.loc[selection, field] = value
    if {"session_datetime", "session_datetime_precision"} & values.keys():
        row = result.loc[selection].iloc[0]
        session = datetime.fromisoformat(row["session_datetime"])
        result.loc[selection, "session_datetime"] = truncate_datetime(
            session, row["session_datetime_precision"]
        ).isoformat(timespec="seconds")
    ensure_unique_recordings(result)
    return result.astype(SCHEMA)


def export_csv(table: pd.DataFrame, blocks: dict[str, Block]) -> bytes:
    result = table.copy()
    statuses, issues = [], []
    for row in table.to_dict("records"):
        block = blocks.get(row["block_path"])
        errors, pending = (
            validate(row, block) if block else (["Source not uploaded."], [])
        )
        statuses.append("draft" if errors else "configured")
        issues.append("; ".join(errors + pending))
    result["assignment_status"] = statuses
    result["verification_notes"] = issues
    return result.to_csv(index=False).encode("utf-8")


def read_csv(content: bytes) -> pd.DataFrame:
    """Read this app's CSV without turning IDs such as 'NA' into missing values."""
    table = pd.read_csv(
        StringIO(content.decode("utf-8-sig")), keep_default_na=False, dtype="string"
    )
    if "session_datetime_precision" not in table.columns:
        table["session_datetime_precision"] = "second"
    if "assignment_group" not in table.columns:
        table["assignment_group"] = pd.NA
    if "timebase_references" not in table.columns:
        table["timebase_references"] = pd.NA
    if "data_streams" not in table.columns:
        table["data_streams"] = pd.NA
    if set(SCHEMA) - set(table.columns):
        raise ValueError("This CSV is missing assignment columns.")
    table = table[list(SCHEMA)].replace("", pd.NA).astype(SCHEMA)
    table["assignment_group"] = table["assignment_group"].str.strip().replace("", pd.NA)
    if table[["block_path", "row_id"]].isna().any().any():
        raise ValueError("CSV contains missing blocks or row IDs.")
    for field in ("subject_id", "site_id"):
        table[field] = table[field].str.strip().replace("", pd.NA)
    if table[["subject_id", "site_id", "session_datetime"]].isna().any().any():
        raise ValueError("CSV contains missing recording details.")
    sessions = []
    for value, precision in zip(
        table["session_datetime"], table["session_datetime_precision"], strict=True
    ):
        session = datetime.fromisoformat(value)
        if session != truncate_datetime(session, precision):
            raise ValueError("Session date/time does not match its selected precision.")
        sessions.append(session.isoformat(timespec="seconds"))
    table["session_datetime"] = pd.Series(sessions, index=table.index, dtype="string")
    ensure_unique_recordings(table)
    for field, dtype in SCHEMA.items():
        if dtype == "Int64" and (table[field].dropna() < 1).any():
            raise ValueError("Channels and event numbers must start at 1.")
    for index, row in enumerate(table.to_dict("records")):
        if is_set(row["data_streams"]):
            table.at[index, "data_streams"] = data_stream_assignments(
                data_stream_references(row)
            )["data_streams"]
        if is_set(row["timebase_references"]):
            settings = reference_assignments(timebase_references(row))
            for field, value in settings.items():
                if field in LEGACY_FIELDS:
                    previous = row[field] if is_set(row[field]) else None
                    if previous != value:
                        raise ValueError(
                            "CSV timebase references conflict with their "
                            "legacy columns."
                        )
                table.at[index, field] = value
    group_definitions(table)
    return table
