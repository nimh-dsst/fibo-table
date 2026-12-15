from dataclasses import replace
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import (
    create_row,
    empty_table,
    export_csv,
    update_assignments,
)
from fibo_table.stores import Block
from fibo_table.timebases import timebase_references

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def test_empty_page_has_directory_uploader_and_no_exceptions():
    app = AppTest.from_file(APP).run()
    assert not app.exception
    assert app.title[0].value == "fibo-table"
    uploader = app.get("file_uploader")[0]
    assert uploader.proto.accept_directory
    assert set(uploader.proto.type) == {".txt", ".tsq", ".tbk", ".tnt"}
    assert widget(app.expander, "Streams and Epocs (S&E)").proto.expanded
    assert any("Choose a tank directory above" in e.value for e in app.info)


def test_directory_discovery_skips_extra_payloads_and_survives_reruns(monkeypatch):
    class Upload:
        def __init__(self, name, content=None):
            self.name = name
            self.file_id = name
            self.content = content
            self.size = len(content) if content is not None else 100
            self.reads = 0

        def getvalue(self):
            assert self.content is not None, f"Unexpected payload read: {self.name}"
            self.reads += 1
            return self.content

    listing = Upload(
        "Tank/Block/StoresListing.txt",
        b"Subject : 001\nObject ID : Wave1 - Stream Data Storage\n"
        b"Store ID : Wav1\nChannels : 1\n",
    )
    extra = [
        Upload(f"Tank/Block/Block{suffix}")
        for suffix in (".Tdx", ".tev", ".tin", ".SEV", ".mp4", ".txt")
    ]
    file_uploader = st.file_uploader

    def uploaded_files(*args, **kwargs):
        if kwargs.get("key") == "tank_uploads":
            return [listing, *extra]
        return file_uploader(*args, **kwargs)

    monkeypatch.setattr(st, "file_uploader", uploaded_files)
    app = AppTest.from_file(APP).run()
    assert not app.exception
    assert not app.error
    assert app.session_state["blocks"]["Tank/Block"].stores[0].name == "Wav1"
    assert widget(app.text_input, "Subject ID").value == "001"
    assert listing.reads == 1
    app.run()
    assert not app.exception
    assert listing.reads == 1
    assert all(file.reads == 0 for file in extra)


def test_subject_prefill_is_editable_and_saved_value_survives_rediscovery(block):
    block = replace(block, path="Tank/Block-260616-131252", subject_id="001")
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    assert widget(app.text_input, "Subject ID").value == "001"
    widget(app.text_input, "Subject ID").input("manually corrected")
    widget(app.button, "Create row").click().run()
    assert app.error  # Site ID is still required; keep the user's correction.
    assert widget(app.text_input, "Subject ID").value == "manually corrected"
    widget(app.text_input, "Site ID").input("NA")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert app.session_state["assignments"].iloc[0].subject_id == "manually corrected"
    app.session_state["blocks"] = {
        block.path: replace(block, subject_id="new listing value")
    }
    app.run()
    assert widget(app.text_input, "Subject ID").value == "manually corrected"
    assert app.session_state["assignments"].iloc[0].subject_id == "manually corrected"


def test_subject_defaults_follow_selected_block_and_missing_subject_stays_blank(block):
    first = replace(block, subject_id="001")
    second = replace(block, path="Tank/Block-002", subject_id="NA")
    third = replace(block, path="Tank/Block-003")
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {b.path: b for b in (first, second, third)}
    app.run()
    assert widget(app.text_input, "Subject ID").value == "001"
    widget(app.selectbox, "Recording block").select(second.path).run()
    assert widget(app.text_input, "Subject ID").value == "NA"
    widget(app.selectbox, "Recording block").select(third.path).run()
    assert widget(app.text_input, "Subject ID").value == ""
    widget(app.selectbox, "Recording block").select(first.path).run()
    assert widget(app.text_input, "Subject ID").value == "001"


def test_create_assign_edit_and_switch_blocks(block):
    app = AppTest.from_file(APP)
    second = Block("Tank/Block-002", block.stores, "second")
    app.session_state["blocks"] = {block.path: block, second.path: second}
    app.session_state["assignments"] = empty_table()
    app.run()
    widget(app.button, "Create row").click().run()
    assert app.error and app.session_state["assignments"].empty
    widget(app.text_input, "Subject ID").input("001")
    widget(app.text_input, "Site ID").input("NA")
    widget(app.date_input, "Session date").set_value(date(2026, 5, 1))
    widget(app.time_input, "Session time").set_value(time(9, 30))
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert len(app.session_state["assignments"]) == 1
    row_id = app.session_state["assignments"].iloc[0].row_id
    assert widget(app.radio, "3S mode").value == "Edit Existing"
    assert widget(app.selectbox, "Recording row").value == row_id
    assert widget(app.text_input, "Site ID").value == "NA"
    assert widget(app.expander, "Streams and Epocs (S&E)")
    assert widget(app.selectbox, "Experimental signal store").value is None
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, "Experimental signal channel").select(3).run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    assert app.session_state["assignments"].iloc[0].experimental_signal_channel == 3
    widget(app.selectbox, "Recording block").select(second.path).run()
    assert not any(e.label == "Experimental signal store" for e in app.selectbox)
    widget(app.text_input, "Subject ID").input("002")
    widget(app.text_input, "Site ID").input("right")
    widget(app.date_input, "Session date").set_value(date(2026, 5, 1))
    widget(app.time_input, "Session time").set_value(time(9, 30))
    widget(app.button, "Create row").click().run()
    second_id = app.session_state["assignments"].iloc[-1].row_id
    assert widget(app.radio, "3S mode").value == "Edit Existing"
    assert widget(app.selectbox, "Recording row").value == second_id
    assert widget(app.selectbox, "Experimental signal store").value is None
    widget(app.selectbox, "Recording block").select(block.path).run()
    assert widget(app.selectbox, "Experimental signal channel").value == 3
    assert app.session_state["assignments"].iloc[0].row_id == row_id
    assert not app.exception


def test_timebase_settings_default_event_and_label_validation(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    assert widget(app.radio, "Timebase reference type").value is None
    assert not any(
        e.label in ("Timebase epoc store", "Timebase stream store")
        for e in app.selectbox
    )
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    assert not any(e.label == "Timebase stream store" for e in app.selectbox)
    widget(app.selectbox, "Timebase epoc store").select("Cam1").run()
    assert widget(app.number_input, "Reference event number").value == 1
    widget(app.text_input, "Timebase label").input("video").run()
    widget(app.selectbox, "Time-zero edge").select("onset").run()
    widget(app.number_input, "Reference event number").set_value(2).run()
    widget(app.radio, "Timebase reference type").set_value("Stream").run()
    assert not any(e.label == "Timebase epoc store" for e in app.selectbox)
    widget(app.selectbox, "Timebase stream store").select("Gate").run()
    assert widget(app.number_input, "Reference event number").value == 1
    widget(app.text_input, "Timebase label").input("video").run()
    widget(app.selectbox, "Time-zero edge").select("offset").run()
    widget(app.number_input, "Reference event number").set_value(3).run()
    widget(app.selectbox, "Trimming").select("high_only").run()
    widget(app.radio, "Timebase reference type").set_value("Epoc").run()
    app.run()
    assert widget(app.selectbox, "Timebase epoc store").value == "Cam1"
    assert widget(app.text_input, "Timebase label").value == "video"
    assert widget(app.selectbox, "Time-zero edge").value == "onset"
    assert widget(app.number_input, "Reference event number").value == 2
    assert not any(e.label == "Trimming" for e in app.selectbox)
    widget(app.button, "Add timebase").click().run()
    assert widget(app.selectbox, "Timebase epoc store").value is None
    assert pd.isna(app.session_state["assignments"].iloc[0].timebase_epoc_store)
    widget(app.radio, "Timebase reference type").set_value("Stream").run()
    assert widget(app.selectbox, "Timebase stream store").value == "Gate"
    assert widget(app.text_input, "Timebase label").value == "video"
    assert widget(app.selectbox, "Trimming").value == "high_only"
    widget(app.button, "Add timebase").click().run()
    assert any("different timebase labels" in e.value for e in app.error)
    widget(app.text_input, "Timebase label").input("behavior").run()
    widget(app.button, "Add timebase").click().run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    row = app.session_state["assignments"].iloc[0]
    assert row.timebase_epoc_label == "video"
    assert row.timebase_epoc_event == 2
    assert row.timebase_stream_label == "behavior"
    assert row.timebase_stream_edge == "offset"
    assert row.timebase_stream_event == 3
    assert row.timebase_stream_trim == "high_only"
    assert len(app.session_state["assignments"]) == 1
    assert len(timebase_references(row.to_dict())) == 2
    widget(app.selectbox, "Added timebase reference").select(1).run()
    widget(app.button, "Edit timebase").click().run()
    assert widget(app.text_input, "Timebase label").value == "behavior"
    assert widget(app.selectbox, "Time-zero edge").value == "offset"
    assert widget(app.number_input, "Reference event number").value == 3
    assert widget(app.selectbox, "Trimming").value == "high_only"


def test_saved_legacy_timebases_remain_until_explicitly_removed(block, table):
    values = {
        "experimental_signal_store": "_465A",
        "experimental_signal_channel": 3,
        "timebase_epoc_store": "Cam1",
        "timebase_epoc_label": "video",
        "timebase_epoc_edge": "onset",
        "timebase_epoc_event": 2,
        "timebase_stream_store": "_465A",
        "timebase_stream_channel": 3,
        "timebase_stream_label": "behavior",
        "timebase_stream_edge": "offset",
        "timebase_stream_event": 4,
        "timebase_stream_trim": "align_only",
    }
    table = update_assignments(table, table.iloc[0].row_id, values)
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table.drop(columns="timebase_references")
    app.run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    saved = app.session_state["assignments"].iloc[0]
    assert timebase_references(saved.to_dict()) == timebase_references(
        table.iloc[0].to_dict()
    )
    widget(app.selectbox, "Added timebase reference").select(1).run()
    widget(app.button, "Edit timebase").click().run()
    assert widget(app.radio, "Timebase reference type").value == "Stream"
    assert widget(app.selectbox, "Timebase stream store").value == "_465A"
    assert widget(app.selectbox, "Timebase stream channel").value == 3
    widget(app.button, "Cancel timebase edit").click().run()
    widget(app.selectbox, "Added timebase reference").select(0).run()
    widget(app.button, "Remove timebase").click().run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    saved = app.session_state["assignments"].iloc[0]
    for field, value in values.items():
        if field.startswith("timebase_epoc_"):
            assert pd.isna(saved[field])
        else:
            assert saved[field] == value

    widget(app.selectbox, "Added timebase reference").select(0).run()
    widget(app.button, "Remove timebase").click().run()
    widget(app.button, "Save assignments").click().run()
    saved = app.session_state["assignments"].iloc[0]
    assert all(
        pd.isna(saved[field]) for field in values if field.startswith("timebase_")
    )
    assert timebase_references(saved.to_dict()) == []


@pytest.mark.parametrize(
    "path",
    [
        "Tank/Block-260616-131252",
        "Tank-260616-131252/Block-001",
    ],
)
def test_session_autofill_defaults_to_minutes_and_allows_full_precision_override(
    block, path
):
    block = replace(block, path=path)
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    assert widget(app.date_input, "Session date").value == date(2026, 6, 16)
    assert widget(app.time_input, "Session time").value == time(13, 12, 52)
    assert widget(app.selectbox, "Session datetime precision").value == "minute"
    widget(app.text_input, "Subject ID").input("001")
    widget(app.text_input, "Site ID").input("NA")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert (
        app.session_state["assignments"].iloc[0].session_datetime
        == "2026-06-16T13:12:00"
    )
    widget(app.selectbox, "Recording row").select(
        app.session_state["assignments"].iloc[0].row_id
    ).run()
    widget(app.date_input, "Session date").set_value(date(2026, 6, 20))
    widget(app.time_input, "Session time").set_value(time(10, 25, 30))
    widget(app.selectbox, "Session datetime precision").select("second")
    widget(app.button, "Update 3S").click().run()
    app.run()
    assert not app.exception
    assert widget(app.date_input, "Session date").value == date(2026, 6, 20)
    assert widget(app.time_input, "Session time").value == time(10, 25, 30)


def test_session_precision_applies_when_creating_and_updating_row(block):
    block = replace(block, path="Tank/Block-260616-131252")
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    widget(app.text_input, "Subject ID").input("001")
    widget(app.text_input, "Site ID").input("NA")
    widget(app.selectbox, "Session datetime precision").select("minute")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    row = app.session_state["assignments"].iloc[0]
    assert row.session_datetime == "2026-06-16T13:12:00"
    assert row.session_datetime_precision == "minute"
    assert widget(app.time_input, "Session time").value == time(13, 12)
    widget(app.selectbox, "Recording row").select(row.row_id).run()
    widget(app.time_input, "Session time").set_value(time(13, 59, 59))
    widget(app.selectbox, "Session datetime precision").select("hour")
    widget(app.button, "Update 3S").click().run()
    assert not app.exception
    assert (
        app.session_state["assignments"].iloc[0].session_datetime
        == "2026-06-16T13:00:00"
    )
    assert widget(app.time_input, "Session time").value == time(13)


def test_existing_session_values_and_legacy_state_take_precedence(block, table):
    block = replace(block, path="Tank/Block-260616-131252")
    table.loc[0, "block_path"] = block.path
    row_id = table.iloc[0].row_id
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table.drop(columns="session_datetime_precision")
    app.run()
    assert not app.exception
    assert widget(app.date_input, "Session date").value == date(2026, 5, 1)
    assert widget(app.time_input, "Session time").value == time(9, 30)
    assert app.session_state["assignments"].iloc[0].row_id == row_id
    assert (
        app.session_state["assignments"].iloc[0].session_datetime_precision == "second"
    )


def test_date_precision_supports_manual_date_without_time(block):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    widget(app.text_input, "Subject ID").input("001")
    widget(app.text_input, "Site ID").input("NA")
    widget(app.date_input, "Session date").set_value(date(2026, 6, 16))
    widget(app.selectbox, "Session datetime precision").select("day")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert not app.error
    assert (
        app.session_state["assignments"].iloc[0].session_datetime
        == "2026-06-16T00:00:00"
    )


def test_new_and_edit_modes_create_multiple_sites_and_correct_only_selected_row(block):
    block = replace(block, path="Tank/Block-260616-131252", subject_id="001")
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    assert widget(app.radio, "3S mode").value == "New"
    widget(app.text_input, "Site ID").input("left")
    widget(app.selectbox, "Session datetime precision").select("minute")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert widget(app.radio, "3S mode").value == "Edit Existing"
    assert widget(app.text_input, "Site ID").value == "left"
    assert widget(app.text_input, "Subject ID").value == "001"
    assert widget(app.time_input, "Session time").value == time(13, 12)
    assert widget(app.selectbox, "Session datetime precision").value == "minute"
    assert widget(app.expander, "Subject-Site-Session (3S)").proto.expanded
    first_id = app.session_state["assignments"].iloc[0].row_id
    assert widget(app.selectbox, "Recording row").value == first_id
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, "Experimental signal channel").select(3).run()
    widget(app.button, "Save assignments").click().run()
    first = app.session_state["assignments"].iloc[0].copy()

    widget(app.radio, "3S mode").set_value("New").run()
    assert widget(app.text_input, "Subject ID").value == "001"
    assert widget(app.text_input, "Site ID").value == ""
    assert widget(app.time_input, "Session time").value == time(13, 12)
    assert widget(app.selectbox, "Session datetime precision").value == "minute"
    widget(app.text_input, "Site ID").input("right")
    assert widget(app.text_input, "Site ID").value == "right"
    assert len(app.session_state["assignments"]) == 1  # Field edits alone do not save.
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert not app.error, [error.value for error in app.error]
    saved = app.session_state["assignments"]
    assert saved.site_id.tolist() == ["left", "right"]
    assert saved.row_id.nunique() == 2
    pd.testing.assert_series_equal(saved.iloc[0], first)
    second_id = saved.iloc[1].row_id
    assert widget(app.radio, "3S mode").value == "New"
    assert widget(app.selectbox, "Recording row").value is None
    assert widget(app.text_input, "Site ID").value == ""
    widget(app.selectbox, "Recording row").select(second_id).run()
    assert widget(app.selectbox, "Experimental signal store").value is None
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.button, "Save assignments").click().run()
    second = app.session_state["assignments"].iloc[1].copy()

    widget(app.selectbox, "Recording row").select(first_id).run()
    assert widget(app.selectbox, "Experimental signal channel").value == 3
    assert widget(app.text_input, "Site ID").value == "left"
    widget(app.text_input, "Site ID").input("left-corrected")
    assert app.session_state["assignments"].iloc[0].site_id == "left"
    widget(app.button, "Update 3S").click().run()
    assert not app.exception
    saved = app.session_state["assignments"]
    assert len(saved) == 2 and saved.iloc[0].row_id == first_id
    assert saved.iloc[0].site_id == "left-corrected"
    assert saved.iloc[0].experimental_signal_channel == 3
    pd.testing.assert_series_equal(saved.iloc[1], second)


def test_new_mode_rejects_duplicate_without_overwriting_existing_row(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.radio, "3S mode").set_value("New").run()
    widget(app.text_input, "Site ID").input("NA")
    widget(app.button, "Create row").click().run()
    assert not app.exception
    assert any("duplicate recording rows" in error.value for error in app.error)
    assert widget(app.radio, "3S mode").value == "New"
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_first_row_opens_and_later_creation_resets_to_new_defaults(block):
    block = replace(block, path="Tank/Block-260616-131252", subject_id="001")
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    widget(app.text_input, "Subject ID").input("007")
    widget(app.date_input, "Session date").set_value(date(2026, 8, 23))
    widget(app.time_input, "Session time").set_value(time(17, 45, 59))
    widget(app.selectbox, "Session datetime precision").select("month")
    for number, site in enumerate(("left", "right", "third"), start=1):
        widget(app.text_input, "Site ID").input(site)
        widget(app.button, "Create row").click().run()
        assert not app.exception
        assert not app.error
        if number == 1:
            assert widget(app.radio, "3S mode").value == "Edit Existing"
            assert (
                widget(app.selectbox, "Recording row").value
                == app.session_state["assignments"].iloc[0].row_id
            )
            widget(app.radio, "3S mode").set_value("New").run()
        assert widget(app.radio, "3S mode").value == "New"
        assert widget(app.selectbox, "Recording row").value is None
        assert widget(app.text_input, "Subject ID").value == "007"
        assert widget(app.text_input, "Site ID").value == ""
        assert widget(app.date_input, "Session date").value == date(2026, 8, 1)
        assert widget(app.time_input, "Session time").value == time(0)
        assert widget(app.selectbox, "Session datetime precision").value == "month"
        assert widget(app.expander, "Subject-Site-Session (3S)").proto.expanded
        assert len(app.session_state["assignments"]) == number
        assert app.session_state["assignments"].row_id.nunique() == number
        assert app.session_state["assignments"].iloc[-1].site_id == site
    saved = app.session_state["assignments"].copy()
    widget(app.text_input, "Subject ID").input("pending correction")
    widget(app.button, "Create row").click().run()
    assert app.error  # The reset Site ID is still required.
    assert widget(app.radio, "3S mode").value == "New"
    assert widget(app.text_input, "Subject ID").value == "pending correction"
    pd.testing.assert_frame_equal(app.session_state["assignments"], saved)


def test_edit_mode_rejects_collision_with_another_site(block, table):
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.selectbox, "Recording row").select(table.iloc[1].row_id).run()
    widget(app.text_input, "Site ID").input("NA")
    widget(app.button, "Update 3S").click().run()
    assert not app.exception
    assert any("duplicate recording rows" in error.value for error in app.error)
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_edit_mode_with_no_rows_can_return_to_new(block):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    widget(app.radio, "3S mode").set_value("Edit Existing").run()
    assert not app.exception
    assert any("No saved rows" in info.value for info in app.info)
    assert not any(button.label == "Create row" for button in app.button)
    widget(app.radio, "3S mode").set_value("New").run()
    assert widget(app.button, "Create row")


def test_multisite_csv_restore_opens_imported_row_in_edit_mode(
    block, table, monkeypatch
):
    table = create_row(table, block, "001", "right", datetime(2026, 5, 1, 9, 30))
    content = export_csv(table, {block.path: block})
    uploader = st.file_uploader

    def upload_csv(*args, **kwargs):
        if kwargs.get("key") == "restore_csv":
            return SimpleNamespace(getvalue=lambda: content)
        return uploader(*args, **kwargs)

    monkeypatch.setattr(st, "file_uploader", upload_csv)
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.run()
    assert widget(app.radio, "3S mode").value == "New"
    widget(app.button, "Import assignments").click().run()
    assert not app.exception
    assert widget(app.radio, "3S mode").value == "Edit Existing"
    assert widget(app.selectbox, "Recording row").value == table.iloc[1].row_id
    assert widget(app.text_input, "Site ID").value == "right"
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)


def test_signal_sections_follow_selection_order_and_toggle_isosbestic(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    signal_stores = [
        element.label for element in app.selectbox if "signal store" in element.label
    ]
    assert signal_stores == [
        "Experimental signal store",
        "Isosbestic signal store (optional)",
        "Experimental raw signal store",
        "Experimental modulating signal store",
    ]
    sections = [
        element.label
        for element in app.expander
        if element.label in ("Raw signals", "Modulating signals", "Timebases")
    ]
    assert sections == ["Raw signals", "Modulating signals", "Timebases"]
    for title in ("Raw signals", "Modulating signals"):
        section = widget(app.expander, title)
        assert not section.proto.expanded
        assert len(section.selectbox) == 1

    widget(app.selectbox, "Isosbestic signal store (optional)").select("_405A").run()
    for title, label in (
        ("Raw signals", "raw"),
        ("Modulating signals", "modulating"),
    ):
        assert [element.label for element in widget(app.expander, title).selectbox] == [
            f"Experimental {label} signal store",
            f"Isosbestic {label} signal store",
        ]
    assert pd.isna(app.session_state["assignments"].iloc[0].isosbestic_signal_store)

    widget(app.selectbox, "Isosbestic signal store (optional)").select(None).run()
    app.run()
    assert not app.exception
    assert not any(
        element.label
        in ("Isosbestic raw signal store", "Isosbestic modulating signal store")
        for element in app.selectbox
    )


@pytest.mark.parametrize("save_before_hiding", [False, True])
def test_hidden_isosbestic_roles_retain_edits_and_save_independently(
    block, table, save_before_hiding
):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, "Isosbestic signal store (optional)").select("_405A").run()
    for label in ("Isosbestic raw signal", "Isosbestic modulating signal"):
        widget(app.selectbox, f"{label} store").select("_465A").run()
        widget(app.selectbox, f"{label} channel").select(3).run()
    if save_before_hiding:
        widget(app.button, "Save assignments").click().run()
    widget(app.selectbox, "Isosbestic signal store (optional)").select(None).run()
    app.run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    saved = app.session_state["assignments"].iloc[0]
    assert pd.isna(saved.isosbestic_signal_store)
    assert saved.isosbestic_raw_signal_store == "_465A"
    assert saved.isosbestic_raw_signal_channel == 3
    assert saved.isosbestic_modulating_signal_store == "_465A"
    assert saved.isosbestic_modulating_signal_channel == 3

    widget(app.selectbox, "Isosbestic signal store (optional)").select("_405A").run()
    for label in ("Isosbestic raw signal", "Isosbestic modulating signal"):
        assert widget(app.selectbox, f"{label} store").value == "_465A"
        assert widget(app.selectbox, f"{label} channel").value == 3


def test_existing_independent_isosbestic_roles_survive_group_creation(block, table):
    values = {
        "experimental_signal_store": "_465A",
        "experimental_signal_channel": 3,
        "isosbestic_raw_signal_store": "_465A",
        "isosbestic_raw_signal_channel": 1,
        "isosbestic_modulating_signal_store": "_405A",
        "isosbestic_modulating_signal_channel": 1,
    }
    table = update_assignments(table, table.iloc[0].row_id, values)
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.text_input, "New group name").input("Independent controls")
    widget(app.button, "Add Group").click().run()
    assert not app.exception
    group = app.session_state["assignment_groups"]["Independent controls"]
    assert group["isosbestic_signal_store"] is None
    for field, value in values.items():
        assert group[field] == value
    widget(app.selectbox, "Isosbestic signal store (optional)").select("_405A").run()
    assert widget(app.selectbox, "Isosbestic raw signal store").value == "_465A"
    assert widget(app.selectbox, "Isosbestic modulating signal store").value == "_405A"


@pytest.mark.parametrize("sole_channel", [1, 7])
@pytest.mark.parametrize(
    ("role", "label"),
    [
        ("experimental_signal", "Experimental signal"),
        ("isosbestic_signal", "Isosbestic signal"),
    ],
)
def test_single_signal_channel_is_automatic_and_multi_channel_stays_selectable(
    block, table, sole_channel, role, label
):
    store_label = f"{label} store" + (
        " (optional)" if role == "isosbestic_signal" else ""
    )
    block = replace(
        block,
        stores=tuple(
            replace(store, channels=(sole_channel,)) if store.name == "_405A" else store
            for store in block.stores
        ),
    )
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, store_label).select("_465A").run()
    widget(app.selectbox, f"{label} channel").select(3).run()
    widget(app.selectbox, store_label).select("_405A").run()
    assert not any(
        element.label == f"{label} channel"
        for element in (*app.selectbox, *app.number_input)
    )
    widget(app.selectbox, "Experimental raw signal store").select("_405A").run()
    assert (
        widget(app.selectbox, "Experimental raw signal channel").value == sole_channel
    )
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    assert app.session_state["assignments"].iloc[0][f"{role}_channel"] == sole_channel
    assert not any(element.label == f"{label} channel" for element in app.selectbox)
    widget(app.selectbox, store_label).select("_465A").run()
    widget(app.selectbox, f"{label} channel").select(3).run()
    widget(app.button, "Save assignments").click().run()
    assert app.session_state["assignments"].iloc[0][f"{role}_channel"] == 3


@pytest.mark.parametrize(
    ("role", "label"),
    [
        ("experimental_signal", "Experimental signal"),
        ("isosbestic_signal", "Isosbestic signal"),
    ],
)
def test_signal_channel_remains_manual_when_channel_metadata_is_unknown(
    block, table, role, label
):
    store_label = f"{label} store" + (
        " (optional)" if role == "isosbestic_signal" else ""
    )
    block = replace(
        block,
        stores=tuple(
            replace(store, channels=()) if store.name == "_405A" else store
            for store in block.stores
        ),
    )
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    app.run()
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    widget(app.selectbox, store_label).select("_405A").run()
    widget(app.number_input, f"{label} channel").set_value(5).run()
    widget(app.button, "Save assignments").click().run()
    assert not app.exception
    assert app.session_state["assignments"].iloc[0][f"{role}_channel"] == 5
