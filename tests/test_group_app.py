from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import (
    RECORD_FIELDS,
    assignment_values,
    create_row,
    empty_table,
    update_assignments,
)
from fibo_table.groups import apply_assignment_group, create_assignment_group
from fibo_table.timebases import reference_assignments, timebase_references

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def app_for(table, blocks):
    app = AppTest.from_file(APP)
    app.session_state["assignments"] = table
    app.session_state["blocks"] = {block.path: block for block in blocks}
    return app.run()


def configured_table(table, configured_row):
    return update_assignments(table, configured_row["row_id"], configured_row)


def create_group(app):
    widget(app.text_input, "New group name").input("Shared rig")
    widget(app.button, "Add Group").click().run()
    assert not app.exception
    assert "Shared rig" in app.session_state["assignment_groups"]


def test_add_group_uses_current_selections_without_separate_save(block, table):
    app = app_for(table, [block])
    assert "Assignment groups" not in [expander.label for expander in app.expander]
    assert not any(
        element.label == "Copy saved assignments from" for element in app.selectbox
    )
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, "Experimental signal channel").select(3).run()
    widget(app.selectbox, "Isosbestic signal store (optional)").select("_405A").run()
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    widget(app.selectbox, "Timebase epoc store").select("Cam1").run()
    widget(app.text_input, "Timebase label").input("video").run()
    widget(app.selectbox, "Time-zero edge").select("onset").run()
    widget(app.number_input, "Reference event number").set_value(2).run()
    widget(app.button, "Add timebase").click().run()
    widget(app.radio, "Timebase reference type").set_value("Stream").run()
    widget(app.selectbox, "Timebase stream store").select("Gate").run()
    widget(app.text_input, "Timebase label").input("behavior").run()
    widget(app.selectbox, "Time-zero edge").select("offset").run()
    widget(app.selectbox, "Trimming").select("high_only").run()
    widget(app.button, "Add timebase").click().run()
    assert pd.isna(app.session_state["assignments"].iloc[0].experimental_signal_store)
    create_group(app)
    saved = app.session_state["assignments"].iloc[0]
    assert saved.assignment_group == "Shared rig"
    status = next(e.value for e in app.dataframe if "Status" in e.value.columns)
    assert status.iloc[0].Group == "Shared rig"
    assert saved.experimental_signal_store == "_465A"
    assert saved.experimental_signal_channel == 3
    assert saved.isosbestic_signal_store == "_405A"
    assert saved.timebase_epoc_label == "video"
    assert saved.timebase_epoc_edge == "onset"
    assert saved.timebase_epoc_event == 2
    assert saved.timebase_stream_store == "Gate"
    assert saved.timebase_stream_channel == 1
    assert saved.timebase_stream_label == "behavior"
    assert saved.timebase_stream_edge == "offset"
    assert saved.timebase_stream_event == 1
    assert saved.timebase_stream_trim == "high_only"
    assert app.session_state["assignment_groups"]["Shared rig"] == assignment_values(
        saved.to_dict()
    )
    assert widget(app.text_input, "New group name").value == ""
    assert widget(app.selectbox, "Experimental signal channel").value == 3
    assert widget(app.radio, "Timebase reference type").value == "Stream"
    widget(app.button, "Save group assignments").click().run()
    assert not app.exception
    pd.testing.assert_series_equal(app.session_state["assignments"].iloc[0], saved)
    widget(app.selectbox, "Added timebase reference").select(0).run()
    widget(app.button, "Edit timebase").click().run()
    assert widget(app.text_input, "Timebase label").value == "video"
    assert widget(app.number_input, "Reference event number").value == 2
    widget(app.button, "Cancel timebase edit").click().run()
    widget(app.selectbox, "Added timebase reference").select(1).run()
    widget(app.button, "Edit timebase").click().run()
    assert widget(app.text_input, "Timebase label").value == "behavior"
    assert widget(app.selectbox, "Trimming").value == "high_only"
    pd.testing.assert_frame_equal(
        app.session_state["assignments"][list(RECORD_FIELDS)],
        table[list(RECORD_FIELDS)],
    )


def test_invalid_roles_do_not_create_group_or_save_partial_assignments(block, table):
    app = app_for(table, [block])
    widget(app.text_input, "New group name").input("Incomplete")
    widget(app.button, "Add Group").click().run()
    assert not app.exception
    assert any("experimental signal" in error.value for error in app.error)
    assert not app.session_state["assignment_groups"]
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_deleting_linked_group_requires_confirmation_and_keeps_saved_roles(
    block, table, configured_row
):
    table = configured_table(table, configured_row)
    second = replace(block, path="Tank/Block-002")
    table = create_row(table, second, "002", "right", datetime(2026, 5, 1))
    blocks = {b.path: b for b in (block, second)}
    table, groups = create_assignment_group(
        table, {}, "Rig", table.iloc[0].row_id, blocks
    )
    table, failures = apply_assignment_group(
        table, "Rig", groups["Rig"], [table.iloc[1].row_id], blocks
    )
    assert not failures
    app = app_for(table, list(blocks.values()))
    app.session_state["assignment_groups"] = {**groups, "Keep unused": groups["Rig"]}
    app.run()
    assert widget(app.expander, "Delete group")
    assert not any(e.label == "Confirm delete group" for e in app.button)
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.selectbox, "Group to delete").select("Keep unused").run()
    unused_confirmation = widget(app.button, "Confirm delete group").key
    widget(app.selectbox, "Group to delete").select("Rig").run()
    assert widget(app.button, "Confirm delete group").key != unused_confirmation
    previous_apply = widget(app.button, "Apply group to selected rows").key
    assert any("2 linked recording(s)" in e.value for e in app.warning)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.button, "Confirm delete group").click().run()
    assert not app.exception
    result = app.session_state["assignments"]
    assert result.assignment_group.isna().all()
    pd.testing.assert_frame_equal(
        result.drop(columns="assignment_group"), table.drop(columns="assignment_group")
    )
    assert app.session_state["assignment_groups"] == {"Keep unused": groups["Rig"]}
    assert widget(app.selectbox, "Assignment group").value == "Keep unused"
    assert widget(app.button, "Apply group to selected rows").key != previous_apply
    assert widget(app.selectbox, "Group to delete").value is None
    assert not any(e.label == "Confirm delete group" for e in app.button)
    assert widget(app.selectbox, "Experimental signal store").value == "_405A"
    assert any("Deleted group 'Rig'" in e.value for e in app.success)
    widget(app.button, "Save assignments").click().run()
    saved = app.session_state["assignments"]
    assert saved.iloc[0].experimental_signal_store == "_405A"
    assert saved.iloc[1].experimental_signal_store == "_465A"
    assert not app.exception


@pytest.mark.parametrize("with_metadata", [True, False])
@pytest.mark.parametrize("with_recording", [True, False])
def test_group_deletion_without_selected_row_or_metadata(
    block, table, configured_row, with_metadata, with_recording
):
    table = configured_table(table, configured_row)
    table.loc[0, "assignment_group"] = "Rig"
    groups = {"Rig": assignment_values(table.iloc[0].to_dict())}
    if not with_recording:
        table = empty_table()
    app = AppTest.from_file(APP)
    app.session_state["assignments"] = table
    app.session_state["assignment_groups"] = groups
    app.session_state["blocks"] = {block.path: block} if with_metadata else {}
    app.run()
    if with_metadata:
        widget(app.radio, "3S mode").set_value("New").run()
    widget(app.selectbox, "Group to delete").select("Rig").run()
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.button, "Confirm delete group").click().run()
    assert not app.exception
    assert not app.session_state["assignment_groups"]
    assert app.session_state["assignments"].assignment_group.isna().all()
    pd.testing.assert_frame_equal(
        app.session_state["assignments"].drop(columns="assignment_group"),
        table.drop(columns="assignment_group"),
    )
    assert not any(
        e.label in ("Group to delete", "Use assignment group") for e in app.selectbox
    )
    assert any("Deleted group 'Rig'" in e.value for e in app.success)


def test_bulk_group_refresh_replaces_stale_timebase_list_and_propagates_removal(
    block, table, configured_row
):
    references = [
        {
            "type": "epoc",
            "store": "Cam1",
            "label": "video",
            "edge": "onset",
            "event": 1,
        },
        {
            "type": "epoc",
            "store": "Cam1",
            "label": "trial",
            "edge": "onset",
            "event": 2,
        },
        {
            "type": "stream",
            "store": "Gate",
            "channel": 1,
            "label": "behavior",
            "edge": "onset",
            "event": 1,
            "trim": "high_only",
        },
    ]
    table = configured_table(table, configured_row)
    table = update_assignments(
        table, table.iloc[0].row_id, reference_assignments(references)
    )
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    app = app_for(table, [block])
    widget(app.selectbox, "Recording row").select(table.iloc[0].row_id).run()
    create_group(app)
    widget(app.selectbox, "Recording row").select(table.iloc[1].row_id).run()
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    widget(app.selectbox, "Timebase epoc store").select("Cam1").run()
    widget(app.text_input, "Timebase label").input("stale draft").run()
    widget(app.selectbox, "Time-zero edge").select("offset").run()
    widget(app.button, "Add timebase").click().run()
    widget(app.multiselect, "Recording rows").set_value([table.iloc[1].row_id]).run()
    widget(app.button, "Apply group to selected rows").click().run()
    assert not app.exception
    assert len(widget(app.selectbox, "Added timebase reference").options) == 3
    widget(app.selectbox, "Added timebase reference").select(1).run()
    widget(app.button, "Remove timebase").click().run()
    widget(app.button, "Save group assignments").click().run()
    assert not app.exception
    expected = [references[0], references[2]]
    for row in app.session_state["assignments"].to_dict("records"):
        assert timebase_references(row) == expected
    assert (
        timebase_references(app.session_state["assignment_groups"]["Shared rig"])
        == expected
    )


def test_add_group_from_member_moves_only_current_recording(
    block, table, configured_row
):
    table = configured_table(table, configured_row)
    second = replace(block, path="Tank/Block-002")
    table = create_row(table, second, "002", "NA", datetime(2026, 6, 17, 9, 30))
    blocks = {b.path: b for b in (block, second)}
    table, groups = create_assignment_group(
        table, {}, "Original", table.iloc[0].row_id, blocks
    )
    table, failures = apply_assignment_group(
        table, "Original", groups["Original"], table.row_id.tolist(), blocks
    )
    assert not failures
    app = app_for(table, [block, second])
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    create_group(app)
    saved = app.session_state["assignments"]
    assert saved.iloc[0].assignment_group == "Shared rig"
    assert saved.iloc[0].experimental_signal_store == "_405A"
    pd.testing.assert_series_equal(saved.iloc[1], table.iloc[1])
    assert app.session_state["assignment_groups"]["Original"] == groups["Original"]


@pytest.mark.parametrize("name", ["", " shared RIG "])
def test_invalid_group_name_preserves_saved_roles_and_groups(
    block, table, configured_row, name
):
    app = app_for(configured_table(table, configured_row), [block])
    create_group(app)
    saved = app.session_state["assignments"].copy()
    groups = dict(app.session_state["assignment_groups"])
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.text_input, "New group name").input(name)
    widget(app.button, "Add Group").click().run()
    assert not app.exception
    assert app.error
    pd.testing.assert_frame_equal(app.session_state["assignments"], saved)
    assert app.session_state["assignment_groups"] == groups


def test_create_bulk_link_propagate_and_leave_group(block, table, configured_row):
    table = configured_table(table, configured_row)
    second = replace(block, path="Tank/Block-002")
    table = create_row(
        table, second, "subject-2", "site-2", datetime(2026, 6, 17, 9, 30)
    )
    metadata = table[["row_id", "subject_id", "site_id", "session_datetime"]].copy()
    app = app_for(table, [block, second])
    create_group(app)
    widget(app.selectbox, "Recording block").select(second.path).run()
    target_id = table.iloc[1].row_id
    assert widget(app.multiselect, "Recording rows").options == [
        "001 / NA · 2026-05-01 09:30:00",
        "subject-2 / site-2 · 2026-06-17 09:30",
    ]
    widget(app.multiselect, "Recording rows").set_value([target_id]).run()
    widget(app.button, "Apply group to selected rows").click().run()
    assert not app.exception
    assert app.session_state["assignments"].assignment_group.tolist() == [
        "Shared rig",
        "Shared rig",
    ]
    assert widget(app.selectbox, "Experimental signal store").value == "_465A"
    assert widget(app.selectbox, "Experimental signal channel").value == 3
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.button, "Save group assignments").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert saved.experimental_signal_store.tolist() == ["_405A", "_405A"]
    assert saved.experimental_signal_channel.tolist() == [1, 1]
    pd.testing.assert_frame_equal(saved[metadata.columns], metadata)
    widget(app.selectbox, "Recording block").select(block.path).run()
    assert widget(app.selectbox, "Experimental signal store").value == "_405A"
    widget(app.button, "Leave assignment group").click().run()
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, "Experimental signal channel").select(3).run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert pd.isna(saved.iloc[0].assignment_group)
    assert saved.iloc[0].experimental_signal_store == "_465A"
    assert saved.iloc[1].experimental_signal_store == "_405A"


def test_new_row_gets_selected_group_automatically(block, table, configured_row):
    table = configured_table(table, configured_row)
    second = replace(block, path="Tank/Block-260617-131252")
    app = app_for(table, [block, second])
    create_group(app)
    widget(app.selectbox, "Recording block").select(second.path).run()
    widget(app.text_input, "Subject ID").input("new-subject")
    widget(app.text_input, "Site ID").input("new-site")
    widget(app.selectbox, "Use assignment group").select("Shared rig")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    new = app.session_state["assignments"].iloc[-1]
    assert new.assignment_group == "Shared rig"
    assert new.experimental_signal_store == "_465A"
    assert new.experimental_signal_channel == 3
    assert new.subject_id == "new-subject" and new.site_id == "new-site"
    assert new.session_datetime == "2026-06-17T13:12:00"
    assert new.session_datetime_precision == "minute"
    assert widget(app.radio, "3S mode").value == "Edit Existing"
    assert widget(app.text_input, "Subject ID").value == "new-subject"
    assert widget(app.text_input, "Site ID").value == "new-site"
    assert not any(e.label == "Use assignment group" for e in app.selectbox)
    assert widget(app.selectbox, "Recording row").value == new.row_id
    assert widget(app.selectbox, "Experimental signal channel").value == 3


def test_new_site_in_same_block_can_join_group_without_overwriting_sibling(
    block, table, configured_row
):
    app = app_for(configured_table(table, configured_row), [block])
    create_group(app)
    first = app.session_state["assignments"].iloc[0].copy()
    widget(app.radio, "3S mode").set_value("New").run()
    widget(app.text_input, "Site ID").input("right")
    widget(app.selectbox, "Use assignment group").select("Shared rig")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert len(saved) == 2 and saved.row_id.nunique() == 2
    pd.testing.assert_series_equal(saved.iloc[0], first)
    assert saved.iloc[1].assignment_group == "Shared rig"
    assert saved.iloc[1].experimental_signal_channel == 3
    assert widget(app.radio, "3S mode").value == "New"
    assert widget(app.text_input, "Site ID").value == ""
    assert widget(app.selectbox, "Use assignment group").value is None
    widget(app.selectbox, "Recording row").select(saved.iloc[1].row_id).run()
    assert widget(app.selectbox, "Recording row").value == saved.iloc[1].row_id
    widget(app.text_input, "Site ID").input("right-corrected")
    widget(app.button, "Update 3S").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    pd.testing.assert_series_equal(saved.iloc[0], first)
    assert saved.iloc[1].site_id == "right-corrected"
    assert saved.iloc[1].assignment_group == "Shared rig"


def test_incompatible_group_does_not_create_a_partial_row(block, table, configured_row):
    table = configured_table(table, configured_row)
    second = replace(
        block,
        path="Tank/Block-260617-131252",
        stores=tuple(
            replace(store, channels=(1,)) if store.name == "_465A" else store
            for store in block.stores
        ),
    )
    app = app_for(table, [block, second])
    create_group(app)
    original = app.session_state["assignments"].copy()
    widget(app.selectbox, "Recording block").select(second.path).run()
    widget(app.text_input, "Subject ID").input("new-subject")
    widget(app.text_input, "Site ID").input("new-site")
    widget(app.selectbox, "Use assignment group").select("Shared rig")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert any("could not be applied" in error.value for error in app.error)
    pd.testing.assert_frame_equal(app.session_state["assignments"], original)
    assert widget(app.radio, "3S mode").value == "New"
    assert not any(e.label == "Recording row" for e in app.selectbox)


def test_incompatible_group_edit_preserves_all_members(block, table, configured_row):
    table = configured_table(table, configured_row)
    second = replace(
        block,
        path="Tank/Block-002",
        stores=tuple(
            replace(store, channels=(3,)) if store.name == "_465A" else store
            for store in block.stores
        ),
    )
    table = create_row(
        table, second, "subject-2", "site-2", datetime(2026, 6, 17, 9, 30)
    )
    blocks = {item.path: item for item in (block, second)}
    table, definitions = create_assignment_group(
        table, {}, "Shared rig", table.iloc[0].row_id, blocks
    )
    table, _ = apply_assignment_group(
        table, "Shared rig", definitions["Shared rig"], table.row_id.tolist(), blocks
    )
    app = app_for(table, [block, second])
    assert app.session_state["assignment_groups"] == definitions
    widget(app.selectbox, "Experimental signal channel").select(1).run()
    widget(app.button, "Save group assignments").click().run()
    assert not app.exception
    assert any(second.path in error.value for error in app.error)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    assert app.session_state["assignment_groups"] == definitions
