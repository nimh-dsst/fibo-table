from dataclasses import replace
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import export_csv, read_csv, update_assignments
from fibo_table.groups import create_assignment_group
from fibo_table.stores import Store

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def app_for(block, table, configured_row, *, multiple_groups=False):
    second = replace(block, path="Other/Block-260616-131252", subject_id="002")
    blocks = {b.path: b for b in (block, second)}
    table = update_assignments(table, configured_row["row_id"], configured_row)
    table, groups = create_assignment_group(
        table, {}, "Rig", table.iloc[0].row_id, blocks
    )
    if multiple_groups:
        groups["Other rig"] = {**groups["Rig"], "experimental_signal_channel": 1}
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = blocks
    app.session_state["assignments"] = table
    app.session_state["assignment_groups"] = groups
    return app.run()


def edit_batch(app, edits):
    revision = app.session_state["batch_editor_revision"]
    app.session_state[f"batch_editor:{revision}"] = {
        "edited_rows": edits,
        "added_rows": [],
        "deleted_rows": [],
    }
    return app.run()


def test_batch_appears_after_creating_group_and_one_approval_fills_table(block, table):
    second = replace(block, path="Other/Block-260616-131252", subject_id="002")
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {b.path: b for b in (block, second)}
    app.session_state["assignments"] = table
    app.run()
    assert "Batch" not in [e.label for e in app.expander]
    widget(app.selectbox, "Recording block").select(block.path).run()
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.text_input, "New group name").input("Rig")
    widget(app.button, "Add Group").click().run()
    assert not widget(app.expander, "Batch").proto.expanded
    drafts = app.session_state["batch_drafts"]
    assert drafts.subject_id.tolist() == ["001", "002"]
    assert drafts.site_id.tolist() == ["NA", "NA"]
    assert drafts.assignment_group.tolist() == ["Rig", "Rig"]
    assert len(app.session_state["assignments"]) == 1
    widget(app.button, "Approve batch").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert len(saved) == 2
    assert saved.row_id.tolist() == drafts.row_id.tolist()
    assert saved.assignment_group.eq("Rig").all()
    assert not app.session_state["batch_drafts"].include.any()
    assert widget(app.button, "Approve batch").disabled
    assert any("Approved 2 recording(s)" in e.value for e in app.success)
    restored = read_csv(export_csv(saved, app.session_state["blocks"]))
    pd.testing.assert_frame_equal(saved, restored)
    status = next(e.value for e in app.dataframe if "Status" in e.value.columns)
    assert status.Status.tolist() == ["Complete", "Complete"]


def test_multiple_groups_require_table_selection_and_preserve_edits_across_reruns(
    block, table, configured_row
):
    app = app_for(block, table, configured_row, multiple_groups=True)
    assert pd.isna(app.session_state["batch_drafts"].iloc[1].assignment_group)
    widget(app.button, "Approve batch").click().run()
    assert len(app.session_state["assignments"]) == 1
    assert any("Choose an available assignment group" in e.value for e in app.error)
    edit_batch(app, {1: {"assignment_group": "Other rig", "subject_id": "0002"}})
    widget(app.selectbox, "Recording block").select(block.path).run()
    widget(app.radio, "Summary view").set_value("Signals").run()
    assert app.session_state["batch_drafts"].iloc[1].subject_id == "0002"
    widget(app.button, "Approve batch").click().run()
    assert not app.exception
    saved = app.session_state["assignments"].iloc[-1]
    assert saved.assignment_group == "Other rig"
    assert saved.experimental_signal_channel == 1
    assert saved.subject_id == "0002"


def test_expansion_only_stages_rows_and_approves_edited_sites(
    block, table, configured_row
):
    app = app_for(block, table, configured_row)
    edit_batch(app, {1: {"subject_id": "0002"}})
    widget(app.number_input, "Number of additional subjects/sites per block").set_value(
        2
    )
    choices = widget(app.multiselect, "Blocks")
    assert choices.options == sorted(app.session_state["blocks"])
    choices.set_value(["Other/Block-260616-131252"])
    widget(app.button, "Add rows").click().run()
    assert not app.exception
    drafts = app.session_state["batch_drafts"]
    assert len(drafts) == 4
    assert drafts.iloc[1].subject_id == "0002"
    assert drafts.iloc[2:].block_path.eq("Other/Block-260616-131252").all()
    assert len(app.session_state["assignments"]) == 1
    edit_batch(app, {2: {"site_id": "right"}, 3: {"site_id": "center"}})
    widget(app.button, "Approve batch").click().run()
    assert not app.exception
    assert len(app.session_state["assignments"]) == 4
    assert app.session_state["assignments"].site_id.tolist() == [
        "NA",
        "NA",
        "right",
        "center",
    ]


def test_incompatible_row_reports_identity_and_keeps_draft_for_correction(
    block, table, configured_row
):
    app = app_for(block, table, configured_row)
    blocks = app.session_state["blocks"].copy()
    path = "Other/Block-260616-131252"
    blocks[path] = replace(
        blocks[path], stores=(Store("_465A", "streams", channels=(1,)),)
    )
    app.session_state["blocks"] = blocks
    app.run()
    widget(app.button, "Approve batch").click().run()
    assert not app.exception
    assert len(app.session_state["assignments"]) == 1
    assert app.session_state["batch_drafts"].iloc[1].include
    assert any(
        path in e.value and "002 / NA" in e.value and "channel 3" in e.value
        for e in app.error
    )
    assert widget(app.button, "Approve batch").disabled is False


def test_deleted_group_disappears_from_pending_batch_choices(
    block, table, configured_row
):
    app = app_for(block, table, configured_row, multiple_groups=True)
    edit_batch(app, {1: {"assignment_group": "Other rig"}})
    widget(app.selectbox, "Group to delete").select("Other rig").run()
    widget(app.button, "Confirm delete group").click().run()
    assert not app.exception
    assert (
        "Other rig"
        not in app.session_state["batch_drafts"].assignment_group.dropna().tolist()
    )
    widget(app.selectbox, "Group to delete").select("Rig").run()
    widget(app.button, "Confirm delete group").click().run()
    assert "Batch" not in [e.label for e in app.expander]
    assert len(app.session_state["assignments"]) == 1


def test_saved_groups_follow_summary_despite_stale_editor_choices(
    block, table, configured_row
):
    app = app_for(block, table, configured_row, multiple_groups=True)
    widget(app.selectbox, "Recording block").select(block.path).run()
    source_id = table.iloc[0].row_id
    edit_batch(
        app,
        {
            0: {"assignment_group": "Other rig", "site_id": "pending site"},
            1: {"assignment_group": "Other rig", "subject_id": "0002"},
        },
    )
    assert not app.exception
    drafts = app.session_state["batch_drafts"]
    assert drafts.iloc[0].assignment_group == "Rig"
    assert drafts.iloc[0].site_id == "pending site"
    assert drafts.iloc[1].assignment_group == "Other rig"
    # Changes through the saved-recording controls override batch state by row ID.
    widget(app.selectbox, "Assignment group").select("Other rig").run()
    widget(app.multiselect, "Recording rows").set_value([source_id]).run()
    widget(app.button, "Apply group to selected rows").click().run()
    assert app.session_state["batch_drafts"].iloc[0].assignment_group == "Other rig"
    widget(app.button, "Remove selected rows from group").click().run()
    assert pd.isna(app.session_state["batch_drafts"].iloc[0].assignment_group)
    assert app.session_state["batch_drafts"].iloc[1].assignment_group == "Other rig"
    widget(app.button, "Approve batch").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert len(saved) == 2
    assert pd.isna(saved.iloc[0].assignment_group)
    assert saved.iloc[0].experimental_signal_channel == 1
    assert saved.iloc[0].site_id == "pending site"
    assert saved.iloc[1].assignment_group == "Other rig"
    status = next(e.value for e in app.dataframe if "Status" in e.value.columns)
    assert pd.isna(status.iloc[0].Group)
    assert status.iloc[1].Group == "Other rig"


def test_leaving_only_group_keeps_saved_batch_row_ungrouped(
    block, table, configured_row
):
    app = app_for(block, table, configured_row)
    widget(app.selectbox, "Recording block").select(block.path).run()
    widget(app.button, "Leave assignment group").click().run()
    assert not app.exception
    assert "Rig" in app.session_state["assignment_groups"]
    assert pd.isna(app.session_state["batch_drafts"].iloc[0].assignment_group)
    assert app.session_state["batch_drafts"].iloc[1].assignment_group == "Rig"
    widget(app.button, "Approve batch").click().run()
    assert not app.exception
    assert pd.isna(app.session_state["assignments"].iloc[0].assignment_group)
    assert app.session_state["assignments"].iloc[1].assignment_group == "Rig"
