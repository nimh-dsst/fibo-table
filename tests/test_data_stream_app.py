from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import (
    assignment_values,
    create_row,
    export_csv,
    read_csv,
    update_assignments,
)
from fibo_table.data_streams import data_stream_references

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(e for e in elements if e.label == label)


def app_for(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    return app.run()


def inputs(app):
    return next(
        e.value
        for e in app.dataframe
        if set(e.value.columns) == {"Label", "Store", "Channel"}
    )


def configure(app, label, store="Inp_", channel=3):
    widget(app.text_input, "Data stream label").input(label).run()
    widget(app.selectbox, "Data stream store").select(store).run()
    channels = [e for e in app.selectbox if e.label == "Data stream channel"]
    if channels:
        channels[0].select(channel).run()
    else:
        manual = [e for e in app.number_input if e.label == "Data stream channel"]
        if manual:
            manual[0].set_value(channel).run()


@pytest.mark.parametrize("sole_channel", [1, 7])
def test_single_data_stream_channel_is_hidden_and_saved_exactly(
    data_block, table, sole_channel
):
    data_block = replace(
        data_block,
        stores=tuple(
            replace(store, channels=(sole_channel,)) if store.name == "Inp_" else store
            for store in data_block.stores
        ),
    )
    app = app_for(data_block, table)
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    configure(app, "opto", "Inp_", sole_channel)
    assert not any(
        e.label == "Data stream channel" for e in (*app.selectbox, *app.number_input)
    )
    widget(app.button, "Add data stream").click().run()
    widget(app.button, "Save assignments").click().run()
    expected = [{"label": "opto", "store": "Inp_", "channel": sole_channel}]
    assert (
        data_stream_references(app.session_state["assignments"].iloc[0].to_dict())
        == expected
    )
    widget(app.selectbox, "Added data stream").select(0).run()
    widget(app.button, "Edit data stream").click().run()
    widget(app.selectbox, "Data stream store").select("_465A").run()
    widget(app.selectbox, "Data stream channel").select(3).run()
    widget(app.selectbox, "Data stream store").select("Aux_").run()
    assert widget(app.number_input, "Data stream channel")
    widget(app.selectbox, "Data stream store").select("Inp_").run()
    assert not any(
        e.label == "Data stream channel" for e in (*app.selectbox, *app.number_input)
    )
    widget(app.button, "Update data stream").click().run()
    widget(app.button, "Save assignments").click().run()
    saved = app.session_state["assignments"]
    assert data_stream_references(saved.iloc[0].to_dict()) == expected
    pd.testing.assert_frame_equal(
        read_csv(export_csv(saved, {data_block.path: data_block})), saved
    )
    assert not app.exception


def test_add_edit_remove_clear_and_view_multiple_data_streams(data_block, table):
    app = app_for(data_block, table)
    assert not widget(app.expander, "Data streams").proto.expanded
    for label, store, channel in (("opto", "Inp_", 3), ("force", "Gate", 1)):
        configure(app, label, store, channel)
        widget(app.button, "Add data stream").click().run()
        assert not app.exception
        assert widget(app.selectbox, "Data stream store").value is None
    assert inputs(app).Label.tolist() == ["opto", "force"]
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.button, "Save assignments").click().run()
    saved = app.session_state["assignments"].copy()
    assert len(data_stream_references(saved.iloc[0].to_dict())) == 2
    pd.testing.assert_frame_equal(
        read_csv(export_csv(saved, {data_block.path: data_block})), saved
    )
    widget(app.radio, "Summary view").set_value("Data Stream").run()
    summary = next(
        e.value for e in app.dataframe if "Subject" in e.value and "Label" in e.value
    )
    assert summary.Label.tolist() == ["opto", "force"]
    assert summary.Channel.tolist() == [3, 1]
    widget(app.selectbox, "Added data stream").select(1).run()
    widget(app.button, "Edit data stream").click().run()
    assert widget(app.text_input, "Data stream label").value == "force"
    configure(app, "pressure", "Inp_", 7)
    widget(app.button, "Update data stream").click().run()
    assert inputs(app).Label.tolist() == ["opto", "pressure"]
    widget(app.selectbox, "Added data stream").select(0).run()
    widget(app.button, "Remove data stream").click().run()
    widget(app.button, "Save assignments").click().run()
    assert data_stream_references(
        app.session_state["assignments"].iloc[0].to_dict()
    ) == [{"label": "pressure", "store": "Inp_", "channel": 7}]
    widget(app.selectbox, "Added data stream").select(0).run()
    widget(app.button, "Remove data stream").click().run()
    widget(app.button, "Save assignments").click().run()
    saved = app.session_state["assignments"]
    assert data_stream_references(saved.iloc[0].to_dict()) == []
    assert saved.row_id.tolist() == table.row_id.tolist()
    summary = next(
        e.value for e in app.dataframe if "Subject" in e.value and "Label" in e.value
    )
    assert len(summary) == 1 and summary.Label.isna().all()
    assert not app.exception


def test_invalid_or_unadded_streams_do_not_enter_saved_collection(data_block, table):
    app = app_for(data_block, table)
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    configure(app, "")
    widget(app.button, "Add data stream").click().run()
    assert any("label" in error.value for error in app.error)
    configure(app, "opto")
    widget(app.button, "Add data stream").click().run()
    configure(app, " OPTO ", "Inp_", 7)
    widget(app.button, "Add data stream").click().run()
    assert any("different labels" in error.value for error in app.error)
    widget(app.button, "Save assignments").click().run()
    assert data_stream_references(
        app.session_state["assignments"].iloc[0].to_dict()
    ) == [{"label": "opto", "store": "Inp_", "channel": 3}]
    assert not app.exception


def test_unsaved_lists_and_editors_are_separate_by_recording(data_block, table):
    table = create_row(table, data_block, "001", "right", datetime(2026, 5, 1, 9, 30))
    first, second = table.row_id.tolist()
    app = app_for(data_block, table)
    widget(app.selectbox, "Recording row").select(first).run()
    configure(app, "opto")
    widget(app.button, "Add data stream").click().run()
    configure(app, "temperature", "Aux_", 9)
    widget(app.selectbox, "Recording row").select(second).run()
    assert widget(app.text_input, "Data stream label").value == ""
    assert not any(
        set(e.value.columns) == {"Label", "Store", "Channel"} for e in app.dataframe
    )
    widget(app.selectbox, "Recording row").select(first).run()
    assert inputs(app).Label.tolist() == ["opto"]
    assert widget(app.text_input, "Data stream label").value == "temperature"
    assert widget(app.number_input, "Data stream channel").value == 9
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    assert not app.exception


def test_group_creation_uses_unsaved_inputs_and_bulk_refresh_replaces_stale_lists(
    data_block, table
):
    table = create_row(table, data_block, "001", "right", datetime(2026, 5, 1, 9, 30))
    first, second = table.row_id.tolist()
    app = app_for(data_block, table)
    widget(app.selectbox, "Recording row").select(first).run()
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    configure(app, "opto")
    widget(app.button, "Add data stream").click().run()
    widget(app.text_input, "New group name").input("Rig")
    widget(app.button, "Add Group").click().run()
    assert (
        data_stream_references(app.session_state["assignment_groups"]["Rig"])[0][
            "label"
        ]
        == "opto"
    )
    widget(app.selectbox, "Recording row").select(second).run()
    configure(app, "stale", "Gate", 1)
    widget(app.button, "Add data stream").click().run()
    widget(app.multiselect, "Recording rows").set_value([second]).run()
    widget(app.button, "Apply group to selected rows").click().run()
    assert inputs(app).Label.tolist() == ["opto"]
    assert widget(app.text_input, "Data stream label").value == ""
    widget(app.button, "Save group assignments").click().run()
    saved = app.session_state["assignments"]
    assert all(
        data_stream_references(row)[0]["label"] == "opto"
        for row in saved.to_dict("records")
    )
    assert not app.exception


def test_earlier_session_tables_and_group_presets_migrate(
    data_block, table, configured_row
):
    table = update_assignments(table, table.iloc[0].row_id, configured_row)
    table.loc[0, "assignment_group"] = "Earlier rig"
    settings = assignment_values(table.iloc[0].to_dict())
    del settings["data_streams"]
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {data_block.path: data_block}
    app.session_state["assignments"] = table.drop(columns="data_streams")
    app.session_state["assignment_groups"] = {"Earlier rig": settings}
    app.run()
    assert app.session_state["assignments"].data_streams.isna().all()
    assert app.session_state["assignment_groups"]["Earlier rig"]["data_streams"] == "[]"
    configure(app, "opto")
    widget(app.button, "Add data stream").click().run()
    widget(app.button, "Save group assignments").click().run()
    assert (
        data_stream_references(app.session_state["assignment_groups"]["Earlier rig"])[
            0
        ]["label"]
        == "opto"
    )
    assert not app.exception
