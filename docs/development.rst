Development and documentation
=============================

Project layout
--------------

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Path
     - Responsibility
   * - ``app.py``
     - Thin Streamlit entry point.
   * - ``.streamlit/config.toml``
     - Project settings, including the per-file upload size limit.
   * - ``src/fibo_table/ui.py``
     - The single-page UI, widget state, and assignment editing.
   * - ``src/fibo_table/metadata_upload_filter.html``
     - Browser filtering before tank upload, including directory drops and
       relative paths. Scoped to the tank uploader; CSV restores are independent.
   * - ``src/fibo_table/summary.py``
     - Read-only Status, signal, data stream, raw, modulation, and timebase views.
   * - ``src/fibo_table/stores.py``
     - Listing parsing, block discovery, optional TDT header enrichment, and
       targeted epoc read checks and stream type/channel verification.
   * - ``src/fibo_table/epocs.py``
     - Read-only epoc event tables from uploaded index metadata, with explicit
       statuses for missing, non-finite, and open-ended edges.
   * - ``src/fibo_table/assignments.py``
     - DataFrame schema, row updates, validation, and CSV I/O.
   * - ``src/fibo_table/timebases.py``
     - Multiple labeled references, scalar JSON persistence, legacy conversion,
       and metadata validation for each reference.
   * - ``src/fibo_table/data_streams.py``
     - Labeled data input collections, scalar JSON persistence, and per-block
       store/channel validation without waveform interpretation.
   * - ``src/fibo_table/groups.py``
     - Linked role templates, compatibility-checked batch updates, and CSV merging.
   * - ``src/fibo_table/group_ui.py``
     - Group controls within Streams and Epocs (S&E); batch membership and role-widget refresh.
   * - ``src/fibo_table/batch.py``
     - Batch recording draft defaults, reconciliation, and subject/site expansion.
   * - ``src/fibo_table/batch_ui.py``
     - Editable Batch review and approval; uses validated group operations in
       ``groups.py`` to commit recordings to the assignment DataFrame.
   * - ``src/fibo_table/session.py``
     - Synapse directory datetime parsing and session precision handling.
   * - ``tests/``
     - Synthetic parser/SDK fixtures and Streamlit interaction tests.
   * - ``docs/``
     - Sphinx configuration, guides, and generated API reference directives.

Run checks
----------

From the repository root:

.. code-block:: console

   uv sync --group docs
   uv run pytest
   uv run ruff check .
   uv run ruff format --check .
   uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
   uv run --group docs sphinx-build -W --keep-going -b doctest docs docs/_build/doctest

The application tests use synthetic data and need no experimental recordings or
acquisition hardware. For documentation-only changes, build the documentation
and run the executable documentation examples; application tests are needed
when application behavior changes.

The tank uploader uses static JavaScript through ``st.html`` (Streamlit 1.52 or
newer) to select exact listing filenames and optional header extensions before
Streamlit processes files. Its extension filter also excludes waveforms if the
browser script fails. Keep the browser predicate aligned with
``stores.is_discovery_file``. Browser checks should cover directory selection and
drops, mixed filename case, nested blocks, unrelated text and large waveforms,
adding directories after reruns, visible metadata size errors, and CSV restores.
Check actual files submitted for upload, rather than relying only on the
server's metadata parsing tests.

Run the opt-in browser checks with synthetic files (the checks start their own
Streamlit server):

.. code-block:: console

   uv run playwright install chromium
   uv run pytest tests/browser_uploads.py

Alternatively, set ``FIBO_TABLE_BROWSER_EXECUTABLE`` to an installed Chrome or
Chromium executable. These tests check the actual submitted files, directory
selection and nested drops, adding tanks, metadata size errors, CSV uploads,
assigning multiple data inputs, confirming 3S row removal, and approving
prefilled batch assignments through the browser.

Maintain the documentation
--------------------------

Write documentation in reStructuredText under ``docs/``. Add new pages to the
``index.rst`` table of contents, use Sphinx cross-references for local pages and
Python objects, and keep usage examples aligned with the app and CSV schema.
Update the user guide and data model when roles, validation, imports, exports,
or timebase behavior change. Keep the README's quick start and documentation
build command current.

Sphinx and its theme dependencies live in the ``docs`` dependency group. Manage
additional documentation packages with ``uv add --group docs PACKAGE`` and
commit the updated ``pyproject.toml`` and ``uv.lock``. The Alabaster theme is
included with Sphinx. Build output under ``docs/_build/`` is ignored by Git;
commit documentation sources rather than generated HTML.

API pages use ``sphinx.ext.autodoc`` to import the installed domain modules and
read their actual signatures and docstrings. Keep those docstrings accurate.
Do not autodocument ``app.py`` or call the Streamlit entry point while building
docs. The build uses the editable package installed by uv and does not mock its
runtime dependencies. The project version is read from package metadata.

Treat Sphinx warnings as build failures using ``-W --keep-going``. The ``doctest``
builder checks executable examples, while ``viewcode`` adds source links to the
Python API reference. These are built-in Sphinx extensions; no hosted service is
required to build or view the site.

Executable domain example
-------------------------

The domain API can discover a listing and configure a row without running
Streamlit. This example uses synthetic metadata:

.. doctest::

   >>> from datetime import datetime
   >>> from fibo_table.stores import discover_blocks
   >>> from fibo_table.assignments import (
   ...     create_row, empty_table, export_csv, read_csv, update_assignments, validate,
   ... )
   >>> listing = (
   ...     b"Subject : 001\n"
   ...     b"Object ID : Wave1 - Stream Data Storage\n"
   ...     b" Store ID : Wav1\n Channels : 1\n"
   ... )
   >>> blocks, errors = discover_blocks([("DemoTank/Block-001/StoresListing.txt", listing)])
   >>> errors
   []
   >>> block = blocks[0]
   >>> block.subject_id
   '001'
   >>> table = create_row(empty_table(), block, block.subject_id, "NA", datetime(2026, 1, 12, 9, 30))
   >>> table.iloc[0].session_datetime_precision
   'minute'
   >>> validate(table.iloc[0].to_dict(), block)[0]
   ['Choose an experimental signal.']
   >>> row_id = table.iloc[0]["row_id"]
   >>> table = update_assignments(table, row_id, {
   ...     "experimental_signal_store": "Wav1",
   ...     "experimental_signal_channel": 1,
   ... })
   >>> validate(table.iloc[0].to_dict(), block)
   ([], [])
   >>> restored = read_csv(export_csv(table, {block.path: block}))
   >>> restored.equals(table)
   True

Multiple sites in one block
---------------------------

Rows share discovered block metadata while retaining independent identifiers
and role assignments. Metadata corrections target a stable row ID:

.. doctest::

   >>> multi = create_row(table, block, "001", "right", datetime(2026, 1, 12, 9, 30))
   >>> multi.block_path.tolist()
   ['DemoTank/Block-001', 'DemoTank/Block-001']
   >>> multi.row_id.nunique()
   2
   >>> corrected = update_assignments(multi, multi.iloc[1].row_id, {"site_id": "right-corrected"})
   >>> corrected.site_id.tolist()
   ['NA', 'right-corrected']
   >>> read_csv(export_csv(multi, {block.path: block})).equals(multi)
   True

Removing a recording row
-------------------------

Removal targets a stable row ID, retaining other sites in the same block:

.. doctest::

   >>> from fibo_table.assignments import remove_row
   >>> remaining = remove_row(multi, multi.iloc[0].row_id)
   >>> remaining.site_id.tolist()
   ['right']
   >>> remaining.row_id.tolist() == [multi.iloc[1].row_id]
   True
   >>> len(multi)
   2

Session datetime parsing
------------------------

Directory parsing and precision handling can also be used independently:

.. doctest::

   >>> from fibo_table.session import parse_synapse_datetime
   >>> detected = parse_synapse_datetime("Tank/Subject-260616-131252")
   >>> detected.isoformat()
   '2026-06-16T13:12:52'
   >>> parse_synapse_datetime("Tank/Subject-260616-131252", "minute").isoformat()
   '2026-06-16T13:12:00'
   >>> parse_synapse_datetime("Tank/Subject-260230-131252") is None
   True

Linked role templates
---------------------

Build groups from configured rows and apply them while retaining recording
metadata:

.. doctest::

   >>> from dataclasses import replace
   >>> from fibo_table.groups import create_assignment_group, apply_assignment_group
   >>> from fibo_table.assignments import group_definitions
   >>> grouped, presets = create_assignment_group(table, {}, "Rig A", row_id, {block.path: block})
   >>> grouped.iloc[0].assignment_group
   'Rig A'
   >>> second_block = replace(block, path="DemoTank/Block-002")
   >>> batch = create_row(grouped, second_block, "002", "site-B", datetime(2026, 1, 13, 9, 30))
   >>> batch, failures = apply_assignment_group(
   ...     batch, "Rig A", presets["Rig A"], [batch.iloc[-1].row_id],
   ...     {block.path: block, second_block.path: second_block},
   ... )
   >>> failures
   {}
   >>> batch.assignment_group.tolist()
   ['Rig A', 'Rig A']
   >>> batch.subject_id.tolist()
   ['001', '002']
   >>> restored_groups = group_definitions(read_csv(export_csv(batch, {block.path: block, second_block.path: second_block})))
   >>> restored_groups == presets
   True

Deleting a group keeps its members' saved assignments as independent rows:

.. doctest::

   >>> from fibo_table.groups import delete_assignment_group
   >>> independent, remaining_presets = delete_assignment_group(batch, presets, "Rig A")
   >>> bool(independent.assignment_group.isna().all())
   True
   >>> independent.drop(columns="assignment_group").equals(batch.drop(columns="assignment_group"))
   True
   >>> remaining_presets
   {}

Labeled data inputs
-------------------

Data inputs preserve multiple independent stream/channel references without
assuming a binary waveform or optogenetic encoding:

.. doctest::

   >>> from fibo_table.data_streams import data_stream_assignments, data_stream_references
   >>> from fibo_table.stores import Block, Store
   >>> inputs_block = Block(block.path, (*block.stores, Store(
   ...     "Inp_", "streams", channels=(3, 7),
   ... )), "data-example")
   >>> inputs = [
   ...     {"label": "opto_left", "store": "Inp_", "channel": 3},
   ...     {"label": "force", "store": "Inp_", "channel": 7},
   ... ]
   >>> with_inputs = update_assignments(table, row_id, data_stream_assignments(inputs))
   >>> data_stream_references(with_inputs.iloc[0].to_dict()) == inputs
   True
   >>> validate(with_inputs.iloc[0].to_dict(), inputs_block)
   ([], [])
   >>> read_csv(export_csv(with_inputs, {block.path: inputs_block})).equals(with_inputs)
   True
   >>> from fibo_table.summary import summary_frame
   >>> summary_frame(with_inputs, {block.path: inputs_block}, "Data Stream").Label.tolist()
   ['opto_left', 'force']

Multiple timebase references
----------------------------

Store the complete reference list in the assignment row. Each label has its own
event and edge, including multiple references to the same store:

.. doctest::

   >>> from fibo_table.stores import Block, Store
   >>> from fibo_table.timebases import reference_assignments, timebase_references
   >>> clocks = Block(block.path, (*block.stores, Store(
   ...     "Cam1", "epocs", onsets=(2.0, 7.0), offsets=(4.0, 9.0),
   ... )), "synthetic-clocks")
   >>> references = [
   ...     {"type": "epoc", "store": "Cam1", "label": "video", "edge": "onset", "event": 1},
   ...     {"type": "epoc", "store": "Cam1", "label": "trial", "edge": "offset", "event": 2},
   ... ]
   >>> timed = update_assignments(table, row_id, reference_assignments(references))
   >>> validate(timed.iloc[0].to_dict(), clocks)
   ([], [])
   >>> timebase_references(timed.iloc[0].to_dict()) == references
   True
   >>> read_csv(export_csv(timed, {clocks.path: clocks})).equals(timed)
   True

Inspect those same epoc intervals without waveform data or assignment changes:

.. doctest::

   >>> from fibo_table.epocs import epoc_event_frame
   >>> events = epoc_event_frame(clocks.store("Cam1"))
   >>> events.Event.tolist()
   [1, 2]
   >>> events["Onset (s)"].tolist()
   [2.0, 7.0]
   >>> events["Offset (s)"].tolist()
   [4.0, 9.0]
