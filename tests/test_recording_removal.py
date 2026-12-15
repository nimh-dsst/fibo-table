from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import (
    create_row,
    empty_table,
    export_csv,
    read_csv,
    remove_row,
    update_assignments,
)
from fibo_table.data_streams import data_stream_assignments
from fibo_table.groups import apply_assignment_group, create_assignment_group

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(e for e in elements if e.label == label)


def app_for(table, blocks, groups=None):
    app = AppTest.from_file(APP)
    app.session_state["assignments"] = table
    app.session_state["blocks"] = {block.path: block for block in blocks}
    if groups is not None:
        app.session_state["assignment_groups"] = groups
    return app.run()


def test_remove_by_row_id_preserves_other_sites_and_original_table(block, table):
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    original = table.copy(deep=True)
    reordered = table.iloc[::-1]
    result = remove_row(reordered, table.iloc[0].row_id)
    pd.testing.assert_frame_equal(result, table.iloc[[1]].reset_index(drop=True))
    pd.testing.assert_frame_equal(table, original)
    pd.testing.assert_frame_equal(
        remove_row(result, result.iloc[0].row_id), empty_table()
    )


def test_remove_rejects_missing_and_ambiguous_row_ids(table):
    original = table.copy(deep=True)
    with pytest.raises(ValueError, match="no longer exists"):
        remove_row(table, "missing")
    duplicated = pd.concat([table, table], ignore_index=True)
    with pytest.raises(ValueError, match="not unique"):
        remove_row(duplicated, table.iloc[0].row_id)
    pd.testing.assert_frame_equal(table, original)


def test_removal_mode_with_no_rows_has_no_confirmation_button(block):
    app = app_for(empty_table(), [block])
    widget(app.radio, "3S mode").set_value("Remove row").run()
    assert any("No saved rows" in e.value for e in app.info)
    assert not any(e.label == "Confirm remove row" for e in app.button)
    assert app.session_state["assignments"].empty
    widget(app.radio, "3S mode").set_value("New").run()
    assert widget(app.button, "Create row")
    assert not app.exception


def test_confirmation_targets_selected_row_preserving_shared_block_and_group(
    data_block,
    table,
    configured_row,
):
    first = table.iloc[0].row_id
    table = update_assignments(
        table,
        first,
        {
            **configured_row,
            **data_stream_assignments(
                [{"label": "opto", "store": "Inp_", "channel": 3}]
            ),
        },
    )
    table = create_row(table, data_block, "001", "right", datetime(2026, 5, 1, 9, 30))
    second = table.iloc[1].row_id
    other = replace(data_block, path="OtherTank/Block-001")
    table = create_row(table, other, "001", "NA", datetime(2026, 5, 1, 9, 30))
    blocks = {b.path: b for b in (data_block, other)}
    table, groups = create_assignment_group(table, {}, "Shared rig", first, blocks)
    table, failures = apply_assignment_group(
        table, "Shared rig", groups["Shared rig"], [second], blocks
    )
    assert not failures
    app = app_for(table, list(blocks.values()), groups)
    widget(app.selectbox, "Recording block").select(data_block.path).run()
    widget(app.selectbox, "Recording row").select(second).run()
    widget(app.radio, "3S mode").set_value("Remove row").run()
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    assert "right" in app.warning[0].value
    assert data_block.path in app.warning[0].value
    previous_confirmation = widget(app.button, "Confirm remove row").key
    assert not any(
        e.label
        in ("Create row", "Update 3S", "Save assignments", "Save group assignments")
        for e in app.button
    )
    widget(app.selectbox, "Recording row").select(first).run()
    assert widget(app.radio, "3S mode").value == "Remove row"
    assert widget(app.button, "Confirm remove row").key != previous_confirmation
    assert "001 / NA" in app.warning[0].value
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    app.session_state["group_targets"] = table.row_id.tolist()
    retained_key = f"assign:{second}:0:data_streams"
    app.session_state[retained_key] = [
        {"label": "unsaved", "store": "Inp_", "channel": 7}
    ]
    widget(app.button, "Confirm remove row").click().run()
    assert not app.exception
    expected = table.iloc[1:].reset_index(drop=True)
    pd.testing.assert_frame_equal(app.session_state["assignments"], expected)
    assert app.session_state["assignment_groups"] == groups
    assert app.session_state["blocks"] == blocks
    assert app.session_state[retained_key][0]["label"] == "unsaved"
    assert first not in app.session_state["group_targets"]
    assert widget(app.radio, "3S mode").value == "New"
    assert widget(app.selectbox, "Recording row").value is None
    assert not any(e.label == "Confirm remove row" for e in app.button)
    assert any("Recording row removed" in e.value for e in app.success)
    pd.testing.assert_frame_equal(read_csv(export_csv(expected, blocks)), expected)
    widget(app.radio, "3S mode").set_value("Edit Existing").run()
    assert widget(app.selectbox, "Recording row").value == second
    assert not app.exception


def test_mode_and_block_switches_do_not_remove_rows(block, table):
    other = replace(block, path="Tank/Block-002")
    table = create_row(table, other, "002", "right", datetime(2026, 5, 1))
    app = app_for(table, [block, other])
    for mode in ("Remove row", "New", "Edit Existing", "Remove row"):
        widget(app.radio, "3S mode").set_value(mode).run()
        pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.selectbox, "Recording block").select(other.path).run()
    assert not any(e.label == "Confirm remove row" for e in app.button)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.selectbox, "Recording block").select(block.path).run()
    assert not any(e.label == "Confirm remove row" for e in app.button)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    assert not app.exception


def test_removing_last_group_member_keeps_metadata_and_session_preset(
    block, table, configured_row
):
    row_id = table.iloc[0].row_id
    table = update_assignments(table, row_id, configured_row)
    table, groups = create_assignment_group(
        table, {}, "Rig", row_id, {block.path: block}
    )
    app = app_for(table, [block], groups)
    widget(app.radio, "3S mode").set_value("Remove row").run()
    widget(app.button, "Confirm remove row").click().run()
    assert not app.exception
    pd.testing.assert_frame_equal(app.session_state["assignments"], empty_table())
    assert app.session_state["assignment_groups"] == groups
    assert app.session_state["blocks"] == {block.path: block}
    assert widget(app.radio, "3S mode").value == "New"
    assert widget(app.text_input, "Site ID").value == ""
    assert widget(app.selectbox, "Use assignment group").options == ["Rig"]
    assert not any(e.label == "Recording row" for e in app.selectbox)
    assert not any(e.label == "Confirm remove row" for e in app.button)
    widget(app.radio, "3S mode").set_value("Remove row").run()
    assert not any(e.label == "Confirm remove row" for e in app.button)
    assert not app.exception
