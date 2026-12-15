"""Labeled auxiliary stream references and metadata validation."""

from __future__ import annotations

import json

import pandas as pd

from fibo_table.stores import Block


def encode_data_streams(streams: list[dict]) -> str:
    """Encode scalar stream settings as canonical JSON for a DataFrame cell.

    Each reference has a label, exact store name, and TDT channel identifier.
    Incomplete configuration can remain a draft; invalid shapes and unknown
    fields are rejected. Sample arrays never belong in these references.
    """
    if not isinstance(streams, list):
        raise ValueError("Data streams must be a JSON list.")
    normalized = []
    for stream in streams:
        if not isinstance(stream, dict) or set(stream) - {"label", "store", "channel"}:
            raise ValueError(
                "Each data stream needs only label, store, and channel fields."
            )
        reference = {}
        for field in ("label", "store", "channel"):
            value = stream.get(field)
            expected = int if field == "channel" else str
            if value is not None and type(value) is not expected:
                raise ValueError(
                    f"Data stream {field} must be {expected.__name__} or null."
                )
            reference[field] = value.strip() if field == "label" and value else value
        normalized.append(reference)
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"))


def data_stream_references(row: dict) -> list[dict]:
    """Read a row's data streams; earlier rows without the column have none."""
    encoded = row.get("data_streams")
    if pd.api.types.is_scalar(encoded) and (
        encoded is None or pd.isna(encoded) or encoded == ""
    ):
        return []
    try:
        streams = json.loads(encoded)
    except (TypeError, ValueError) as error:
        raise ValueError("Data streams contain invalid JSON.") from error
    return json.loads(encode_data_streams(streams))


def data_stream_assignments(streams: list[dict]) -> dict[str, str]:
    """Return collection settings for ``update_assignments`` or a group preset."""
    return {"data_streams": encode_data_streams(streams)}


def validate_data_streams(
    streams: list[dict], block: Block
) -> tuple[list[str], list[str]]:
    """Check labels and stream/channel identity without decoding waveform values.

    Labels are required and unique within the data-stream collection, ignoring
    case and surrounding whitespace. Unknown channel metadata remains pending.
    No scientific meaning or binary encoding is inferred from the source name.
    """
    try:
        streams = json.loads(encode_data_streams(streams))
    except ValueError as error:
        return [str(error)], []
    errors, pending = [], []
    labels = set()
    for stream in streams:
        label = stream["label"]
        title = "Data stream" + (f" {label!r}" if label else "")
        if not label:
            errors.append(f"{title}: enter a data stream label.")
        elif label.casefold() in labels:
            errors.append("All data streams must have different labels.")
        else:
            labels.add(label.casefold())
        store = block.store(stream["store"])
        if store is None or store.kind != "streams" or not store.available:
            errors.append(
                f"{title}: the selected source is not an available streams store."
            )
            continue
        if store.stream_verification_note:
            pending.append(f"{title}: {store.stream_verification_note}")
        channel = stream["channel"]
        if channel is None or channel < 1:
            errors.append(f"{title}: choose a positive channel number.")
        elif store.channels and channel not in store.channels:
            errors.append(f"{title}: channel {channel} is not in this store.")
        elif not store.channels:
            pending.append(f"{title}: channel availability is not in the listing.")
    return errors, pending
