"""Labeled timebase collections, legacy conversion, and metadata validation."""

from __future__ import annotations

import json
import math

import pandas as pd

from fibo_table.stores import Block

TIMEBASE_TYPES = ("epoc", "stream")
LEGACY_FIELDS = tuple(
    f"timebase_{kind}_{field}"
    for kind in TIMEBASE_TYPES
    for field in (
        ("store", "label", "edge", "event")
        if kind == "epoc"
        else ("store", "channel", "label", "edge", "event", "trim")
    )
)


def _value(row: dict, field: str):
    value = row.get(field)
    return value if value is not None and pd.notna(value) else None


def encode_references(references: list[dict]) -> str:
    """Encode scalar reference settings as canonical JSON for a DataFrame cell.

    Configuration errors may remain in drafts. Invalid shapes and nonscalar
    values are rejected so CSV import cannot introduce unrecognized settings.
    """
    if not isinstance(references, list):
        raise ValueError("Timebase references must be a JSON list.")
    normalized = []
    for reference in references:
        if (
            not isinstance(reference, dict)
            or reference.get("type") not in TIMEBASE_TYPES
        ):
            raise ValueError("Each timebase reference needs type epoc or stream.")
        kind = reference["type"]
        fields = ("store", "label", "edge", "event") + (
            ("channel", "trim") if kind == "stream" else ()
        )
        if set(reference) - {"type", *fields}:
            raise ValueError("A timebase reference contains unsupported fields.")
        result = {"type": kind}
        for field in fields:
            value = reference.get(field)
            if value is not None:
                expected = int if field in ("event", "channel") else str
                if type(value) is not expected:
                    raise ValueError(
                        f"Timebase {field} must be {expected.__name__} or null."
                    )
                if field == "label":
                    value = value.strip()
            result[field] = value
        normalized.append(result)
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"))


def timebase_references(row: dict) -> list[dict]:
    """Read the complete collection, falling back to earlier single-role columns.

    An explicit empty JSON list clears all references. Missing collection values
    retain the legacy epoc and stream settings, including incomplete drafts.
    """
    encoded = _value(row, "timebase_references")
    if encoded is not None and str(encoded).strip():
        try:
            references = json.loads(encoded)
        except (TypeError, ValueError) as error:
            raise ValueError("Timebase references contain invalid JSON.") from error
        return json.loads(encode_references(references))
    references = []
    for kind in TIMEBASE_TYPES:
        role = f"timebase_{kind}"
        if not _value(row, f"{role}_store"):
            continue
        reference = {"type": kind}
        for field in ("store", "label", "edge", "event") + (
            ("channel", "trim") if kind == "stream" else ()
        ):
            value = _value(row, f"{role}_{field}")
            if value is not None and field in ("channel", "event"):
                if int(value) == value:
                    value = int(value)
            reference[field] = value
        references.append(reference)
    return references


def reference_assignments(references: list[dict]) -> dict:
    """Return collection settings and first-of-type legacy compatibility fields."""
    encoded = encode_references(references)
    values = dict.fromkeys(LEGACY_FIELDS)
    values["timebase_references"] = encoded
    seen = set()
    for reference in json.loads(encoded):
        role = f"timebase_{reference['type']}"
        if role not in seen:
            seen.add(role)
            values.update(
                {
                    f"{role}_{key}": (
                        None if isinstance(value, str) and not value.strip() else value
                    )
                    for key, value in reference.items()
                    if key != "type"
                }
            )
    return values


def validate_references(
    references: list[dict], block: Block
) -> tuple[list[str], list[str]]:
    """Validate every reference against its block, without loading waveforms."""
    try:
        references = json.loads(encode_references(references))
    except ValueError as error:
        return [str(error)], []
    errors, pending = [], []
    labels = set()
    for reference in references:
        kind = reference["type"]
        label = reference.get("label")
        title = f"Timebase {kind}" + (f" {label!r}" if label else "")
        if not label or not label.strip():
            errors.append(f"{title}: enter a timebase label.")
        elif label.strip().casefold() in labels:
            errors.append("All references must have different timebase labels.")
        else:
            labels.add(label.strip().casefold())
        store = block.store(reference.get("store"))
        expected = "epocs" if kind == "epoc" else "streams"
        if store is None or store.kind != expected or not store.available:
            errors.append(
                f"{title}: the selected source is not an available {expected} store."
            )
            continue
        if kind == "stream":
            if store.stream_verification_note:
                pending.append(f"{title}: {store.stream_verification_note}")
            channel = reference.get("channel")
            if not isinstance(channel, int) or isinstance(channel, bool) or channel < 1:
                errors.append(f"{title}: choose a positive channel number.")
            elif store.channels and channel not in store.channels:
                errors.append(f"{title}: channel {channel} is not in this store.")
            elif not store.channels:
                pending.append(f"{title}: channel availability is not in the listing.")
            if reference.get("trim") not in ("align_only", "high_only"):
                errors.append(f"{title}: choose a trimming mode.")
            pending.append(
                f"{title}: binary values and transitions need waveform data."
            )
        edge = reference.get("edge")
        if edge not in ("onset", "offset"):
            errors.append(f"{title}: choose onset or offset for time zero.")
        event = reference.get("event")
        if not isinstance(event, int) or isinstance(event, bool) or event < 1:
            errors.append(f"{title}: choose an event number starting at 1.")
        elif kind == "epoc" and edge in ("onset", "offset"):
            times = store.onsets if edge == "onset" else store.offsets
            if times is None:
                pending.append(f"{title}: event timestamps have not been checked.")
            elif event > len(times) or not math.isfinite(times[event - 1]):
                errors.append(f"{title}: event {event} has no usable {edge} timestamp.")
    return errors, pending
