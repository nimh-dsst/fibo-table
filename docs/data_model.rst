Data model and roles
====================

Recording and source identity
-----------------------------

A TDT tank contains recording blocks. A block contains named stores that may
record different event types at different rates. ``streams`` hold continuous
samples; ``epocs`` hold event values and timestamps. ``snips`` and ``scalars``
can be recognized during discovery but are outside the current assignment roles.

The central model is a pandas DataFrame. Each row represents one subject/site/
session within a block, with a stable ``row_id`` and one experimental stream/channel.
Multiple rows may share a block; their roles remain independent unless grouped.
Sample arrays and SDK
objects stay outside the table. The separate :class:`~fibo_table.stores.Block`
and :class:`~fibo_table.stores.Store` objects describe discovered sources.
A block's optional ``subject_id`` holds the listing's detected subject default;
the assignment table retains the subject value the user saves.

Role definitions
----------------

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Role identifier
     - Required
     - Meaning
   * - ``experimental_signal``
     - Yes
     - Demodulated experimental photometry stream/channel.
   * - ``timebase_epoc``
     - No
     - TTL epoc reference event with a text label and selected edge.
   * - ``timebase_stream``
     - No
     - Binary stream/channel with a text label, reference edge, and trimming mode.
   * - ``isosbestic_signal``
     - No
     - Demodulated isosbestic control stream/channel.
   * - ``experimental_raw_signal``
     - No
     - Experimental signal before demodulation.
   * - ``experimental_modulating_signal``
     - No
     - Experimental modulation signal.
   * - ``isosbestic_raw_signal``
     - No
     - Isosbestic signal before demodulation.
   * - ``isosbestic_modulating_signal``
     - No
     - Isosbestic modulation signal.
   * - ``data_streams``
     - No
     - Multiple labeled auxiliary stream/channel inputs, such as optogenetic signals.

No optional role depends on another optional role being assigned. Each stream
reference preserves the exact store name, including case and underscores, and
a specific TDT channel number. Channel 0 is not a valid role assignment.
Timebase roles can have multiple labeled references of either type in one row;
each reference keeps independent source, event, edge, and trimming settings.
Data streams form a separate optional collection. Each has a distinct label,
an exact stream store name, and a positive TDT channel identifier. Labels are
unique within this collection, ignoring case and surrounding whitespace;
timebase labels remain independent. No analog threshold, binary encoding,
photometry role, or optogenetic pulse interpretation is inferred.

DataFrame and CSV fields
------------------------

:data:`fibo_table.assignments.SCHEMA` defines the stored columns and pandas
nullable dtypes. Text fields use ``string`` and channel/event fields use
``Int64``. Unassigned cells use missing values in memory and empty fields in CSV.

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Field or pattern
     - Contents
   * - ``row_id``
     - Stable UUID assigned when a row is created.
   * - ``tank_path``, ``block_path``
     - Relative provenance from the directory upload. Multiple rows can share
       ``block_path`` and use the same discovered metadata.
   * - ``subject_id``, ``site_id``
     - Editable text identifiers. Subject ID defaults from the block's listing;
       Batch can default site ID from the sole saved site. Saved values take
       precedence over detection.
   * - ``session_datetime``
     - ISO-formatted session date/time, including seconds, without automatic
       timezone conversion. Components smaller than the selected precision are
       cleared when recording details are saved.
   * - ``session_datetime_precision``
     - ``second`` (full precision), ``minute`` (new-recording default), ``hour``, ``day``,
       ``month``, or ``year``. Day uses midnight; month/year also use the first
       day of the period.
   * - ``assignment_group``
     - Optional name of the linked role template. Subject/site and session
       metadata remain specific to each row.
   * - ``timebase_references``
     - JSON list of all labeled timebase references. Each object has ``type``
       (``epoc`` or ``stream``), ``store``, ``label``, ``edge``, and one-based
       ``event``. Stream objects also have ``channel`` and ``trim``. Only scalar
       configuration values are stored; absent settings use JSON ``null``.
   * - ``data_streams``
     - JSON list of labeled data inputs. Each object has ``label`` and ``store``
       strings and an integer ``channel``. Only scalar configuration values are
       allowed; incomplete draft settings may be JSON ``null``. Labels are
       trimmed; store names preserve exact spelling and case.
   * - ``<stream_role>_store``, ``<stream_role>_channel``
     - Store and channel for a signal role or ``timebase_stream``.
   * - ``timebase_epoc_store``
     - Epoc store identifier. It has no stream channel field.
   * - ``<timebase_role>_label``
     - Nonempty user-entered label. All reference labels must differ;
       comparison ignores case and surrounding whitespace.
   * - ``<timebase_role>_edge``
     - ``onset`` or ``offset``.
   * - ``<timebase_role>_event``
     - One-based reference event number, defaulting to 1 in the UI.
   * - ``timebase_stream_trim``
     - ``align_only`` or ``high_only``.

Here ``<stream_role>`` is one of the six signal roles or ``timebase_stream``;
``<timebase_role>`` is ``timebase_epoc`` or ``timebase_stream``.

The complete collection is authoritative when ``timebase_references`` is
populated. Its explicit value ``[]`` means no references. The original
``timebase_epoc_*`` and ``timebase_stream_*`` fields mirror the first reference
of each type for compatibility; they cannot represent additional references.
Updating those scalar fields through the domain API changes only the first
reference of that type. Summary's **Timebases** view shows each reference in
a separate row, and the Timebases editor in **Streams and Epocs (S&E)** lists
every reference.

Earlier CSVs and session tables may omit ``timebase_references``. A missing or
empty collection cell reads the original scalar timebase fields, retaining
their sources and settings. Saving from the UI writes the complete collection
and synchronizes the compatibility fields. CSV import rejects malformed
collection structures and collections that contradict their scalar mirrors.
An incomplete configuration can remain a draft; each reference is checked
against its own block when validating rows or applying groups. Groups include
the complete reference collection, including an empty list when unassigned.

The ``data_streams`` collection stores every auxiliary input in list order.
Missing values and the explicit JSON value ``[]`` both mean no assigned inputs.
Earlier CSVs and session tables without the column default to no inputs. UI
saves write the full list, and Summary's **Data Stream** view expands it to
one row per input, retaining recordings without inputs with blank fields.
CSV import rejects malformed JSON, unknown fields, nonscalar values, and
noninteger channel representations. Drafts with incomplete settings remain
available for correction; validation checks each assigned source and channel
against its own block. Groups include the complete list, including empty lists,
and reject conflicting lists among linked members on CSV restore.

Exports add two derived fields:

``assignment_status``
   ``draft`` if required configuration is incomplete or invalid, otherwise
   ``configured``. A row whose source block has not been uploaded is a draft.

``verification_notes``
   Configuration errors and recording checks still pending, separated by
   semicolons. The export includes drafts rather than dropping them.

CSV import requires all schema columns, restores their dtypes, and preserves
text IDs such as ``001`` and ``NA``. Status and notes are recalculated from the
current source metadata rather than trusted from the imported file.
Row IDs are unique, as are combinations of ``block_path``, ``subject_id``,
``site_id``, and the saved ``session_datetime``. Creation, metadata corrections,
and CSV imports enforce these constraints. Precision truncation occurs before
duplicate checks; the precision label alone does not distinguish rows. Imported
ISO datetimes are normalized to include seconds without timezone conversion.

``remove_row`` removes exactly one row by its stable ``row_id`` and preserves
every surviving row's values and dtypes, even when several rows share a block.
Only the positional index and displayed row numbers are reset. Removing a row
does not modify recordings, discovered block metadata, other group members, or
session group definitions. UI removal requires **Remove row** mode and a
row-specific confirmation button in 3S. New exports contain the remaining rows.

The group column may be omitted in older CSVs and defaults to unassigned. Groups
are reconstructed from member rows; members with the same name must have the
same role fields. Within a CSV, names must use consistent capitalization. When
merging imports, equivalent names are normalized to an existing group's spelling
only when their role settings match. Conflicting definitions reject the import.
Empty groups have no rows to serialize and are not included in CSV exports.
Deleting a preset unlinks every member by clearing ``assignment_group`` while
retaining all rows, identifiers, and saved role settings. The deleted definition
is removed from session state. Deletion requires no source metadata and applies
equally to linked and unused groups; other groups are preserved. New exports no
longer contain that group's membership, although an older CSV can restore it.
See :ref:`assignment-groups` for membership and update behavior.

For compatibility, CSVs from earlier versions may omit
``session_datetime_precision``; those rows default to ``second``. If present,
the precision must be valid and the timestamp must agree with it. New recordings
default to ``minute``, while existing saved precision values are preserved. Dates are
always serialized with seconds, while the separate precision field distinguishes
a coarse session date from an exact midnight recording time. See
:ref:`session-datetime` for automatic directory parsing and examples.

Batch draft state
-----------------

Batch maintains a separate review DataFrame containing recording identity,
group choice, and an ``include`` checkbox. New drafts receive stable row IDs;
saved recordings keep their existing IDs. The assignment DataFrame remains
authoritative. Only **Approve batch** commits checked, valid rows and their
group configurations. No new CSV columns are introduced.

Approval normalizes session precision before checking recording uniqueness.
Each row is validated independently; failed rows preserve their saved values,
roles, and membership, while successful rows are committed and unchecked in
the review table. Repeated approval targets existing rows by ID. Saved group
memberships always override batch values by row ID, including null memberships.
Approval retains saved rows' existing role settings and memberships. New rows'
full data input and timebase collections are copied from the selected group. Group
definitions remain unchanged by approval.

Pending drafts and row expansion are session-only. They are not included in
Summary or assignment CSVs. Saved recording changes refresh batch cells that
have no pending edit; group membership always follows Summary even when a batch
edit conflicts. New rows retain their pending group choices. Removed saved rows
disappear from the review table, and
new metadata adds blocks without duplicating existing drafts. If a block has
no saved or pending rows, it receives one fresh proposal. These proposals never
create saved recordings automatically. See :ref:`batch-automation`.

Timebase contract
-----------------

Each labeled timebase keeps its own reference:

.. code-block:: text

   aligned_time[label] = block_time - reference_time[label]

Selecting another reference event does not create another recording row.
``align_only`` keeps all samples, and ``high_only`` describes retaining all high
intervals with their original temporal gaps. An epoc reference does not change
the stream mask's block-time intervals. These are saved configuration semantics;
waveform transformation is not implemented by this app.

Validation boundaries
---------------------

:func:`~fibo_table.assignments.validate` returns separate lists of configuration
errors and pending recording checks. Known store types, channels, and epoc
timestamps are validated. Unavailable channel/event metadata remains pending.
Checking a binary stream's values and transitions needs waveform data and is
always pending in this metadata-only app.

The source catalog distinguishes unknown metadata from observed metadata:
``Store.recorded`` is ``None`` without header confirmation, ``True`` when a store
is found, and ``False`` when absent from successfully read headers. This flag
describes index presence rather than waveform availability. An empty
channel tuple means channel identifiers are unknown. Epoc timestamp fields are
``None`` when unavailable; known timestamps may contain non-finite offsets,
which cannot be used as reference times.

``Store.stream_verified`` separately records the SDK's stream-type check:
``True`` means the SDK returned that exact store as a stream, ``False`` means
it identified a conflicting event type, and ``None`` means unconfirmed.
``stream_read_error`` retains the reason for a pending or failed check.
``Store.available`` keeps labeled streams selectable unless their SDK type is
known to conflict, including streams previously marked absent from an index.
This accounts for streams saved only in SEV files, which are outside metadata
uploads. Other store types retain the index-presence rule. Selectors, signal
validation, labeled data inputs, timebases, and groups use the same availability
rule; inconclusive stream checks become pending validation and CSV notes.
Successful checks update discovered channels and rate without loading samples.

Confirming an unknown store as an epoc performs a targeted index read.
``Store.epoc_checked`` records that attempt, and ``Store.epoc_read_error``
retains any failure message. Successful reads populate the existing timestamp
fields, preserving empty arrays and unusable edges. Failed reads retain the
confirmed type and previous metadata. These checks and ``Block.metadata_files``
(the block's uploaded index/settings bytes) belong to session source metadata,
outside the assignment DataFrame and CSV. Results are reused on reruns and
refreshed when uploaded metadata changes; confirmation does not create rows or
alter role assignments.

TDT references
--------------

* `TDT data storage and event types <https://www.tdt.com/docs/sdk/offline-data-analysis/tdt-data-storage/>`_
* `Native store-listing example <https://www.tdt.com/docs/sdk/offline-data-analysis/data-conversion/>`_
* `Python offline tools <https://www.tdt.com/docs/sdk/offline-data-analysis/offline-data-python/>`_

The repository's ``SynapseAPIManual.pdf`` provides acquisition background. Its
page 5 mentions offline import; pages 50–52 show streams, binary validity
signals, and epoc interval extraction. It is a Synapse control API manual rather
than a complete reference for the offline reader.
