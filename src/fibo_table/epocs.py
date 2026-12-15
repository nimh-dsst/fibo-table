"""Read-only event tables from discovered epoc metadata."""

from __future__ import annotations

import math

import pandas as pd

from fibo_table.stores import Store


def epoc_event_frame(store: Store) -> pd.DataFrame:
    """Display SDK epoc intervals without loading waveform samples.

    Event numbers start at one. Finite timestamps are block-relative seconds;
    unavailable or non-finite timestamps remain null with an explicit status.
    A positive infinite offset is open-ended. Unequal sequence lengths retain
    every event and mark its missing edge. SDK-provided interval boundaries
    can include a next-onset offset for onset-only stores; this table does not
    infer observed transitions or change the stored metadata.
    """
    if store.kind != "epocs":
        raise ValueError("Choose an epoc store to inspect event timestamps.")
    onsets = store.onsets if store.onsets is not None else ()
    offsets = store.offsets if store.offsets is not None else ()
    rows = []
    for index in range(max(len(onsets), len(offsets))):
        row = {"Event": index + 1}
        for edge, times in (("Onset", onsets), ("Offset", offsets)):
            value = times[index] if index < len(times) else None
            if value is None:
                status = "Not available"
            elif edge == "Offset" and value == math.inf:
                status = "Open-ended"
            elif not math.isfinite(value):
                status = "Non-finite"
            else:
                status = "Available"
            row[f"{edge} (s)"] = value if status == "Available" else None
            row[f"{edge} status"] = status
        rows.append(row)
    schema = {
        "Event": "Int64",
        "Onset (s)": "Float64",
        "Offset (s)": "Float64",
        "Onset status": "string",
        "Offset status": "string",
    }
    return pd.DataFrame(rows, columns=schema).astype(schema)
