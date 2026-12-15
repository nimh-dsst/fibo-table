import json
from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from fibo_table.assignments import (
    RECORD_FIELDS,
    assignment_values,
    create_row,
    export_csv,
    group_definitions,
    read_csv,
    update_assignments,
    validate,
)
from fibo_table.data_streams import (
    data_stream_assignments,
    data_stream_references,
    encode_data_streams,
    validate_data_streams,
)
from fibo_table.groups import (
    apply_assignment_group,
    create_assignment_group,
    update_assignment_group,
)

STREAMS = [
    {"label": "opto_left", "store": "Inp_", "channel": 3},
    {"label": "force", "store": "Inp_", "channel": 7},
]


def test_multiple_streams_preserve_exact_sources_and_need_no_waveform_format(
    data_block,
):
    streams = [{"label": "  opto_left  ", "store": "Inp_", "channel": 3}, STREAMS[1]]
    settings = data_stream_assignments(streams)
    assert data_stream_references(settings) == STREAMS
    assert settings["data_streams"] == encode_data_streams(STREAMS)
    assert streams[0]["label"] == "  opto_left  "
    assert validate_data_streams(STREAMS, data_block) == ([], [])
    assert validate_data_streams([], data_block) == ([], [])


@pytest.mark.parametrize("value", [None, pd.NA, "", "[]"])
def test_missing_and_empty_collections_are_unassigned(value):
    assert data_stream_references({"data_streams": value}) == []
    assert data_stream_references({}) == []


@pytest.mark.parametrize(
    "streams",
    [
        None,
        {},
        [1],
        [{"label": []}],
        [{"store": {"name": "Inp_"}}],
        [{"channel": True}],
        [{"channel": 1.5}],
        [{"channel": "3"}],
        [{"data": [0, 1, 1]}],
    ],
)
def test_invalid_shapes_and_waveform_payloads_are_rejected(streams):
    with pytest.raises(ValueError):
        encode_data_streams(streams)


@pytest.mark.parametrize("encoded", ["{", "null", "{}", '[{"channel":true}]'])
def test_malformed_collections_are_rejected_on_read(encoded):
    with pytest.raises(ValueError):
        data_stream_references({"data_streams": encoded})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"label": " "}, "label"),
        ({"store": "missing"}, "available streams"),
        ({"store": "Cam1"}, "available streams"),
        ({"store": "inp_"}, "available streams"),
        ({"channel": 0}, "positive channel"),
        ({"channel": None}, "positive channel"),
        ({"channel": 1}, "not in this store"),
    ],
)
def test_every_reference_is_validated(data_block, changes, message):
    errors, _ = validate_data_streams([{**STREAMS[0], **changes}], data_block)
    assert any(message in error for error in errors)


def test_labels_are_distinct_and_unknown_channels_remain_pending(data_block):
    errors, _ = validate_data_streams(
        [STREAMS[0], {**STREAMS[1], "label": " OPTO_LEFT "}], data_block
    )
    assert any("different labels" in error for error in errors)
    errors, pending = validate_data_streams(
        [{"label": "temperature", "store": "Aux_", "channel": 9}], data_block
    )
    assert errors == []
    assert len(pending) == 1 and "channel availability" in pending[0]
    unconfirmed = replace(
        data_block,
        stores=tuple(
            replace(store, recorded=False) if store.name == "Inp_" else store
            for store in data_block.stores
        ),
    )
    errors, pending = validate_data_streams(STREAMS, unconfirmed)
    assert not errors and any("Not found in the uploaded index" in n for n in pending)
    conflicting = replace(
        unconfirmed,
        stores=tuple(
            replace(store, stream_verified=False) if store.name == "Inp_" else store
            for store in unconfirmed.stores
        ),
    )
    assert validate_data_streams(STREAMS, conflicting)[0]


def test_validation_csv_drafts_clearing_and_earlier_tables(
    data_block, table, configured_row
):
    row_id = table.iloc[0].row_id
    assert any(
        "experimental signal" in e
        for e in validate(
            {**table.iloc[0].to_dict(), **data_stream_assignments(STREAMS)}, data_block
        )[0]
    )
    table = update_assignments(table, row_id, configured_row)
    saved = update_assignments(table, row_id, data_stream_assignments(STREAMS))
    assert validate(saved.iloc[0].to_dict(), data_block) == ([], [])
    pd.testing.assert_frame_equal(
        read_csv(export_csv(saved, {data_block.path: data_block})), saved
    )
    draft = update_assignments(
        saved, row_id, data_stream_assignments([{"store": "Inp_"}])
    )
    assert validate(draft.iloc[0].to_dict(), data_block)[0]
    pd.testing.assert_frame_equal(read_csv(export_csv(draft, {})), draft)
    cleared = update_assignments(saved, row_id, data_stream_assignments([]))
    assert data_stream_references(cleared.iloc[0].to_dict()) == []
    older = table.drop(columns="data_streams").to_csv(index=False).encode()
    restored = read_csv(older)
    assert restored.data_streams.isna().all()
    assert assignment_values(restored.iloc[0].to_dict())["data_streams"] == "[]"
    broken = saved.copy()
    broken.loc[0, "data_streams"] = json.dumps({"store": "Inp_"})
    with pytest.raises(ValueError, match="JSON list"):
        read_csv(broken.to_csv(index=False).encode())


def test_groups_validate_each_destination_and_update_atomically(
    data_block, table, configured_row
):
    source = table.iloc[0].row_id
    table = update_assignments(
        table, source, {**configured_row, **data_stream_assignments(STREAMS)}
    )
    second = replace(data_block, path="Tank/Block-002")
    bad = replace(
        data_block,
        path="Tank/Block-003",
        stores=tuple(
            replace(store, channels=(7,)) if store.name == "Inp_" else store
            for store in data_block.stores
        ),
    )
    for block in (second, bad):
        table = create_row(table, block, "001", "right", datetime(2026, 5, 1))
    destinations = table.iloc[1:].row_id.tolist()
    blocks = {b.path: b for b in (data_block, second, bad)}
    grouped, groups = create_assignment_group(table, {}, "Rig", source, blocks)
    grouped, failures = apply_assignment_group(
        grouped, "Rig", groups["Rig"], destinations, blocks
    )
    assert list(failures) == [destinations[1]]
    pd.testing.assert_series_equal(grouped.iloc[2], table.iloc[2])
    pd.testing.assert_frame_equal(
        grouped[list(RECORD_FIELDS)], table[list(RECORD_FIELDS)]
    )
    assert data_stream_references(grouped.iloc[1].to_dict()) == STREAMS
    updated, definitions, failures = update_assignment_group(
        grouped,
        groups,
        "Rig",
        {**groups["Rig"], **data_stream_assignments([STREAMS[1]])},
        blocks,
    )
    assert not failures
    changed_blocks = {**blocks, second.path: replace(bad, path=second.path)}
    preserved, presets, failures = update_assignment_group(
        updated, definitions, "Rig", groups["Rig"], changed_blocks
    )
    assert list(failures) == [destinations[0]]
    pd.testing.assert_frame_equal(preserved, updated)
    assert presets == definitions
    pd.testing.assert_frame_equal(read_csv(export_csv(updated, blocks)), updated)
    assert group_definitions(updated) == definitions
    conflicting = updated.copy()
    conflicting.loc[1, "data_streams"] = encode_data_streams([STREAMS[0]])
    with pytest.raises(ValueError, match="conflicting role assignments"):
        read_csv(export_csv(conflicting, blocks))
    cleared, definitions, failures = update_assignment_group(
        updated,
        definitions,
        "Rig",
        {**definitions["Rig"], **data_stream_assignments([])},
        blocks,
    )
    assert not failures
    assert all(
        data_stream_references(row) == [] for row in cleared.iloc[:2].to_dict("records")
    )
