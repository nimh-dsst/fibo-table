from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from fibo_table.assignments import (
    create_row,
    export_csv,
    read_csv,
    update_assignments,
)
from fibo_table.batch import expand_batch_rows, reconcile_batch_rows
from fibo_table.data_streams import data_stream_assignments
from fibo_table.groups import (
    apply_assignment_group,
    approve_batch_rows,
    create_assignment_group,
)
from fibo_table.stores import Store
from fibo_table.timebases import reference_assignments


@pytest.fixture
def batch_setup(block, table, configured_row):
    source = replace(block, subject_id="detected")
    destination = replace(
        block, path="OtherTank/Subject-260616-131252", subject_id="002"
    )
    blocks = {b.path: b for b in (source, destination)}
    configured = update_assignments(table, configured_row["row_id"], configured_row)
    table, groups = create_assignment_group(
        configured, {}, "Rig", configured_row["row_id"], blocks
    )
    return table, groups, blocks


def test_prefill_uses_saved_identity_and_detected_new_blocks(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    assert drafts.subject_id.tolist() == ["001", "002"]
    assert drafts.site_id.tolist() == ["NA", "NA"]
    assert drafts.assignment_group.tolist() == ["Rig", "Rig"]
    assert drafts.iloc[0].row_id == table.iloc[0].row_id
    assert drafts.iloc[0].session_datetime_precision == "second"
    assert drafts.iloc[1].session_datetime_precision == "minute"
    assert drafts.iloc[1].session_datetime == "2026-06-16T13:12:00"
    assert drafts.tank_path.tolist() == ["Tank", "OtherTank"]
    assert drafts.row_id.is_unique
    assert len(table) == 1


def test_saved_ungrouped_rows_do_not_receive_sole_group_default(batch_setup):
    table, groups, blocks = batch_setup
    table = update_assignments(table, table.iloc[0].row_id, {"assignment_group": None})
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    assert pd.isna(drafts.iloc[0].assignment_group)
    assert drafts.iloc[1].assignment_group == "Rig"


@pytest.mark.parametrize("membership", ["Rig", "Other", None])
def test_saved_groups_override_stale_drafts_by_row_id(batch_setup, membership):
    table, groups, blocks = batch_setup
    block = next(iter(blocks.values()))
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    drafts = reconcile_batch_rows(None, table, blocks, ["Rig", "Other"])
    drafts.loc[:1, "assignment_group"] = "stale"
    drafts.loc[0, "site_id"] = "pending site"
    drafts.loc[2, "assignment_group"] = "Other"
    changed = update_assignments(
        table, table.iloc[0].row_id, {"assignment_group": membership}
    )
    refreshed = reconcile_batch_rows(
        drafts,
        changed,
        blocks,
        ["Rig", "Other"],
        previous_table=table,
        previous_groups=["Rig", "Other"],
    )
    saved_groups = refreshed.set_index("row_id").loc[table.row_id, "assignment_group"]
    pd.testing.assert_series_equal(
        saved_groups,
        changed.set_index("row_id").assignment_group,
    )
    assert refreshed.iloc[0].site_id == "pending site"
    assert refreshed.iloc[2].assignment_group == "Other"


def test_ambiguous_defaults_and_missing_metadata_need_manual_entry(block, table):
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1))
    other = replace(block, path="Other/Block-001", subject_id=None)
    drafts = reconcile_batch_rows(None, table, {other.path: other}, ["Rig A", "Rig B"])
    assert len(drafts) == 1
    assert (
        drafts[["subject_id", "site_id", "session_datetime", "assignment_group"]]
        .isna()
        .all()
        .all()
    )


def test_reconcile_preserves_pending_edits_and_refreshes_saved_fields(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    drafts.loc[1, "subject_id"] = "manual-0002"
    drafts.loc[0, "site_id"] = "pending site"
    changed = update_assignments(
        table, table.iloc[0].row_id, {"subject_id": "corrected"}
    )
    extra = replace(next(iter(blocks.values())), path="Third/Block-260101-000000")
    refreshed = reconcile_batch_rows(
        drafts,
        changed,
        {**blocks, extra.path: extra},
        list(groups),
        previous_table=table,
        previous_groups=list(groups),
    )
    assert refreshed.iloc[0].subject_id == "corrected"
    assert refreshed.iloc[0].site_id == "pending site"
    assert refreshed.iloc[1].subject_id == "manual-0002"
    assert refreshed.iloc[:2].row_id.tolist() == drafts.row_id.tolist()
    assert refreshed.iloc[2].site_id == "NA"


def test_second_group_clears_automatic_choice_only_on_unsaved_rows(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    refreshed = reconcile_batch_rows(
        drafts,
        table,
        blocks,
        ["Rig", "Other"],
        previous_table=table,
        previous_groups=["Rig"],
    )
    assert refreshed.iloc[0].assignment_group == "Rig"
    assert pd.isna(refreshed.iloc[1].assignment_group)
    refreshed.loc[1, "assignment_group"] = "Other"
    again = reconcile_batch_rows(
        refreshed,
        table,
        blocks,
        ["Rig", "Other"],
        previous_table=table,
        previous_groups=["Rig", "Other"],
    )
    pd.testing.assert_frame_equal(refreshed, again)
    deleted = reconcile_batch_rows(
        again,
        table,
        blocks,
        ["Rig"],
        previous_table=table,
        previous_groups=["Rig", "Other"],
    )
    assert "Other" not in deleted.assignment_group.dropna().tolist()


def test_expand_adds_rows_only_to_selected_block_within_tank(batch_setup):
    table, groups, blocks = batch_setup
    second = replace(next(iter(blocks.values())), path="Tank/Block-002")
    blocks[second.path] = second
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    expanded = expand_batch_rows(
        drafts, ["Tank/Block-001"], 2, table, blocks, list(groups)
    )
    assert len(expanded) == len(drafts) + 2
    assert expanded.row_id.is_unique
    assert expanded.iloc[len(drafts) :].block_path.eq("Tank/Block-001").all()
    assert expanded.iloc[len(drafts) :].site_id.eq("NA").all()
    # Saved corrections take precedence over the listing and directory suffix.
    saved_block_extra = expanded.iloc[len(drafts)]
    assert saved_block_extra.subject_id == "001"
    assert saved_block_extra.session_datetime == table.iloc[0].session_datetime
    assert len(table) == 1


def test_expand_supports_multiple_block_paths_across_tanks(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    selected = sorted(blocks)
    expanded = expand_batch_rows(drafts, selected, 2, table, blocks, list(groups))
    assert expanded.iloc[len(drafts) :].block_path.value_counts().to_dict() == {
        path: 2 for path in selected
    }


@pytest.mark.parametrize("selected", [[], ["Tank"], ["Tank/Unknown"]])
def test_expand_requires_available_block_paths(batch_setup, selected):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    with pytest.raises(ValueError, match="Choose uploaded recording blocks"):
        expand_batch_rows(drafts, selected, 1, table, blocks, list(groups))


@pytest.mark.parametrize("count", [0, -1, 1.5, True])
def test_expand_rejects_invalid_counts(batch_setup, count):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    with pytest.raises(ValueError, match="positive integer"):
        expand_batch_rows(
            drafts, ["Tank/Block-001"], count, table, blocks, list(groups)
        )


def test_approve_links_groups_preserves_identity_and_is_repeatable(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    result, failures, approved = approve_batch_rows(table, drafts, groups, blocks)
    assert not failures
    assert approved == drafts.row_id.tolist()
    assert result.row_id.tolist() == drafts.row_id.tolist()
    assert result.experimental_signal_channel.tolist() == [3, 3]
    assert result.assignment_group.tolist() == ["Rig", "Rig"]
    again, failures, _ = approve_batch_rows(result, drafts, groups, blocks)
    assert not failures
    pd.testing.assert_frame_equal(result, again)
    pd.testing.assert_frame_equal(result, read_csv(export_csv(result, blocks)))
    assert len(table) == 1


def test_incompatible_rows_keep_saved_assignments_and_fail_by_row_id(batch_setup):
    table, groups, blocks = batch_setup
    destination = list(blocks.values())[1]
    table = create_row(table, destination, "002", "left", datetime(2026, 6, 16))
    table = create_row(table, destination, "002", "right", datetime(2026, 6, 16))
    table, errors = apply_assignment_group(
        table,
        "Rig",
        groups["Rig"],
        table.iloc[1:].row_id.tolist(),
        blocks,
    )
    assert not errors
    before = table.copy()
    blocks[destination.path] = replace(
        destination, stores=(Store("_405A", "streams", channels=(1,)),)
    )
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    result, failures, approved = approve_batch_rows(table, drafts, groups, blocks)
    assert set(failures) == set(table.iloc[1:].row_id)
    assert approved == [table.iloc[0].row_id]
    pd.testing.assert_frame_equal(result, before)


def test_approval_preserves_saved_membership_and_independent_roles(batch_setup):
    table, groups, blocks = batch_setup
    row_id = table.iloc[0].row_id
    table = update_assignments(
        table,
        row_id,
        {
            "assignment_group": None,
            "experimental_signal_store": "_405A",
            "experimental_signal_channel": 1,
        },
    )
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    drafts.loc[0, "assignment_group"] = "Rig"
    result, failures, approved = approve_batch_rows(table, drafts, groups, blocks)
    assert not failures
    assert approved == drafts.row_id.tolist()
    pd.testing.assert_series_equal(result.iloc[0], table.iloc[0])
    assert result.iloc[1].assignment_group == "Rig"
    assert result.iloc[1].experimental_signal_channel == 3


def test_approval_does_not_reassign_saved_member_from_stale_group_choice(batch_setup):
    table, groups, blocks = batch_setup
    groups["Other"] = {**groups["Rig"], "experimental_signal_channel": 1}
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    drafts.loc[0, "assignment_group"] = "Other"
    drafts.loc[1, "include"] = False
    result, failures, _ = approve_batch_rows(table, drafts, groups, blocks)
    assert not failures
    pd.testing.assert_frame_equal(result, table)


def test_duplicates_are_rejected_after_datetime_precision(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    drafts = expand_batch_rows(
        drafts, ["OtherTank/Subject-260616-131252"], 1, table, blocks, list(groups)
    )
    drafts.loc[1:, "session_datetime_precision"] = "minute"
    drafts.loc[2, "session_datetime"] = "2026-06-16T13:12:59"
    result, failures, _ = approve_batch_rows(table, drafts, groups, blocks)
    assert len(result) == 2
    assert list(failures) == [drafts.iloc[2].row_id]
    assert "duplicate recording" in failures[drafts.iloc[2].row_id][0]
    assert result.iloc[1].session_datetime == "2026-06-16T13:12:00"


def test_excluded_missing_values_and_group_choices_do_not_create_rows(batch_setup):
    table, groups, blocks = batch_setup
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    drafts.loc[0, "include"] = False
    drafts.loc[1, "assignment_group"] = pd.NA
    result, failures, approved = approve_batch_rows(table, drafts, groups, blocks)
    pd.testing.assert_frame_equal(result, table)
    assert not approved
    assert "Choose an available" in failures[drafts.iloc[1].row_id][0]
    drafts.loc[1, "assignment_group"] = "Rig"
    drafts.loc[1, "subject_id"] = pd.NA
    _, failures, _ = approve_batch_rows(table, drafts, groups, blocks)
    assert "subject ID" in failures[drafts.iloc[1].row_id][0]


def test_batch_preserves_full_group_collections_in_export(batch_setup):
    table, _, blocks = batch_setup
    row_id = table.iloc[0].row_id
    table = update_assignments(
        table,
        row_id,
        {
            **data_stream_assignments(
                [{"label": "aux", "store": "_405A", "channel": 1}]
            ),
            **reference_assignments(
                [
                    {
                        "type": "epoc",
                        "store": "Cam1",
                        "label": "video",
                        "event": 1,
                        "edge": "onset",
                    },
                    {
                        "type": "stream",
                        "store": "Gate",
                        "channel": 1,
                        "label": "behavior",
                        "event": 1,
                        "edge": "offset",
                        "trim": "high_only",
                    },
                ]
            ),
        },
    )
    table, groups = create_assignment_group(table, {}, "Full", row_id, blocks)
    drafts = reconcile_batch_rows(None, table, blocks, list(groups))
    result, failures, _ = approve_batch_rows(table, drafts, groups, blocks)
    assert not failures
    for field in ("data_streams", "timebase_references"):
        assert result.iloc[0][field] == result.iloc[1][field]
    pd.testing.assert_frame_equal(result, read_csv(export_csv(result, blocks)))
