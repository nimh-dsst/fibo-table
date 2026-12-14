import json
from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from fibo_table.assignments import (
    assignment_values,
    create_row,
    export_csv,
    group_definitions,
    read_csv,
    update_assignments,
    validate,
)
from fibo_table.groups import (
    apply_assignment_group,
    create_assignment_group,
    update_assignment_group,
)
from fibo_table.timebases import (
    encode_references,
    reference_assignments,
    timebase_references,
    validate_references,
)


@pytest.fixture
def references():
    return [
        {
            "type": "epoc",
            "store": "Cam1",
            "label": "video",
            "edge": "onset",
            "event": 2,
        },
        {
            "type": "epoc",
            "store": "Cam1",
            "label": "trial",
            "edge": "offset",
            "event": 1,
        },
        {
            "type": "stream",
            "store": "_465A",
            "channel": 3,
            "label": "behavior",
            "edge": "onset",
            "event": 3,
            "trim": "high_only",
        },
        {
            "type": "stream",
            "store": "Gate",
            "channel": 1,
            "label": "stimulus",
            "edge": "offset",
            "event": 1,
            "trim": "align_only",
        },
    ]


def test_multiple_references_keep_independent_sources_and_settings(block, references):
    row = reference_assignments(references)
    assert timebase_references(row) == references
    assert row["timebase_epoc_event"] == 2
    assert row["timebase_stream_channel"] == 3
    errors, pending = validate_references(references, block)
    assert not errors
    assert len(pending) == 2
    assert all("waveform data" in issue for issue in pending)


@pytest.mark.parametrize(
    ("index", "field", "value", "message"),
    [
        (1, "label", " VIDEO ", "different timebase labels"),
        (3, "label", "", "enter a timebase label"),
        (1, "event", 2, "no usable offset"),
        (1, "event", 3, "no usable offset"),
        (2, "channel", 2, "not in this store"),
        (3, "channel", 0, "positive channel"),
        (3, "event", 0, "starting at 1"),
        (3, "trim", None, "trimming mode"),
        (1, "store", "Gate", "available epocs"),
        (3, "store", "missing", "available streams"),
        (2, "edge", None, "choose onset or offset"),
    ],
)
def test_every_reference_is_validated(block, references, index, field, value, message):
    references[index][field] = value
    assert message in " ".join(validate_references(references, block)[0])


def test_references_survive_csv_and_legacy_column_updates(block, table, references):
    row_id = table.iloc[0].row_id
    table = update_assignments(table, row_id, reference_assignments(references))
    table = update_assignments(
        table,
        row_id,
        {"experimental_signal_store": "_405A", "experimental_signal_channel": 1},
    )
    assert not validate(table.iloc[0].to_dict(), block)[0]
    restored = read_csv(export_csv(table, {block.path: block}))
    pd.testing.assert_frame_equal(restored, table)
    assert timebase_references(restored.iloc[0].to_dict()) == references
    edited = update_assignments(table, row_id, {"timebase_epoc_event": 1})
    expected = [dict(reference) for reference in references]
    expected[0]["event"] = 1
    assert timebase_references(edited.iloc[0].to_dict()) == expected
    assert timebase_references(table.iloc[0].to_dict()) == references


def test_legacy_csv_restores_both_timebases(block, table, references):
    settings = reference_assignments([references[0], references[2]])
    settings.pop("timebase_references")
    table = update_assignments(table, table.iloc[0].row_id, settings)
    legacy_csv = table.drop(columns="timebase_references").to_csv(index=False).encode()
    restored = read_csv(legacy_csv)
    assert timebase_references(restored.iloc[0].to_dict()) == [
        references[0],
        references[2],
    ]
    assert pd.isna(restored.iloc[0].timebase_references)
    assert assignment_values(restored.iloc[0].to_dict()) == assignment_values(
        {
            **restored.iloc[0].to_dict(),
            **reference_assignments([references[0], references[2]]),
        }
    )


@pytest.mark.parametrize(
    "encoded",
    [
        "invalid json",
        "{}",
        '[{"type":"scalars"}]',
        '[{"type":"epoc","event":true}]',
        '[{"type":"epoc","event":[1,2]}]',
        '[{"type":"epoc","channel":1}]',
    ],
)
def test_invalid_reference_serialization_is_rejected_on_import(table, encoded):
    table.loc[0, "timebase_references"] = encoded
    with pytest.raises(ValueError):
        read_csv(table.to_csv(index=False).encode())


def test_conflicting_legacy_projection_is_rejected(table, references):
    table = update_assignments(
        table, table.iloc[0].row_id, reference_assignments(references)
    )
    table.loc[0, "timebase_epoc_event"] = 1
    with pytest.raises(ValueError, match="conflict"):
        read_csv(table.to_csv(index=False).encode())


def test_empty_collection_clears_references_without_losing_recording_details(
    table, references
):
    row_id = table.iloc[0].row_id
    populated = update_assignments(table, row_id, reference_assignments(references))
    cleared = update_assignments(populated, row_id, reference_assignments([]))
    assert timebase_references(cleared.iloc[0].to_dict()) == []
    assert cleared.iloc[0].row_id == row_id
    assert cleared.iloc[0].subject_id == table.iloc[0].subject_id
    assert pd.isna(cleared.iloc[0].timebase_epoc_store)
    assert pd.isna(cleared.iloc[0].timebase_stream_channel)


def test_incomplete_reference_drafts_roundtrip_without_hiding_errors(block, table):
    references = [
        {"type": "epoc", "store": "Cam1", "label": "", "edge": None, "event": 1},
        {"type": "epoc", "store": None, "label": "future", "edge": None, "event": None},
    ]
    table = update_assignments(
        table, table.iloc[0].row_id, reference_assignments(references)
    )
    restored = read_csv(export_csv(table, {block.path: block}))
    pd.testing.assert_frame_equal(restored, table)
    errors, _ = validate(restored.iloc[0].to_dict(), block)
    assert any("enter a timebase label" in error for error in errors)
    assert any("available epocs" in error for error in errors)


def test_groups_validate_all_references_and_preserve_atomicity(
    block, table, references
):
    second = replace(block, path="Tank/Block-002")
    blocks = {block.path: block, second.path: second}
    table = create_row(table, second, "002", "right", datetime(2026, 5, 1))
    table = update_assignments(
        table,
        table.iloc[0].row_id,
        {
            "experimental_signal_store": "_405A",
            "experimental_signal_channel": 1,
            **reference_assignments(references),
        },
    )
    table, groups = create_assignment_group(
        table, {}, "Many clocks", table.iloc[0].row_id, blocks
    )
    table, failures = apply_assignment_group(
        table, "Many clocks", groups["Many clocks"], table.row_id.tolist(), blocks
    )
    assert not failures
    assert timebase_references(table.iloc[1].to_dict()) == references
    assert group_definitions(read_csv(export_csv(table, blocks))) == groups
    changed = [dict(reference) for reference in references]
    changed[1]["event"] = 2
    changed[1]["edge"] = "onset"
    updated, definitions, failures = update_assignment_group(
        table,
        groups,
        "Many clocks",
        {**groups["Many clocks"], **reference_assignments(changed)},
        blocks,
    )
    assert not failures
    assert all(
        timebase_references(row) == changed for row in updated.to_dict("records")
    )
    incompatible = replace(
        second, stores=tuple(store for store in second.stores if store.name != "Gate")
    )
    result, preserved, failures = update_assignment_group(
        updated,
        definitions,
        "Many clocks",
        definitions["Many clocks"],
        {block.path: block, second.path: incompatible},
    )
    assert set(failures) == {table.iloc[1].row_id}
    pd.testing.assert_frame_equal(result, updated)
    assert preserved == definitions
    assert json.loads(encode_references(references)) == references
