from dataclasses import replace
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from fibo_table.stores import Store

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def event_table(app):
    return next(e.value for e in app.dataframe if "Onset (s)" in e.value.columns)


def app_for(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    return app.run()


def select_epoc(app, name):
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    widget(app.selectbox, "Timebase epoc store").select(name).run()
    return app


def test_event_times_follow_selected_epoc_only_within_timebases(block, table):
    second = Store("TTL_", "epocs", onsets=(1.25, 3.5), offsets=(2.0, 4.0))
    block = replace(block, stores=(*block.stores, second))
    app = app_for(block, table)
    assert not app.exception
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)
    widget(app.selectbox, "Timebase epoc store").select("Cam1").run()
    assert event_table(app).Event.tolist() == [1, 2]
    assert event_table(app)["Offset status"].tolist() == ["Available", "Open-ended"]
    assert any(
        "Onset (s)" in e.value.columns
        for e in widget(app.expander, "Timebases").dataframe
    )
    assert not any(
        "Onset (s)" in e.value.columns
        for e in widget(app.expander, "Discovered stores").dataframe
    )
    assert not any(e.label == "Epoc store to inspect" for e in app.selectbox)
    widget(app.selectbox, "Timebase epoc store").select("TTL_").run()
    assert event_table(app)["Onset (s)"].tolist() == [1.25, 3.5]
    assert event_table(app)["Offset (s)"].tolist() == [2.0, 4.0]
    widget(app.radio, "Timebase reference type").set_value("Stream").run()
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    assert event_table(app)["Onset (s)"].tolist() == [1.25, 3.5]
    widget(app.selectbox, "Timebase epoc store").select(None).run()
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_event_inspection_is_hidden_without_a_saved_recording(block, table):
    app = app_for(block, table.iloc[:0])
    assert not app.exception
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)
    assert not any(e.value == "Epoc event times" for e in app.subheader)


def test_listing_without_index_explains_required_metadata(block, table):
    block = replace(block, stores=(Store("Cam1", "epocs"),))
    app = select_epoc(app_for(block, table), "Cam1")
    assert not app.exception
    assert any(
        ".tsq" in e.value and "TEV and SEV files are not needed" in e.value
        for e in app.info
    )
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)


def test_known_empty_store_has_distinct_message_from_missing_index(block, table):
    block = replace(
        block, stores=(Store("Cam1", "epocs", onsets=(), offsets=(), recorded=True),)
    )
    app = select_epoc(app_for(block, table), "Cam1")
    assert not app.exception
    assert any("No event timestamps were found" in e.value for e in app.info)
    assert not any("Upload this block's .tsq" in e.value for e in app.info)


def test_inspection_follows_block_and_selected_metadata(block, table):
    other = replace(
        block, path="Other/Block", stores=(Store("TTL_", "epocs", onsets=(3.0,)),)
    )
    app = select_epoc(app_for(block, table), "Cam1")
    app.session_state["blocks"] = {block.path: block, other.path: other}
    app.run()
    widget(app.selectbox, "Recording block").select(other.path).run()
    assert not any("Onset (s)" in e.value.columns for e in app.dataframe)
    widget(app.selectbox, "Recording block").select(block.path).run()
    select_epoc(app, "Cam1")
    assert widget(app.selectbox, "Timebase epoc store").value == "Cam1"
    changed = replace(block, stores=(Store("Cam1", "epocs", onsets=(10.0,)),))
    app.session_state["blocks"] = {changed.path: changed, other.path: other}
    app.run()
    assert not app.exception
    assert widget(app.selectbox, "Timebase epoc store").value == "Cam1"
    assert event_table(app)["Onset (s)"].tolist() == [10.0]
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
