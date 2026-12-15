from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from fibo_table.assignments import (
    RECORD_FIELDS,
    assignment_values,
    create_row,
    empty_table,
    export_csv,
    group_definitions,
    read_csv,
    update_assignments,
)
from fibo_table.groups import (
    apply_assignment_group,
    create_assignment_group,
    delete_assignment_group,
    merge_grouped_assignments,
    unlink_assignment_group,
    update_assignment_group,
)


@pytest.fixture
def batch(block):
    second = replace(block, path="Tank/Block-002")
    third = replace(
        block,
        path="Tank/Block-003",
        stores=tuple(
            replace(s, channels=(1,)) if s.name == "_465A" else s for s in block.stores
        ),
    )
    blocks = {item.path: item for item in (block, second, third)}
    table = empty_table()
    for index, item in enumerate(blocks.values()):
        table = create_row(
            table,
            item,
            f"subject-{index}",
            f"site-{index}",
            datetime(2026, 6, 16 + index, 13, 12, 52),
            precision="minute" if index == 1 else "second",
        )
    table = update_assignments(
        table,
        table.iloc[0].row_id,
        {
            "experimental_signal_store": "_465A",
            "experimental_signal_channel": 3,
            "isosbestic_signal_store": "_405A",
            "isosbestic_signal_channel": 1,
            "timebase_epoc_store": "Cam1",
            "timebase_epoc_label": "video",
            "timebase_epoc_edge": "onset",
            "timebase_epoc_event": 1,
            "timebase_stream_store": "Gate",
            "timebase_stream_channel": 1,
            "timebase_stream_label": "behavior",
            "timebase_stream_edge": "offset",
            "timebase_stream_event": 2,
            "timebase_stream_trim": "high_only",
        },
    )
    return table, blocks


def test_creation_and_bulk_application_preserve_metadata_and_incompatible_rows(batch):
    original, blocks = batch
    table, groups = create_assignment_group(
        original, {}, " Fiber A ", original.iloc[0].row_id, blocks
    )
    result, failures = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], table.row_id.tolist(), blocks
    )
    assert set(failures) == {original.iloc[2].row_id}
    assert (
        result.iloc[0].assignment_group == result.iloc[1].assignment_group == "Fiber A"
    )
    assert assignment_values(result.iloc[0].to_dict()) == assignment_values(
        result.iloc[1].to_dict()
    )
    assert result.iloc[1].timebase_stream_trim == "high_only"
    pd.testing.assert_frame_equal(
        result[list(RECORD_FIELDS)], original[list(RECORD_FIELDS)]
    )
    pd.testing.assert_series_equal(result.iloc[2], original.iloc[2])
    assert pd.isna(original.iloc[0].assignment_group)


def test_group_updates_propagate_and_clear_optional_roles(batch):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    table, _ = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], blocks
    )
    changed, definitions, failures = update_assignment_group(
        table,
        groups,
        "Fiber A",
        {"experimental_signal_store": "_405A", "experimental_signal_channel": 1},
        blocks,
    )
    assert not failures
    assert changed.iloc[:2].experimental_signal_store.tolist() == ["_405A", "_405A"]
    assert changed.iloc[:2].timebase_epoc_store.isna().all()
    assert changed.iloc[:2].timebase_stream_trim.isna().all()
    assert definitions["Fiber A"] == assignment_values(changed.iloc[1].to_dict())
    pd.testing.assert_frame_equal(
        changed[list(RECORD_FIELDS)], table[list(RECORD_FIELDS)]
    )
    pd.testing.assert_series_equal(changed.iloc[2], table.iloc[2])


def test_group_update_is_atomic_when_one_member_is_incompatible(batch):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    table, _ = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], blocks
    )
    second = blocks["Tank/Block-002"]
    blocks[second.path] = replace(
        second,
        stores=tuple(
            replace(store, channels=(3,)) if store.name == "_465A" else store
            for store in second.stores
        ),
    )
    proposed = {**groups["Fiber A"], "experimental_signal_channel": 1}
    result, definitions, failures = update_assignment_group(
        table, groups, "Fiber A", proposed, blocks
    )
    assert set(failures) == {table.iloc[1].row_id}
    pd.testing.assert_frame_equal(result, table)
    assert definitions == groups


def test_missing_source_metadata_prevents_changes(batch):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    result, failures = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], {}
    )
    pd.testing.assert_frame_equal(result, table)
    assert "Upload this block" in failures[table.iloc[1].row_id][0]


@pytest.mark.parametrize("name", ["", " ", "fiber a", " Fiber A "])
def test_group_names_must_be_nonempty_and_unique(batch, name):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    with pytest.raises(ValueError):
        create_assignment_group(table, groups, name, table.iloc[0].row_id, blocks)


def test_group_creation_requires_a_configured_source(batch):
    table, blocks = batch
    with pytest.raises(ValueError, match="Cannot create group"):
        create_assignment_group(table, {}, "Draft", table.iloc[1].row_id, blocks)


def test_leaving_a_group_retains_all_other_values(batch):
    table, blocks = batch
    table, _ = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    result = unlink_assignment_group(table, [table.iloc[0].row_id])
    assert pd.isna(result.iloc[0].assignment_group)
    pd.testing.assert_frame_equal(
        result.drop(columns="assignment_group"), table.drop(columns="assignment_group")
    )


def test_delete_group_unlinks_all_members_preserving_assignments_and_other_groups(
    batch,
):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    table, failures = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], blocks
    )
    assert not failures
    table = update_assignments(
        table,
        table.iloc[2].row_id,
        {
            "experimental_signal_store": "_405A",
            "experimental_signal_channel": 1,
        },
    )
    table, groups = create_assignment_group(
        table, groups, "Other rig", table.iloc[2].row_id, blocks
    )
    original = table.copy(deep=True)
    presets = dict(groups)
    result, definitions = delete_assignment_group(table, groups, "Fiber A")
    assert result.iloc[:2].assignment_group.isna().all()
    pd.testing.assert_series_equal(result.iloc[2], table.iloc[2])
    pd.testing.assert_frame_equal(
        result.drop(columns="assignment_group"), table.drop(columns="assignment_group")
    )
    assert definitions == {"Other rig": groups["Other rig"]}
    pd.testing.assert_frame_equal(table, original)
    assert groups == presets
    restored = read_csv(export_csv(result, blocks))
    pd.testing.assert_frame_equal(restored, result)
    assert group_definitions(restored) == definitions
    recreated, _ = create_assignment_group(
        result, definitions, "Fiber A", table.iloc[0].row_id, blocks
    )
    assert recreated.iloc[0].assignment_group == "Fiber A"
    assert pd.isna(recreated.iloc[1].assignment_group)


def test_delete_unused_group_without_recordings_keeps_other_presets():
    table = empty_table()
    presets = {"Unused": {}, "Keep": {}}
    result, definitions = delete_assignment_group(table, presets, "Unused")
    pd.testing.assert_frame_equal(result, table)
    assert definitions == {"Keep": {}}
    assert presets == {"Unused": {}, "Keep": {}}
    with pytest.raises(ValueError, match="no longer exists"):
        delete_assignment_group(table, presets, "Missing")


def test_grouped_csv_roundtrip_and_legacy_csv(batch):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    table, _ = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], blocks
    )
    restored = read_csv(export_csv(table, blocks))
    pd.testing.assert_frame_equal(restored, table)
    assert group_definitions(restored) == groups
    legacy = read_csv(
        table.drop(columns="assignment_group").to_csv(index=False).encode()
    )
    assert legacy.assignment_group.isna().all()


def test_conflicting_member_assignments_in_csv_are_rejected(batch):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    table, _ = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], blocks
    )
    table.loc[1, "experimental_signal_channel"] = 1
    with pytest.raises(ValueError, match="conflicting role"):
        read_csv(table.to_csv(index=False).encode())


def test_csv_merge_restores_links_and_rejects_conflicting_presets(batch):
    table, blocks = batch
    table, groups = create_assignment_group(
        table, {}, "Fiber A", table.iloc[0].row_id, blocks
    )
    table, _ = apply_assignment_group(
        table, "Fiber A", groups["Fiber A"], [table.iloc[1].row_id], blocks
    )
    incoming = table.iloc[1:2].copy()
    incoming["assignment_group"] = "fiber a"
    result, definitions = merge_grouped_assignments(table.iloc[:1], incoming, groups)
    assert result.assignment_group.tolist() == ["Fiber A", "Fiber A"]
    assert definitions == groups
    incoming.loc[incoming.index[0], "experimental_signal_channel"] = 1
    with pytest.raises(ValueError, match="different assignments"):
        merge_grouped_assignments(table.iloc[:1], incoming, groups)


def test_unknown_row_ids_are_rejected(batch):
    table, blocks = batch
    with pytest.raises(ValueError, match="no longer exists"):
        apply_assignment_group(table, "Fiber A", {}, ["missing"], blocks)


def test_multisite_group_members_and_csv_import_remain_independent(block, table):
    table = update_assignments(
        table,
        table.iloc[0].row_id,
        {"experimental_signal_store": "_465A", "experimental_signal_channel": 3},
    )
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    blocks = {block.path: block}
    table, groups = create_assignment_group(
        table, {}, "Shared", table.iloc[0].row_id, blocks
    )
    table, failures = apply_assignment_group(
        table, "Shared", groups["Shared"], table.row_id.tolist(), blocks
    )
    assert not failures
    restored = read_csv(export_csv(table, blocks))
    pd.testing.assert_frame_equal(restored, table)
    merged, definitions = merge_grouped_assignments(
        table.iloc[:1], restored.iloc[1:], groups
    )
    pd.testing.assert_frame_equal(merged, table)
    assert definitions == groups
    with pytest.raises(ValueError, match="overlaps"):
        merge_grouped_assignments(table, restored.iloc[1:], groups)
    original = table.copy()
    table, definitions, failures = update_assignment_group(
        table,
        groups,
        "Shared",
        {"experimental_signal_store": "_405A", "experimental_signal_channel": 1},
        blocks,
    )
    assert not failures
    assert table.experimental_signal_store.tolist() == ["_405A", "_405A"]
    pd.testing.assert_frame_equal(
        table[list(RECORD_FIELDS)], original[list(RECORD_FIELDS)]
    )


def test_multisite_group_failures_are_reported_for_every_row(block, table):
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    original = table.copy()
    result, failures = apply_assignment_group(
        table,
        "Incompatible",
        {"experimental_signal_store": "missing", "experimental_signal_channel": 1},
        table.row_id.tolist(),
        {block.path: block},
    )
    assert set(failures) == set(table.row_id)
    pd.testing.assert_frame_equal(result, original)
