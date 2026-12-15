Using the app
=============

Discover recording blocks
-------------------------

Use **Choose TDT tank or block directories** to select a directory. Uploading
discovers blocks; it does not create assignment rows. Add further directories
using the same uploader, then choose a block from **Recording block**.

The compact upload summary shows each selected parent directory name once,
including when it contains many blocks or files. Completed file listings are
hidden; add-directory controls, active upload progress, and errors remain visible.

Complete tank directories may include ``.Tdx``, ``.tev``, ``.tin``, ``.sev``,
videos, or other files. You can select or drop the complete directory: the
browser uploads only ``StoresListing.txt`` and optional ``.tsq``, ``.Tbk``, and
``.tnt`` metadata, matching names without regard to case. Other files, including
unrelated ``.txt`` files, are skipped before transfer and do not produce file-type
or size-limit errors. Upload progress and genuine metadata upload errors remain
visible. ``StoresListing.txt`` alone is sufficient for discovery; the optional
headers supply additional checks without uploading waveforms. Keep the original
tank/block folder names and relative structure when preparing a metadata-only
copy or restoring saved assignments.

**Discovered stores** starts collapsed. Expand it to inspect each store's identifier, data type,
available channels, sampling rate, and source gizmo. The app parses the
``Object ID`` and ``Store ID`` records in each ``StoresListing.txt``. For example:

.. code-block:: text

   Object ID : Wave1 - Stream Data Storage
    Store ID : Wav1
      Format : Float-32
       Scale : Unity
        Rate : 24414.1 Hz

Some Synapse versions omit channel counts or do not clearly identify every
store's type. Unknown stores remain visible: select their data types and click
**Confirm store types** before assigning them to roles. Scientific roles are
always selected by the user; a name such as ``465A`` does not automatically
become the experimental signal.

Stores labeled **streams** appear in every stream selector, including
**Data stream store**, signal roles, and the binary-stream timebase. Confirming
an unknown store as a stream also asks TDT to verify its exact store type,
channel identifiers, and sampling rate. Use **Check stream metadata** in
**Discovered stores** to check existing stream labels or retry a check. This is
available without a selected recording row and retains pending role edits.

Successful checks report **confirmed by TDT index metadata** and supply known
channels to the assignment controls. If TDT identifies the store as an epoc,
snippet, or scalar, the app reports the conflict and excludes it from stream
selectors. Missing or unreadable indexes leave verification pending while the
stream remains selectable, with manual channels when necessary. An entry absent
from the uploaded TSQ is also pending: a stream saved only in SEV files cannot
be confirmed from the uploaded metadata. Pending verification appears in
validation notes and CSV exports. Header checks do not check waveform samples
or establish that a timebase stream is binary.

When you confirm a store as **epocs**, the app immediately checks whether that
exact store can be read from this block's uploaded ``.tsq`` index, supplemented
by optional ``.Tbk`` metadata. **Discovered stores** reports a successful read
and event count, an empty epoc, or the reason the read could not be completed.
Missing metadata prompts you to upload the matching index. A failed check keeps
your confirmed type and existing metadata, and does not change recording rows
or assignments. Other stores are checked independently.

Successful reads supply the event timestamps shown when you select that store
as a timebase epoc. Read results are retained for the current uploaded metadata
revision; selecting stores or events and normal reruns do not repeat the read.
Uploading revised metadata refreshes discovery and its checks. The targeted
read needs no TEV or SEV files and does not infer event edges from stored values.

If an uploaded block has a TSQ index, the app calls
``tdt.read_block(headers=1)`` to supplement the listing with recorded source
types, channel identifiers, and available epoc timestamps. Streams missing from
the index remain available with pending verification. Other listed store types
absent from successfully read headers are shown in the catalog but excluded
from role choices. A failed header read leaves the parsed listing available
with a message.

Inspect epoc onset and offset times
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

With a saved recording row selected, open **Streams and Epocs (S&E)** →
**Timebases**, choose **Epoc**, and select **Timebase epoc store**.
**Epoc event times** appears for that selected store. Clearing the store or
switching to **Stream** hides it. The read-only table shows each event's **Onset (s)** and
**Offset (s)** in seconds from block start, before any timebase alignment.
Event numbers start at 1, matching the reference-event selector in Timebases.
Inspection does not change assignments or select a timebase event.
If the store was manually confirmed as an epoc, its read-check result also
appears here.

Times come from the uploaded ``.tsq`` index, supplemented by optional ``.Tbk``
metadata. TEV and SEV waveform files are not required or loaded.
``StoresListing.txt`` alone supplies store discovery without event times;
upload the matching index to see them. An index with no timestamps for a store
shows a distinct empty-state message.

Each edge has a status: **Available**, **Not available**, **Non-finite**, or
**Open-ended** (positive infinite offset). Unusable edges have blank numeric
cells and cannot be time-zero references. Unequal onset/offset counts preserve
all events and identify the missing edge. No timestamp is invented to fill gaps.
These are SDK-reported intervals: for onset-only stores, the SDK can use the
next onset as an offset, which is not necessarily a separately recorded falling
edge. Source metadata is retained unchanged.

Create a recording row
----------------------

After choosing a **Recording block**, **Recording row** appears immediately
below it when saved rows exist, above **Discovered stores**. Choosing a saved
row opens it for editing. The row selector is hidden for blocks with no rows.
Options start with a row number (``1:``, ``2:``, and so on), matching the
**Row** column in the block's recordings table. Numbering starts at 1 for each
block; the subject, site, and session remain visible beside the number.

Expand **Subject-Site-Session (3S)**, choose **New**, then enter:

* **Subject ID**: prefilled from the block's ``StoresListing.txt`` when available;
  review or edit it before saving.
* **Site ID**: the recording site identifier.
* **Session date** and **Session time**: prefilled from the recording path when
  possible; review or edit them before saving.
* **Session datetime precision**: defaults to minutes for a new block;
  saved values are retained when editing or adding rows in that block.

The 3S section starts expanded and does not automatically collapse after a row
is created. You can collapse it manually.

Click **Create row**. Subject ID, site ID, and a session datetime are required.
IDs are text, preserving values such as ``001`` and ``NA``.

Subject detection recognizes ``Subject``, ``Subject ID``, and ``Subject Name``
key/value fields, ignoring differences in key capitalization, spaces, and
underscores. Both ``:`` and ``=`` separators are accepted. Missing or empty
subject metadata leaves the input blank. Conflicting values produce a message
and require manual entry while the block's stores remain available. Saved subject
IDs take precedence over the listing, including after CSV restore or reupload.

If groups have been created, **Use assignment group** applies the selected
group's saved roles automatically when the row is created. An incompatible group
produces an error and leaves the row uncreated so its settings can be corrected.

Each block can have multiple rows, such as separate recording sites for one
subject and session. A block/subject/site/session datetime combination must be
unique. Duplicate creation or an edit that would duplicate another row produces
an error and preserves the saved table. Datetime comparisons use the saved value
after precision truncation.

Use the **New** / **Edit Existing** / **Remove row** radio buttons inside 3S to
choose the operation:

* **New** creates a separate row only when **Create row** is clicked. For a block
  with saved rows, it reuses the latest row's subject, session datetime, and
  precision; Site ID starts blank. With no saved rows, subject and session values
  use the detected defaults described above. Group selection is optional.
* **Edit Existing** edits the **Recording row** chosen below **Recording block**.
  The selector shows subject, site, and session. Click **Update 3S** to save corrections.
  Its row ID, role assignments, and group membership are preserved, and other
  rows are unchanged. Without saved rows, switch back to **New**.
* **Remove row** shows the selected row's block, subject, site, and session for
  review, followed by **Confirm remove row**. No row is removed until that
  confirmation button is clicked. Select a different **Recording row** to
  change the target while staying in removal mode; switch to **New** or
  **Edit Existing** to leave removal mode without removing anything.

Confirmation removes exactly the selected row, including its saved roles, data
inputs, timebases, and group membership, from the assignment table. Other rows
sharing the block or group keep their IDs and assignments. Source recordings
and discovered block metadata are retained. A group whose last member is
removed remains available as a session preset and is absent from CSV exports
until it has members again.

After removal, 3S returns to **New**, clears the row selection, and resets the
creation form to its usual defaults. The remaining rows are renumbered in the
display without changing their IDs. Summary and new CSV downloads reflect the
remaining table; previously downloaded CSV files are unchanged. With no saved
rows in a block, removal mode shows a message and no confirmation button.

Above 3S, **Existing recordings in Block-001** lists every saved subject, site,
session datetime, and datetime precision for the selected block, including
draft rows. The heading uses only the block folder name (``Block-001`` in this
example). This read-only table updates after a row is created or its details
are saved. In **Edit Existing** or **Remove row**, the row selected by
**Recording row** is highlighted in blue with bold text. **New** mode leaves all saved rows
unhighlighted. A block without saved rows shows an empty-state message.

When a block has no saved rows, successful **Create row** selects the new row
automatically and switches to **Edit Existing**. Its 3S details and role
assignment controls are available immediately, including any group assignments
chosen at creation. This applies independently to each block, even when other
blocks already contain recordings.

Choose **New** to add another row. Later successful creations stay in **New**
and reset the form for another entry. Subject, session datetime, and precision
default to the block's latest saved row, with Site ID blank and no assignment
group selected. Select those saved **Recording rows** explicitly to edit or
assign them. The 3S section stays expanded. Failed creation retains the entered
values and mode so they can be corrected.
Changing a field alone never creates or updates rows. Save before switching
rows or modes. New rows are drafts until their experimental signal is assigned
and their configuration passes the available checks.

.. _session-datetime:

Automatic session datetime and precision
-------------------------------------------

Synapse directory names often end with ``-yymmdd-hhmmss``. For example,
``Subject-260616-131252`` fills the session inputs with **2026-06-16 13:12:52**.
The app checks the block name first, then its enclosing directories from nearest
to farthest. Two-digit years are interpreted as 2000–2099. If the nearest suffix
is invalid, or none exists, enter the date and time manually. A timestamp must
appear at the end of a directory name, and calendar dates and times must be valid.

Detection fills new recording rows. Saved session values take precedence over
directory timestamps, so manual corrections survive reruns and CSV restores.
The inputs remain editable, with no automatic timezone conversion.

Choose **Session datetime precision** before clicking **Create row** or
**Update 3S**. Precision is applied when those details are saved. Smaller
units are cleared without rounding, for both detected and manually entered
values.

Minutes is the default for new recordings, clearing seconds without rounding.
Choose seconds to retain full precision. Existing saved rows keep their chosen
precision, and New reuses the latest saved precision in that block when available.

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Precision
     - Saved value for ``-260616-131252``
   * - Seconds (full precision)
     - ``2026-06-16T13:12:52``
   * - Minutes (default)
     - ``2026-06-16T13:12:00``
   * - Hours
     - ``2026-06-16T13:00:00``
   * - Date only (day)
     - ``2026-06-16T00:00:00``
   * - Month
     - ``2026-06-01T00:00:00``
   * - Year
     - ``2026-01-01T00:00:00``

For day, month, and year precision, a manual date can be submitted with the time
left empty; midnight is used. The precision is saved with the row and exported
to CSV. Returning to a finer precision does not reconstruct previously cleared
components; edit the datetime inputs if needed.

Assign signals and epocs
------------------------

**Streams and Epocs (S&E)** stays visible throughout the workflow and starts
expanded. Before a directory is uploaded, it prompts you to choose one. After
discovery, create a row in 3S. The first saved row in each block opens its
assignment controls automatically. In **New** mode, including after creating
additional rows, the section explains how to select a saved row. Creating a row
always requires **Create row**; other saved rows are selected explicitly.

With a saved row selected, expand **Streams and Epocs (S&E)** to edit assignments.
Its **Subject ID**, **Site ID**, and **Session** metrics identify that saved row.
Session formatting follows its saved
precision, such as ``2026-06`` for month precision. The metrics follow the
selected recording row and update when recording details are saved. Changes
still in the 3S form do not change the assignment target until
**Update 3S** is clicked.

Choose the **Experimental signal store**. When it has exactly one known channel,
that channel (normally 1) is assigned automatically and the experimental channel
selector is hidden. For multiple channels, choose **Experimental signal channel**.
This role must
refer to a demodulated experimental fiber photometry signal. A store and a
channel are separate identifiers: each stream role records both.

**Isosbestic signal store (optional)** follows the experimental selection.
A store with exactly one known channel uses that channel automatically and hides
its channel selector. Leave the store unassigned to omit the role.

Expand **Raw signals** to assign the experimental raw signal, then
**Modulating signals** to assign the experimental modulation signal. Both
sections start collapsed. Their isosbestic selectors appear when an isosbestic
signal store is selected above, including before saving. Clearing that store
hides the isosbestic raw and modulation selectors while retaining their selections.
Optional roles remain independent; existing raw or modulation assignments do not
require a demodulated isosbestic signal.

Channel selectors use discovered channel identifiers when available. If channel
metadata is absent, enter the TDT channel number manually. Its availability
remains a pending recording check. Channel numbers start at 1; Python array
indices are a separate concern.

.. _data-streams:

Assign data streams
-------------------

Expand **Data streams** inside **Streams and Epocs (S&E)** to assign optional
auxiliary inputs. Multiple inputs can belong to the same recording. Each input
has a user-entered label, an exact stream store identifier, and a TDT channel.
For example, label separate optogenetic inputs ``opto_left`` and ``opto_right``;
other labels can describe a force sensor, temperature, or another input.

Enter **Data stream label**, choose **Data stream store** and **Data stream
channel**, then click **Add data stream**. Labels must be nonempty and distinct
within the data-stream list, ignoring case and surrounding whitespace. Sources
must be available continuous streams in the selected recording's block. An
unknown store type requires confirmation in **Discovered stores**. Unknown
channel metadata permits manual channel entry and remains a pending check.
When the selected store has exactly one discovered channel, the app uses that
channel automatically and hides **Data stream channel**. Its actual TDT channel
identifier is retained, including identifiers other than 1. Stores with multiple
channels keep the selector, and unknown channels keep manual entry.

Select an **Added data stream** and use **Edit data stream**, **Update data
stream**, or **Remove data stream** to maintain the list. **Cancel data stream
edit** retains the previous list entry. Click **Save assignments**, **Save group
assignments**, or **Add Group** to save the complete list. Editor settings that
have not been added or updated are not included in that save. Removing every
entry saves an empty list. Unsaved lists and editor values stay separate for
each recording row.

These general data inputs use TDT's continuous streams category. Each input
keeps its own store and channel, with no assumed waveform values, threshold,
pulse encoding, or sample rate. Assigning an optogenetic input does not classify
it as a binary timebase or select a time-zero edge. Data inputs and timebases
have independent lists and labels. This app saves metadata references; waveform
loading, pulse detection, and transformation require a separate feature.

The **Data Stream** Summary view shows one row per input, including its Label,
Store, and Channel beside the recording's subject, site, and session. Recordings
without inputs remain visible with blank input fields. Groups and CSVs preserve
the full list. Earlier CSVs and existing session tables without the
``data_streams`` column default to no inputs.

.. _assignment-groups:

Assignment groups
-----------------

Groups keep role assignments linked across recording rows. Each row can belong
to one group. Group creation and reuse controls are within **Streams and Epocs (S&E)**.

Create and apply a group
~~~~~~~~~~~~~~~~~~~~~~~~

Choose the signal, data stream, and timebase settings under **Streams and Epocs (S&E)**, enter a nonempty
**New group name**, and click **Add Group**. Names are unique without regard to
case. This saves the current selections, including unsaved edits, as the group's
template and links this recording automatically. No separate **Save assignments**
step or source-row selection is required. Invalid settings or group names leave
the saved table and groups unchanged. Creating a new group from an existing
member moves only that recording into the new group.

Expand **Apply groups to recordings** below the creation controls. Choose the
group, select **Recording rows** or **Select all recording rows**, and click
**Apply group to selected rows**. Recording row choices show only subject, site,
and session, with the session formatted using its saved datetime precision.
Each selected block is validated against
the group's sources, channels, and timebase settings. Compatible rows join the
group; incompatible rows keep their prior assignments and membership, with
block-specific errors shown in the panel. Upload each target block's metadata
before applying a group.

Groups replace the full role configuration. Optional roles that are unassigned
in the template are cleared on the destination rows. Recording identity,
subject ID, site ID, session date/time, and datetime precision remain individual.

For future rows, select **Use assignment group** in the 3S form.
The selected group's roles are applied when **Create row** is submitted.

Edit linked assignments
~~~~~~~~~~~~~~~~~~~~~~~

Select any member recording, change its role selectors, and click **Save group
assignments**. This updates the template and every linked row together.
All members must pass the available metadata checks: if any block is missing or
incompatible, the group and all saved rows retain their previous values. Resolve
the listed errors or remove the affected rows from the group before retrying.
Pending checks, such as binary waveform validation, remain pending as usual.

Choose **Leave assignment group** before editing a single member independently.
The panel's **Remove selected rows from group** removes links in bulk. Both
actions retain the rows' saved role assignments.

Delete a saved group
~~~~~~~~~~~~~~~~~~~~

Expand **Delete group** inside **Streams and Epocs (S&E)** and choose **Group to
delete**. Review the group name and number of linked recordings, then click
**Confirm delete group**. Selecting a group alone does not change anything.

Deletion removes the preset and clears its members' ``assignment_group`` values.
The recordings retain their saved signal, data-stream, and timebase assignments
and become independently editable. Other groups and recordings are unchanged.
Unsaved role edits remain pending; deletion does not save them. The group is
removed from apply-group and new-row choices, and its name can be reused for a
new preset without relinking former members.

The deletion panel is available in **New** mode, without a selected recording
row, and without uploaded source metadata. Unused presets can be deleted even
after their last recording row has been removed. After the last group is
deleted, the panel disappears and a success message confirms the deletion.

New CSV downloads reflect the cleared memberships. Previously downloaded files
are unchanged, and restoring an older CSV can recreate its saved groups.

Save and restore groups
~~~~~~~~~~~~~~~~~~~~~~~

The assignment CSV includes ``assignment_group`` alongside each row's role
settings. Import reconstructs groups from their members. Rows with the same
group name must have identical role settings. Importing a group whose assignments
conflict with an existing group rejects the import without changing the table.
Matching groups are merged, including differences in name capitalization.

Old CSVs with no group column restore as independent rows. Groups without members
are kept only in the current session; export a table with at least one member to
retain a group in CSV. Subject/site and session values are never taken from a
group's source row.

.. _batch-automation:

Batch automation
----------------

Once an assignment group exists, **Batch** appears below **Streams and Epocs
(S&E)**, initially collapsed. Open **Batch** manually to review its editable
table, which covers every uploaded tank, showing each recording
block separately with its full tank and block paths. Saved recordings are shown
with their existing subject, site, session, precision, and group. A block with
no saved recording receives one proposed row, using the subject from its
``StoresListing.txt`` and the detected Synapse session datetime. Missing or
conflicting subject metadata and invalid or missing datetimes need manual entry.
Subject identifiers remain text, preserving leading zeros.

When there is one group, it defaults on new rows. With multiple
groups, click each new row's **Assignment group** cell and choose its preset;
saved memberships always match Summary, including blank values for ungrouped
recordings. Existing memberships override stale batch defaults and edits.
Use **Apply groups to recordings** to change a saved recording's membership.
If another group is created while drafts
are pending, the previously automatic choice is cleared on unsaved rows.
When the saved assignment table contains one distinct site, that site prefills
new batch rows. Otherwise enter the site per row. Saved values take precedence
over detected defaults. Batch session cells accept local ISO values such as
``2026-06-16T13:12:52``; **Datetime precision** is applied during approval without
timezone conversion. New drafts default to minutes when no saved precision
is available; detected timestamps are truncated to the minute in those drafts.

For one subject per tank, a common site, and one group, review the automatically
filled rows and click **Approve batch**. Each checked row receives the group's
complete signals, data inputs, and timebase settings. Approved recordings appear
immediately in Summary and **Download assignments CSV**. Existing rows retain
their IDs, and approving them again updates those same rows while preserving
their saved role assignments and membership. Ungrouped saved recordings remain
ungrouped with their independent role settings.

Approval validates each recording against its own block, including store types,
channels, and timebase settings. It rejects missing recording details, missing
group choices on new rows, and duplicate block/subject/site/session combinations after
precision truncation. Compatible rows are saved; failed rows are reported by
tank, block, subject, site, and session and retain their previous assignments
and membership. Successful rows become unchecked. Correct failed drafts and
approve again; unchecked rows are left alone. Metadata-only pending checks
remain pending, including binary waveform values and transitions.

Add subjects or sites
~~~~~~~~~~~~~~~~~~~~~

Expand **Add Subject/Site to Block** within Batch. Select **Blocks**, enter
**Number of additional subjects/sites per block**, and click **Add rows**.
The count is a positive integer number of extra rows, added to each selected
recording block. Choices show full tank/block paths, so blocks in the same tank
can be selected independently. Unselected blocks keep their current rows. Added drafts reuse
saved subject/session defaults when available, otherwise detected values,
and the sole group/site defaults described above.

Edit the added subjects or sites to distinguish the rows before approval.
Adding rows, changing cells, or switching blocks never saves these drafts to
the assignment table. Pending edits survive normal reruns, switching blocks,
and adding more uploaded tanks. Deleted groups disappear from Batch choices;
deleting the final group hides Batch. Unapproved batch drafts are session-only
and are absent from CSV exports. Download the approved assignment table to
retain results across browser sessions and server restarts.

Configure timebases
-------------------

Expand **Timebases** and choose **Epoc** or **Stream** under
**Timebase reference type** to show that type's controls. No type is selected
initially. Configure a reference and click **Add timebase** to append it to
**Timebase references**. Repeat to add multiple epoc references, multiple stream
references, or a mixture in the same recording row. The editor clears after each
successful addition. Switching types retains an unfinished reference's inputs.
Selecting a store alone does not add it to the list.

Choose an **Added timebase reference** and click **Edit timebase** to load its
settings. **Update timebase** replaces that reference after validation;
**Cancel timebase edit** leaves the list unchanged. **Remove timebase** removes
only the selected reference. Additions, updates, and removals remain drafts
until **Save assignments**, **Save group assignments**, or **Add Group** saves
the complete list with the other role settings. Each reference requires:

* A user-entered **Timebase label**, such as ``video`` or ``behavior``.
* A **Time-zero edge**: onset or offset.
* A **Reference event number**: 1 for the first event, 2 for the second, and so on.

The reference event defaults to 1. All reference labels must differ, ignoring
case and surrounding whitespace. Each label has an independent reference time,
even when references use the same source store. Invalid additions or updates
show errors and leave the list unchanged. Earlier saved tables automatically
show their existing epoc and stream timebases in this list.

For an epoc, onset/offset refer to the selected epoc event's timestamps. If
available header metadata has no finite offsets, the UI offers onset only.
Known missing events or unusable timestamps cause a validation error.

For a binary stream, onset means a low-to-high transition and offset means a
high-to-low transition. Select a trimming mode:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Mode
     - Intended behavior of the saved configuration
   * - Align only
     - Retain all samples and shift time relative to the selected reference edge.
   * - Keep all high intervals
     - Retain every high interval and preserve gaps in elapsed time.

Reference-event selection controls time zero independently of which high
intervals are retained. The app saves these instructions; it does not load,
validate, trim, or align waveform samples. Binary values and transitions remain
pending checks.

Summary, saving, and restoring
------------------------------

Click **Save assignments**, or **Save group assignments** for a linked row, to
update the table. Invalid settings produce
messages and leave the previously saved row intact. Changing a selector alone
does not save the assignment. Save before switching blocks, rows, or modes.

**Summary** provides six views of all saved recording rows:

* **Status** (the default): Status, Subject, Site, Session, and Group. Group shows
  saved assignment membership and stays blank for ungrouped rows. **Draft** rows
  are yellow; **Complete** rows are green.
* **Signals**: the 3S values plus experimental and isosbestic demodulated sources.
* **Data Stream**: the 3S values plus each data input's Label, Store, and Channel.
  Each input gets a separate row; recordings without inputs have blank fields.
* **Raw signals**: the 3S values plus experimental and isosbestic raw sources.
* **Modulating signals**: the 3S values plus experimental and isosbestic modulation sources.
* **Timebases**: the 3S values plus each reference's label, type, store, channel
  (streams only), event, edge, and trimming mode. Each reference gets a separate
  row. Recordings without references remain visible with blank reference fields.

Signal cells identify both the exact store and its TDT channel. Optional nulls
remain blank in every view. Session values use the saved precision.
A **Complete** status means the role settings pass available metadata checks;
waveform checks may still be pending. A **Draft** row has configuration errors,
missing required choices, or unavailable block metadata. Switching views does
not save or discard assignment edits. Select a **Recording row** above to edit
it in 3S or S&E.

Use **Download assignments CSV** to preserve work across browser sessions and
server restarts. Downloads always contain all schema columns regardless of the
selected Summary view, including currently
unassigned optional fields, plus status and verification notes.

To continue later, expand **Restore saved assignments**, upload the CSV, and
click **Import assignments**. Upload the matching tank directories to edit their
roles. Imported rows are appended; multiple sites from one block are supported.
If imported rows belong to the currently selected block, its last imported row
opens in **Edit Existing**.
Duplicate row IDs or block/subject/site/session combinations reject the whole
import and preserve the current table. See :doc:`data_model` for details
of the CSV format.

Troubleshooting
---------------

File exceeds the upload size limit
   Adjust ``server.maxUploadSize`` in ``.streamlit/config.toml`` or override it
   when starting Streamlit. The limit applies to each uploaded file. See
   :ref:`upload-size-limit` for configuration examples.

No blocks discovered
   Choose a tank or block directory containing ``StoresListing.txt``. The
   supported listing format uses ``Store ID : name`` entries. Malformed listings
   produce block-specific errors while other readable blocks remain available.

No suitable source in a role selector
   Inspect **Discovered stores**. Confirm unknown data types. Stream roles only
   accept streams and the epoc timebase only accepts epocs. Use **Check stream
   metadata** to verify labeled streams. A stream with a known conflicting SDK
   type is excluded; an unconfirmed stream remains selectable with pending
   checks. Other store types absent from successfully read headers cannot be
   assigned.

Pending verification notes
   Listings do not always contain channel or event details, and the app does not
   process waveform samples. These notes identify checks still needed against the
   recording; they are also preserved in CSV exports.
