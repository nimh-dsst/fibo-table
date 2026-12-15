Python API reference
====================

The domain modules can be used independently of Streamlit. This reference is
generated from the installed package by Sphinx autodoc. See
:doc:`development` for a runnable end-to-end example.

Store discovery
---------------

``Store`` and ``Block`` are immutable metadata records. A store's ``channels``
contains TDT channel identifiers; epoc ``onsets`` and ``offsets`` contain
block-relative seconds when available. A block's ``fingerprint`` identifies its
uploaded metadata revision, while ``path`` identifies the shared source block.
Multiple assignment rows can reference that block.
Its optional ``subject_id`` supplies the editable default parsed from the listing.
``Block.metadata_files`` retains immutable filename/byte pairs for uploaded
TSQ/Tbk/TNT metadata, scoped to that block and fingerprint. ``read_epoc`` uses
those files to read one exact epoc with a targeted header-only SDK call.
``confirm_store_types`` applies choices to unknown stores and checks newly
declared streams and epocs independently. ``Store.epoc_checked`` records an
attempted read;
``epoc_read_error`` holds a failure message or is null after success.
``check_stream`` verifies one exact store's type, channels, and rate using
header-only SDK reads. ``check_streams`` rechecks a block's labeled streams.
``Store.stream_verified`` is true for an SDK stream, false for a known type
conflict, and null when unconfirmed; ``stream_read_error`` describes a pending
or failed check. ``Store.available`` allows unconfirmed streams to be selected,
including stores absent from the uploaded index that may use SEV files.

.. automodule:: fibo_table.stores
   :members: Store, Block, is_discovery_file, parse_listing, parse_subject_id, discover_blocks, enrich_headers, read_epoc, check_stream, check_streams, confirm_store_types, upload_path
   :undoc-members:

Epoc event inspection
---------------------

``epoc_event_frame`` presents discovered epoc timestamps without loading samples
or changing metadata. Event numbers are one-based, finite timestamps use
block-relative seconds, and each edge has an explicit availability status.
Missing and non-finite numeric cells remain null; positive infinite offsets
are marked open-ended. The table reflects SDK intervals, including next-onset
offsets for onset-only stores.

.. automodule:: fibo_table.epocs
   :members: epoc_event_frame

Session datetimes
-----------------

Directory parsing returns a local, timezone-naive datetime or ``None`` when no
valid suffix is available. Precision truncation preserves the supplied datetime's
timezone and clears smaller components. Raw parsing retains seconds by default;
new recordings use ``DEFAULT_DATETIME_PRECISION`` (``minute``). Saved precision
values are preserved; legacy tables without a precision column default to seconds.
See :ref:`session-datetime` for the
supported precision levels and directory precedence.

.. automodule:: fibo_table.session
   :members: DEFAULT_DATETIME_PRECISION, parse_synapse_datetime, truncate_datetime, format_session_datetime

Assignment tables
-----------------

``create_row`` and ``update_assignments`` return new DataFrames, preserving the
input table. ``validate`` returns ``(errors, pending_checks)``; an empty error
list does not imply waveform validation. ``export_csv`` adds current status and
notes, and ``read_csv`` restores the schema while preserving text identifiers.
``ensure_unique_recordings`` rejects duplicate row IDs and repeated block/
subject/site/session combinations. Rows at different sites can share a block.
``remove_row`` returns a copy without exactly one selected row ID, preserving
the remaining rows and nullable dtypes. It rejects missing or nonunique IDs;
the UI separately requires an explicit confirmation button before calling it.

.. automodule:: fibo_table.assignments
   :members: empty_table, create_row, update_assignments, remove_row, validate, ensure_unique_recordings, export_csv, read_csv, assignment_values, group_definitions

Summary views
-------------

``summary_frame`` projects the authoritative table into Status, Signals,
Data Stream, Raw signals, Modulating signals, or Timebases. It preserves block paths and
row IDs in the index and leaves the source table unchanged. Timebases keeps
every reference, including multiple references of the same type. Data Stream
keeps every labeled data input and shows blank fields for unassigned recordings.

.. automodule:: fibo_table.summary
   :members: summary_frame

Linked assignment groups
------------------------

Groups map unique names to complete role-setting dictionaries.
``create_assignment_group`` returns an updated table and group definitions.
``apply_assignment_group`` returns a table and errors keyed by skipped row IDs,
including separate failures for multiple sites in one block.
``update_assignment_group`` returns a table, definitions, and errors;
any member error preserves the entire previous group. Recording metadata is
excluded from these role dictionaries.
``delete_assignment_group`` returns an updated table and definitions, unlinking
every member while preserving its saved role settings. It also supports unused
groups and needs no source metadata. The UI requires confirmation separately.

.. automodule:: fibo_table.groups
   :members: create_assignment_group, apply_assignment_group, update_assignment_group, unlink_assignment_group, delete_assignment_group, merge_grouped_assignments, approve_batch_rows

Batch recording drafts
----------------------

``reconcile_batch_rows`` prepares an editable recording review table without
changing saved assignments. It retains stable IDs and pending edits while
adding new blocks and refreshing unchanged saved details. Saved memberships
always mirror the assignment table, including nulls. ``sync_saved_batch_groups``
applies this rule after editor changes while retaining new rows' group choices
and all other pending cells. ``expand_batch_rows``
adds a positive integer number of drafts per selected recording block, using
full block paths to distinguish blocks within and across tanks.
``approve_batch_rows`` in :mod:`fibo_table.groups` returns the saved table,
errors keyed by draft row ID, and approved row IDs. Each included row is saved
only after its recording identity and configuration pass validation. Saved rows
retain their current roles and membership regardless of a stale batch choice;
new rows receive their selected group's full configuration.

.. automodule:: fibo_table.batch
   :members: single_site, reconcile_batch_rows, expand_batch_rows, sync_saved_batch_groups

Timebase collections
--------------------

``timebase_references`` reads all references from a row, including legacy scalar
settings. ``reference_assignments`` produces the full collection and its
compatibility fields for ``update_assignments``. ``validate_references`` checks
every source and setting against block metadata without loading waveform data.

.. automodule:: fibo_table.timebases
   :members: timebase_references, reference_assignments, encode_references, validate_references

Data stream collections
-----------------------

``data_stream_references`` reads the complete input list, defaulting to no
inputs for earlier rows. ``data_stream_assignments`` prepares canonical JSON
settings for ``update_assignments`` or a group. ``validate_data_streams`` checks
labels, store types, and channels against the recording's own block without
loading or interpreting waveform samples.

.. automodule:: fibo_table.data_streams
   :members: data_stream_references, data_stream_assignments, encode_data_streams, validate_data_streams

Schema
------

.. autodata:: fibo_table.assignments.SCHEMA
   :no-value:

   Mapping of assignment column names to pandas nullable dtype names. See
   :doc:`data_model` for field meanings and CSV-only status columns.
