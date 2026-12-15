from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
import tdt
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


def unknown_epoc_block(block, metadata_files=()):
    return replace(
        block,
        stores=tuple(Store("Cam1") if s.name == "Cam1" else s for s in block.stores),
        metadata_files=metadata_files,
    )


def confirm_epoc(app):
    widget(app.selectbox, "Data type for Cam1").select("epocs").run()
    return widget(app.button, "Confirm store types").click().run()


def test_confirmed_epoc_is_read_once_and_event_times_are_available(
    monkeypatch, block, table, paired_epoc_index
):
    calls = []
    sdk_read = tdt.read_block

    def read_block(path, **options):
        calls.append(options)
        return sdk_read(path, **options)

    monkeypatch.setattr(tdt, "read_block", read_block)
    block = unknown_epoc_block(block, (("Block.tsq", paired_epoc_index),))
    app = app_for(block, table)
    assert not calls
    app = confirm_epoc(app)
    assert not app.exception
    assert len(calls) == 1 and calls[0]["store"] == "Cam1"
    assert app.session_state["blocks"][block.path].store("Cam1").epoc_checked
    catalog = widget(app.expander, "Discovered stores")
    assert any(
        "Cam1: read successfully (2 event(s))" in e.value for e in catalog.success
    )
    select_epoc(app, "Cam1")
    assert event_table(app)["Onset (s)"].tolist() == pytest.approx((2.0, 7.0))
    assert event_table(app)["Offset (s)"].tolist() == pytest.approx((4.0, 9.0))
    assert widget(app.number_input, "Reference event number").value == 1
    widget(app.number_input, "Reference event number").set_value(2).run()
    assert len(calls) == 1
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("missing", "Upload this block's .tsq"),
        ("corrupt", "Unreadable epoc index"),
        ("absent", "did not return 'Cam1' as an epoc"),
        ("empty", "read successfully, but no events were found"),
    ],
)
def test_confirmation_explains_epoc_read_problems_and_preserves_assignments(
    monkeypatch, block, table, case, message
):
    calls = []

    def read_block(path, **options):
        calls.append(options)
        if case == "corrupt":
            raise OSError("Unreadable epoc index")
        stores = tdt.StructType()
        if case == "empty":
            stores.Cam1 = tdt.StructType(type_str="epocs", onset=[], offset=[])
        return tdt.StructType(stores=stores)

    monkeypatch.setattr(tdt, "read_block", read_block)
    metadata = () if case == "missing" else (("Block.tsq", b"index"),)
    block = unknown_epoc_block(block, metadata)
    app = confirm_epoc(app_for(block, table))
    assert not app.exception
    store = app.session_state["blocks"][block.path].store("Cam1")
    assert store.kind == "epocs" and store.epoc_checked
    assert any(message in e.value for e in app.warning)
    select_epoc(app, "Cam1")
    assert any(message in e.value for e in widget(app.expander, "Timebases").warning)
    app.run()
    assert len(calls) == (0 if case == "missing" else 1)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_confirmation_works_without_rows_and_keeps_other_blocks_separate(
    monkeypatch, block, table, paired_epoc_index
):
    sdk_read = tdt.read_block
    calls = []

    def read_block(path, **options):
        calls.append(Path(path, "Block.tsq").read_bytes())
        return sdk_read(path, **options)

    monkeypatch.setattr(tdt, "read_block", read_block)
    block = unknown_epoc_block(block, (("Block.tsq", paired_epoc_index),))
    other = replace(block, path="Other/Block", metadata_files=())
    app = app_for(block, table.iloc[:0])
    app.session_state["blocks"] = {block.path: block, other.path: other}
    app.run()
    app = confirm_epoc(app)
    assert not app.exception
    assert calls == [paired_epoc_index]
    assert app.session_state["assignments"].empty
    assert app.session_state["blocks"][other.path] == other
    widget(app.selectbox, "Recording block").select(other.path).run()
    assert not any("Cam1: read successfully" in e.value for e in app.success)
