from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import export_csv, read_csv
from fibo_table.timebases import timebase_references

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def reference_table(app):
    return next(
        element.value for element in app.dataframe if "Label" in element.value.columns
    )


def configure(app, kind, store, label, edge, event=1, channel=1, trim="align_only"):
    widget(app.radio, "Timebase reference type").set_value(kind).run()
    widget(app.selectbox, f"Timebase {kind.lower()} store").select(store).run()
    if kind == "Stream":
        widget(app.selectbox, "Timebase stream channel").select(channel).run()
        widget(app.selectbox, "Trimming").select(trim).run()
    widget(app.text_input, "Timebase label").input(label).run()
    widget(app.selectbox, "Time-zero edge").select(edge).run()
    widget(app.number_input, "Reference event number").set_value(event).run()


@pytest.mark.parametrize("removed", [2, 3])
def test_add_multiple_of_each_type_edit_remove_and_roundtrip(block, table, removed):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    for kind, store, label, edge, event, channel in (
        ("Epoc", "Cam1", "video", "onset", 2, 1),
        ("Epoc", "Cam1", "trial", "offset", 1, 1),
        ("Stream", "_465A", "behavior", "onset", 3, 3),
        ("Stream", "Gate", "stimulus", "offset", 4, 1),
    ):
        configure(app, kind, store, label, edge, event, channel)
        widget(app.button, "Add timebase").click().run()
        assert not app.exception
        assert widget(app.selectbox, f"Timebase {kind.lower()} store").value is None
        assert (
            sum(
                e.label in ("Timebase epoc store", "Timebase stream store")
                for e in app.selectbox
            )
            == 1
        )
    assert reference_table(app)["Label"].tolist() == [
        "video",
        "trial",
        "behavior",
        "stimulus",
    ]
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.button, "Save assignments").click().run()
    saved = app.session_state["assignments"].copy()
    references = timebase_references(saved.iloc[0].to_dict())
    assert len(references) == 4
    assert [reference["event"] for reference in references] == [2, 1, 3, 4]
    assert references[2]["channel"] == 3
    pd.testing.assert_frame_equal(
        read_csv(export_csv(saved, {block.path: block})), saved
    )

    widget(app.selectbox, "Added timebase reference").select(1).run()
    widget(app.button, "Edit timebase").click().run()
    assert widget(app.radio, "Timebase reference type").value == "Epoc"
    assert widget(app.text_input, "Timebase label").value == "trial"
    widget(app.text_input, "Timebase label").input("trial start").run()
    widget(app.selectbox, "Time-zero edge").select("onset").run()
    widget(app.button, "Update timebase").click().run()
    assert len(reference_table(app)) == 4
    assert reference_table(app)["Label"].tolist()[1] == "trial start"
    widget(app.selectbox, "Added timebase reference").select(removed).run()
    widget(app.button, "Remove timebase").click().run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    remaining = timebase_references(app.session_state["assignments"].iloc[0].to_dict())
    references[1].update(label="trial start", edge="onset")
    assert remaining == [
        reference for index, reference in enumerate(references) if index != removed
    ]
    assert len(app.session_state["assignments"]) == 1
    assert app.session_state["assignments"].iloc[0].row_id == table.iloc[0].row_id


def test_unadded_or_invalid_reference_does_not_enter_saved_collection(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    configure(app, "Epoc", "Cam1", "video", "offset", event=2)
    widget(app.button, "Add timebase").click().run()
    assert any("no usable offset" in error.value for error in app.error)
    widget(app.button, "Save assignments").click().run()
    assert timebase_references(app.session_state["assignments"].iloc[0].to_dict()) == []
    widget(app.selectbox, "Time-zero edge").select("onset").run()
    widget(app.button, "Add timebase").click().run()
    configure(app, "Stream", "Gate", " VIDEO ", "onset")
    widget(app.button, "Add timebase").click().run()
    assert any("different timebase labels" in error.value for error in app.error)
    widget(app.button, "Save assignments").click().run()
    saved = timebase_references(app.session_state["assignments"].iloc[0].to_dict())
    assert [reference["label"] for reference in saved] == ["video"]
    assert not app.exception
