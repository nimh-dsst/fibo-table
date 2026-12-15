from datetime import datetime
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from fibo_table.assignments import create_row, empty_table, update_assignments

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def app_for(block, table):
    app = AppTest.from_file(APP)
    app.session_state["blocks"] = {block.path: block}
    app.session_state["assignments"] = table
    return app.run()


def existing_table(app):
    return next(
        element for element in app.dataframe if "Subject ID" in element.value.columns
    )


def test_controls_are_in_requested_order_and_existing_title_uses_folder(block, table):
    app = app_for(block, table)
    children = list(app.main.children.values())

    def position(label):
        return next(
            index
            for index, element in enumerate(children)
            if getattr(element, "label", None) == label
            or (element.type == "subheader" and element.value == label)
        )

    assert position("Recording row") == position("Recording block") + 1
    assert position("Recording row") < position("Discovered stores")
    assert position("Discovered stores") < position("Existing recordings in Block-001")
    assert position("Existing recordings in Block-001") < position(
        "Subject-Site-Session (3S)"
    )
    assert position("Subject-Site-Session (3S)") < position("Streams and Epocs (S&E)")
    assert position("Streams and Epocs (S&E)") < position("Summary")
    assert widget(app.button, "Update 3S")
    assert not app.exception


def test_empty_block_hides_row_selector_and_new_mode_can_open_a_saved_row(block, table):
    app = app_for(block, empty_table())
    assert not any(element.label == "Recording row" for element in app.selectbox)
    assert widget(app.expander, "Streams and Epocs (S&E)").proto.expanded
    assert any("Create a row in Subject-Site-Session" in e.value for e in app.info)
    assert not any(e.label == "Experimental signal store" for e in app.selectbox)
    assert widget(app.expander, "Subject-Site-Session (3S)").proto.expanded

    app = app_for(block, table)
    widget(app.radio, "3S mode").set_value("New").run()
    assert widget(app.selectbox, "Recording row").value is None
    assert widget(app.expander, "Streams and Epocs (S&E)")
    assert any("Choose a saved Recording row above" in e.value for e in app.info)
    assert not any(e.label == "Experimental signal store" for e in app.selectbox)
    assert not existing_table(app).proto.arrow_data.styler.styles
    widget(app.selectbox, "Recording row").select(table.iloc[0].row_id).run()
    assert widget(app.radio, "3S mode").value == "Edit Existing"
    assert widget(app.selectbox, "Experimental signal store")
    assert (
        "background-color: #dbeafe"
        in existing_table(app).proto.arrow_data.styler.styles
    )
    pd.testing.assert_frame_equal(app.session_state["assignments"], table)
    assert not app.exception


def test_summary_status_defaults_and_colors_follow_saved_assignments(block, table):
    table = update_assignments(
        table,
        table.iloc[0].row_id,
        {
            "experimental_signal_store": "_465A",
            "experimental_signal_channel": 3,
        },
    )
    table = create_row(table, block, "002", "right", datetime(2026, 5, 1))
    app = app_for(block, table)
    assert widget(app.radio, "Summary view").value == "Status"
    element = next(e for e in app.dataframe if "Status" in e.value.columns)
    assert element.value.columns.tolist() == [
        "Status",
        "Subject",
        "Site",
        "Session",
        "Group",
    ]
    assert element.value.Group.isna().all()
    assert element.value.Status.tolist() == ["Complete", "Draft"]
    assert "background-color: #fef3c7" in element.proto.arrow_data.styler.styles
    assert "background-color: #dcfce7" in element.proto.arrow_data.styler.styles
    widget(app.selectbox, "Experimental signal store").select("_405A").run()
    widget(app.button, "Save assignments").click().run()
    element = next(e for e in app.dataframe if "Status" in e.value.columns)
    assert element.value.Status.tolist() == ["Complete", "Complete"]
    assert "#fef3c7" not in element.proto.arrow_data.styler.styles
    assert not app.exception


def test_switching_summary_views_keeps_role_edits_and_all_recordings(block, table):
    app = app_for(block, table)
    widget(app.selectbox, "Experimental signal store").select("_465A").run()
    for view in (
        "Signals",
        "Data Stream",
        "Raw signals",
        "Modulating signals",
        "Timebases",
        "Status",
    ):
        widget(app.radio, "Summary view").set_value(view).run()
        assert widget(app.selectbox, "Experimental signal store").value == "_465A"
        display = next(e.value for e in app.dataframe if "Subject" in e.value.columns)
        assert len(display) == len(table)
        if view in ("Signals", "Raw signals", "Modulating signals"):
            assert display.columns.tolist() == [
                "Subject",
                "Site",
                "Session",
                "Experimental",
                "Isosbestic",
            ]
        pd.testing.assert_frame_equal(app.session_state["assignments"], table)
        assert not app.exception
