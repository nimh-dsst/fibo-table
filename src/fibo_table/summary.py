"""Focused, read-only views of the complete assignment table."""

from __future__ import annotations

import pandas as pd

from fibo_table.assignments import is_set, validate
from fibo_table.data_streams import data_stream_references
from fibo_table.session import format_session_datetime
from fibo_table.stores import Block
from fibo_table.timebases import timebase_references

SUMMARY_VIEWS = (
    "Status",
    "Signals",
    "Data Stream",
    "Raw signals",
    "Modulating signals",
    "Timebases",
)
SIGNAL_VIEWS = {
    "Signals": ("experimental_signal", "isosbestic_signal"),
    "Raw signals": ("experimental_raw_signal", "isosbestic_raw_signal"),
    "Modulating signals": (
        "experimental_modulating_signal",
        "isosbestic_modulating_signal",
    ),
}


def _source(row: dict, role: str):
    store = row.get(f"{role}_store")
    if not is_set(store):
        return pd.NA
    channel = row.get(f"{role}_channel")
    return (
        f"{store} / channel {int(channel)}"
        if is_set(channel)
        else f"{store} / channel unassigned"
    )


def summary_frame(
    table: pd.DataFrame, blocks: dict[str, Block], view: str = "Status"
) -> pd.DataFrame:
    """Project assignments without modifying their data or dropping draft rows.

    Status includes saved group membership, leaving ungrouped cells blank.
    Signal cells include store and channel. Data Stream and Timebases use one row
    per reference, retaining recordings without references with blank cells.
    The hidden index retains block path and row ID across every view.
    """
    if view not in SUMMARY_VIEWS:
        raise ValueError("Choose a supported Summary view.")
    columns = ["Subject", "Site", "Session"]
    if view == "Status":
        columns.insert(0, "Status")
        columns.append("Group")
    elif view in SIGNAL_VIEWS:
        columns += ["Experimental", "Isosbestic"]
    elif view == "Data Stream":
        columns += ["Label", "Store", "Channel"]
    else:
        columns += ["Label", "Type", "Store", "Channel", "Event", "Edge", "Trimming"]
    records, indices = [], []
    for row in table.to_dict("records"):
        base = {
            "Subject": row["subject_id"],
            "Site": row["site_id"],
            "Session": format_session_datetime(
                row["session_datetime"], row.get("session_datetime_precision", "second")
            ),
        }
        if view == "Status":
            block = blocks.get(row["block_path"])
            errors, _ = validate(row, block) if block else (["Source not uploaded"], [])
            entries = [
                {
                    **base,
                    "Status": "Draft" if errors else "Complete",
                    "Group": row.get("assignment_group", pd.NA),
                }
            ]
        elif view in SIGNAL_VIEWS:
            experimental, isosbestic = SIGNAL_VIEWS[view]
            entries = [
                {
                    **base,
                    "Experimental": _source(row, experimental),
                    "Isosbestic": _source(row, isosbestic),
                }
            ]
        elif view == "Data Stream":
            entries = [
                {
                    **base,
                    **{
                        label: stream.get(field)
                        for label, field in (
                            ("Label", "label"),
                            ("Store", "store"),
                            ("Channel", "channel"),
                        )
                    },
                }
                for stream in data_stream_references(row) or [{}]
            ]
        else:
            entries = [
                {
                    **base,
                    **{
                        label: reference.get(field)
                        for label, field in (
                            ("Label", "label"),
                            ("Type", "type"),
                            ("Store", "store"),
                            ("Channel", "channel"),
                            ("Event", "event"),
                            ("Edge", "edge"),
                            ("Trimming", "trim"),
                        )
                    },
                }
                for reference in timebase_references(row) or [{}]
            ]
        records.extend(entries)
        indices.extend(
            (row["block_path"], row["row_id"], number) for number in range(len(entries))
        )
    return pd.DataFrame(
        records,
        columns=columns,
        index=pd.MultiIndex.from_tuples(
            indices, names=["block_path", "row_id", "reference"]
        ),
    ).convert_dtypes()
