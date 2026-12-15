from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
import tdt
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import validate
from fibo_table.data_streams import data_stream_references
from fibo_table.stores import Store

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(e for e in elements if e.label == label)


def app_for(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    return app.run()


@pytest.mark.parametrize("kind", ["unknown", "streams"])
def test_confirmed_stream_is_available_in_every_stream_role_and_can_be_saved(
    monkeypatch, block, table, stream_index, kind
):
    sdk_read = tdt.read_block
    calls = []

    def read_block(path, **options):
        calls.append(options)
        return sdk_read(path, **options)

    monkeypatch.setattr(tdt, "read_block", read_block)
    block = replace(
        block,
        stores=(*block.stores, Store("Wav1", kind, recorded=False)),
        metadata_files=(("Block.tsq", stream_index),),
    )
    app = app_for(block, table)
    if kind == "unknown":
        widget(app.selectbox, "Data type for Wav1").select("streams").run()
        widget(app.button, "Confirm store types").click().run()
    else:
        assert "Wav1" in widget(app.selectbox, "Data stream store").options
        widget(app.button, "Check stream metadata").click().run()
    assert not app.exception
    assert app.session_state["blocks"][block.path].store("Wav1").stream_verified
    assert any("Wav1: confirmed by TDT" in e.value for e in app.success)
    reads = len(calls)
    widget(app.selectbox, "Experimental signal store").select("Wav1").run()
    widget(app.selectbox, "Experimental signal channel").select(7).run()
    widget(app.selectbox, "Isosbestic signal store (optional)").select("Wav1").run()
    labels = [
        "Experimental raw signal store",
        "Isosbestic raw signal store",
        "Experimental modulating signal store",
        "Isosbestic modulating signal store",
        "Data stream store",
    ]
    for label in labels:
        assert "Wav1" in widget(app.selectbox, label).options
    widget(app.radio, "Timebase reference type").set_value("Stream").run()
    assert "Wav1" in widget(app.selectbox, "Timebase stream store").options
    widget(app.text_input, "Data stream label").input("opto")
    widget(app.selectbox, "Data stream store").select("Wav1").run()
    widget(app.selectbox, "Data stream channel").select(7).run()
    widget(app.button, "Add data stream").click().run()
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert saved.row_id.tolist() == table.row_id.tolist()
    assert saved.iloc[0].experimental_signal_store == "Wav1"
    assert saved.iloc[0].experimental_signal_channel == 7
    assert data_stream_references(saved.iloc[0].to_dict()) == [
        {"label": "opto", "store": "Wav1", "channel": 7}
    ]
    assert len(calls) == reads


def test_unverified_stream_remains_selectable_with_pending_notes(block, table):
    block = replace(block, stores=(*block.stores, Store("Aux_", recorded=False)))
    app = app_for(block, table)
    widget(app.selectbox, "Data type for Aux_").select("streams").run()
    widget(app.button, "Confirm store types").click().run()
    assert "Aux_" in widget(app.selectbox, "Data stream store").options
    assert "Aux_" in widget(app.selectbox, "Experimental signal store").options
    assert any("verification pending" in e.value for e in app.warning)
    widget(app.selectbox, "Experimental signal store").select("Aux_").run()
    widget(app.number_input, "Experimental signal channel").set_value(9).run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    current = app.session_state["blocks"][block.path]
    errors, pending = validate(
        app.session_state["assignments"].iloc[0].to_dict(), current
    )
    assert not errors and any(".tsq" in note for note in pending)


def test_recheck_refreshes_invalid_channels_and_preserves_pending_edits(
    block, table, stream_index
):
    block = replace(
        block,
        stores=(*block.stores, Store("Wav1", "streams", recorded=False)),
        metadata_files=(("Block.tsq", stream_index),),
    )
    app = app_for(block, table)
    widget(app.text_input, "Data stream label").input("pending label")
    widget(app.selectbox, "Data stream store").select("Wav1").run()
    widget(app.number_input, "Data stream channel").set_value(9).run()
    widget(app.button, "Check stream metadata").click().run()
    assert not app.exception
    assert widget(app.text_input, "Data stream label").value == "pending label"
    assert widget(app.selectbox, "Data stream store").value == "Wav1"
    assert widget(app.selectbox, "Data stream channel").value in (3, 7)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_known_epoc_cannot_remain_selected_as_a_stream_after_check(
    block, table, stream_index
):
    block = replace(
        block,
        stores=tuple(
            Store("Cam1", "streams") if s.name == "Cam1" else s for s in block.stores
        ),
        metadata_files=(("Block.tsq", stream_index),),
    )
    app = app_for(block, table)
    widget(app.selectbox, "Experimental signal store").select("Cam1").run()
    widget(app.button, "Check stream metadata").click().run()
    assert not app.exception
    assert "Cam1" not in widget(app.selectbox, "Experimental signal store").options
    assert "Cam1" not in widget(app.selectbox, "Data stream store").options
    assert widget(app.selectbox, "Experimental signal store").value is None
    assert any("TDT identifies this store as epocs" in e.value for e in app.error)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
