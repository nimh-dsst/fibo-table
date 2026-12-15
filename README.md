# fibo-table

A single-page Streamlit app for assigning TDT streams, channels, and epocs to
fiber photometry roles. Assignments live in a pandas DataFrame, with one row per
subject/site/session and support for multiple sites in the same recording block.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```sh
uv sync
uv run streamlit run app.py
```

Open the local URL printed by Streamlit, usually `http://localhost:8501`.
The project uses Python 3.12 or newer; uv uses the version in `.python-version`.

## Publish to Posit Connect

Use [manifest.json](manifest.json) for a Git-backed deployment from the repository
root, or publish it with a configured Posit Connect server nickname:

```sh
uv tool run --from rsconnect-python rsconnect deploy manifest --name YOUR_SERVER manifest.json
```

The manifest selects `app.py` as a Streamlit app and Python 3.12. Its
[requirements.txt](requirements.txt) exports the locked runtime dependencies and
installs the local `fibo-table` package, including its browser upload filter.
The bundle includes `.streamlit/config.toml` so the upload limit applies on Connect.

Regenerate the requirements and manifest after changing dependencies or any
bundled file, including this README. See the
[publishing guide](docs/getting_started.rst#publish-to-posit-connect) for the
commands, Git deployment setup, and server requirements.

## Upload size limit

Set `server.maxUploadSize` in [.streamlit/config.toml](.streamlit/config.toml).
The value is in **MB per file**. This applies to each file in a directory upload
and to assignment CSV restores.

To override it for one run, for example to allow 1024 MB per file:

```sh
uv run streamlit run app.py --server.maxUploadSize 1024
```

Restart Streamlit after changing the setting. The
[Sphinx setup guide](docs/getting_started.rst#upload-size-limit) also documents
the environment-variable override.

## Use the app

1. Choose a TDT tank directory, or a block directory containing
   `StoresListing.txt`. You can add multiple directories with the upload widget.
   Only `StoresListing.txt` and optional `.tsq`, `.Tbk`, and `.tnt` metadata
   are transferred; large `.tev` and `.sev` files stay on your computer.
   The upload summary shows each parent directory name once.
2. Select a discovered recording block. **Recording row** appears directly below
   it when saved rows exist. **Discovered stores** is collapsed by default;
   expand it to inspect streams and epocs or confirm unknown store types.
3. Expand **Subject-Site-Session (3S)** and choose **New**. Review **Subject ID**, prefilled
   from `StoresListing.txt`, and enter **Site ID**.
   Review the automatically filled **Session date** and **Session time**, and
   choose **Session datetime precision**. Click **Create row**. Enter any missing
   subject or session values manually; all detected values remain editable.
   The first saved row in a block opens automatically for role assignment.
   Choose **New** to add another row; later creations reset the New form for
   another entry. Select those saved rows when ready to assign their roles.
4. **Streams and Epocs (S&E)** stays visible throughout the workflow. Select a
   saved **Recording row** above to open its assignment controls; otherwise the
   section shows the next step. Check the subject, site, and session
   metrics. The session uses the saved datetime precision. Choose the experimental signal store.
   A store with one known channel uses it
   automatically; otherwise choose or enter the channel. **Isosbestic signal
   store (optional)** follows and also uses its sole known channel automatically.
   Expand **Raw signals**, **Modulating signals**, **Data streams**, or **Timebases** for additional
   roles. The raw and modulating sections show isosbestic selectors when an
   isosbestic signal store is selected; hiding them retains their selections.
   Click **Add timebase** for each configured timebase reference.
   In **Data streams**, add labeled store/channel inputs such as `opto_left`
   and `opto_right` with **Add data stream** before saving assignments.
5. Click **Save assignments**. Choose **New** in 3S to add another site in this
   block, or select a **Recording row** above to edit an existing row. Save
   metadata corrections with **Update 3S**. Switch blocks to work with another recording.
6. Review **Summary**, then download the assignment table as CSV.
   **Restore saved assignments** can import
   that CSV into a later browser session; upload the matching directories again
   to edit their roles. Importing overlapping rows is rejected without changing
   the existing table.

Each row has exactly one experimental signal in a completed configuration.
Multiple rows may share a block; each block/subject/site/session combination
must be unique. **New** reuses the block's latest saved subject, session, and
precision, with Site ID blank. Creating the first saved row in a block selects
it automatically in **Edit Existing**, making its assignment controls available
immediately. Later creations keep **New** selected and reset the form to those
defaults, with no assignment group selected. Select any other saved **Recording
row** explicitly to edit its 3S values or assign streams and epocs.
Above 3S, **Existing recordings in Block-001** lists the selected block's saved
subject/site/session combinations and datetime precision. The heading uses the
block folder name, such as `Block-001`, rather than the full path.
In **Edit Existing**, the selected **Recording row** is highlighted in that table.
The table's **Row** numbers match the prefixes in **Recording row**, starting
at 1 within each block.
Editing preserves its row ID, assignments, and group link. Field changes alone
do not create rows. Newly created rows are drafts until their required assignments
are saved. Changes to role selectors take effect in the table when you click
**Save assignments**. Download the CSV to retain your work across browser
sessions or server restarts.

To remove a saved recording row, select its **Recording row**, choose
**Remove row** in the 3S radio buttons, review its block, subject, site, and
session, then click **Confirm remove row**. Selecting the mode or changing rows
does not remove anything. Confirmation removes only that row and its assignments
from the current table; source recordings, other rows, and group presets are
retained. The form returns to **New** after removal. Download a new CSV to save
the remaining table.

## Summary views

**Summary** defaults to **Status**, showing Status, Subject, Site, Session, and
Group. Group shows saved assignment membership and stays blank for ungrouped rows.
Draft rows are yellow; complete rows are green. Switch to **Signals** for
experimental and isosbestic sources, **Data Stream**, **Raw signals**,
**Modulating signals**, or **Timebases**. Data Stream shows each input's label,
store, and channel on a separate row, retaining recordings without inputs with
blank fields. Each view keeps the subject, site, and session; signal cells show
both store and channel. Timebases shows every reference in a separate row,
including blank fields for recordings without references. Session values use
their saved precision. CSV downloads always contain the full assignment table.

## Assignment groups

Use linked assignment groups to reuse the same signal, data stream, and timebase settings:

1. Choose the signal, data stream, and timebase settings under **Streams and Epocs (S&E)**.
2. Enter a **New group name** there and click **Add Group**. This saves the current
   selections as a group and links this recording. No separate save is needed.
3. Expand **Apply groups to recordings**, select **Recording rows** (or **Select
   all recording rows**), and click **Apply group to selected rows**. Incompatible
   rows are reported and retain their current assignments.
4. When creating another recording row, choose **Use assignment group** to
   apply its assignments automatically.

Edit any member's roles and click **Save group assignments** to update every
member. The update is checked against all member blocks and saved only when all
pass. Groups replace the complete role mapping, including clearing optional roles
left unassigned in the group. Subject/site IDs, session datetimes and precision,
block paths, and row IDs stay specific to each recording.

Use **Leave assignment group** for independent editing, or remove selected rows'
group links in bulk. Their saved assignments are retained. Group names and links
are restored from exported CSVs; older CSVs import without groups. Groups with no
member rows remain available in the current session but are absent from CSVs.

To delete a saved preset, expand **Delete group** under **Streams and Epocs
(S&E)**, choose **Group to delete**, review its linked-recording count, and click
**Confirm delete group**. Linked recordings become independent and retain all
their saved assignments. Both linked and unused groups can be deleted, including
in **New** mode, without a selected recording row, or before uploading metadata.

## Batch automation

Creating an assignment group reveals **Batch**, initially collapsed. Open it
manually to review an editable row for every
uploaded recording block, showing its tank and block paths. Saved rows retain
their subject/site/session details; new blocks use the subject from
`StoresListing.txt` and the session datetime parsed from the directory name.
Missing values require manual entry. A single group is selected automatically for new rows,
and a single site in the saved assignment table prefills new rows. With multiple
groups, choose a group in each new row's **Assignment group** cell.
Saved rows always show the group in Summary, including blank memberships.
Change their membership through **Apply groups to recordings**; stale Batch
choices cannot relink or move a saved recording to another group.

For one subject per tank, a common site, and one group, simply review the
prefilled table and click **Approve batch**, then download the assignment CSV.
Approval creates recordings and applies each group's complete role settings.
Existing rows retain their IDs. Each row is checked against its own block;
invalid or incompatible rows are reported and retain their saved assignments.
Successful rows become unchecked, and failed drafts stay editable for retry.

Expand **Add Subject/Site to Block**, select **Blocks**, enter the number of
additional subjects/sites, then click **Add rows**. This adds that many extra
drafts to each selected block. Choices show the full tank/block path so you can
select individual blocks within a tank. Edit their subjects or sites to make each
block/subject/site/session combination unique before approval. Uncheck **Approve**
to leave any row alone. Batch edits and expansion stay in the browser session;
only approved assignments appear in Summary and CSV downloads.

## Data stream inputs

Use **Data streams** in **Streams and Epocs (S&E)** for multiple labeled auxiliary
inputs, including optogenetic signals, force sensors, or other continuous data.
Give each input a distinct label and choose its exact stream store and TDT
channel. Add, edit, or remove entries in the list, then **Save assignments**.
For a store with one discovered channel, that channel is used automatically and
the channel selector is hidden; its actual TDT channel identifier is preserved.
Unknown channel metadata permits manual entry with a pending check. Ambiguous
store types still require confirmation in **Discovered stores**.

Inputs are optional and independent of signal and timebase roles. The app
preserves their references and original timing without thresholding analog
values, decoding pulses, or assuming a binary optogenetic format. Groups include
the entire input list. The nullable `data_streams` column stores that list as
scalar JSON in the DataFrame and CSV; earlier CSVs restore without inputs.

## Session datetimes

The app detects Synapse directory suffixes in the form `-yymmdd-hhmmss`:
`-260616-131252` fills **2026-06-16 13:12:52**. It checks the block name first,
then the nearest enclosing directory with a timestamp. Two-digit years map to
2000–2099. Missing or invalid timestamps leave the fields available for manual
entry. Saved values take precedence over detection, and both inputs stay editable.

**Session datetime precision** defaults to **Minutes** for new recordings.
Choose seconds for full precision, or hours, day, month, or year to clear smaller
units when creating or updating the recording details. For example, minutes
stores `13:12:00`; day
stores midnight; month/year also use the first day of the period. Values are
truncated without rounding or timezone conversion. For day/month/year precision,
a manual date can be saved without entering a time.

The chosen precision is saved as `session_datetime_precision` in the table and
CSV. CSVs from earlier versions are still accepted with full precision assumed.
Saved precision values are retained, including when reused as defaults for
another subject/site in the same block. New Batch rows also default to minutes
when no saved precision is available.

## Store discovery

The parser supports the native key/value entries documented by TDT, for example:

```text
Object ID : Wave1 - Stream Data Storage
 Store ID : Wav1
   Format : Float-32
    Scale : Unity
     Rate : 24414.1 Hz
```

It preserves exact store names and groups each `StoresListing.txt` with its
parent block. The listing's `Subject`, `Subject ID`, or `Subject Name` field
prefills the block's subject ID, preserving text such as `001` and `NA`. Saved
subject IDs take precedence. Missing or conflicting subject metadata leaves the
default blank for manual entry; conflicts are reported without hiding stores.
Store type is read from explicit metadata or a recognizable gizmo
type. Ambiguous entries remain visible for the user to classify; scientific
roles are always chosen by the user. Channel lists and counts are used when
present. When channel metadata is absent, enter the channel number manually.

Stores labeled **streams** are available in every stream selector, including
**Data stream store**, even when absent from the uploaded index. In
**Discovered stores**, click **Check stream metadata** to have TDT confirm their
type, channels, and sampling rate. **Confirm store types** also checks newly
declared streams. A confirmed type conflict excludes that store from stream
roles; missing or unreadable metadata leaves verification pending. Streams saved
only in `.sev` files cannot be verified from metadata-only uploads. These
checks confirm metadata without checking waveform samples or binary values.

When **Confirm store types** defines a store as **epocs**, the app checks that
exact store in the block's uploaded `.tsq` index. **Discovered stores** shows
whether it was readable, empty, or could not be read. Successfully read event
times appear when the store is selected as a timebase epoc. Include the matching
`.tsq` and optional `.Tbk` metadata; waveform files are unnecessary. Read checks
are retained for the current metadata revision and do not change assignments.

Select or drop complete tank folders: the browser filters them before transfer,
uploading only `StoresListing.txt` and optional `.tsq`, `.Tbk`, and `.tnt`
metadata, with case-insensitive filename matching. Waveforms (`.tev`, `.sev`),
videos, unrelated text files, and other contents stay on your computer and do
not count toward the upload size limit. Preserve the original tank/block folder
names and relative structure when preparing a metadata-only copy or restoring
CSV assignments. `StoresListing.txt` alone is sufficient for discovery; missing
channel information remains a pending check. When a TSQ index
is available, `tdt.read_block(headers=1)` confirms recorded store types, channel
identifiers, and available epoc timestamps. An unreadable block or index produces
a message without hiding other valid blocks.
In **Streams and Epocs (S&E)** → **Timebases**, choose **Epoc** and select a
**Timebase epoc store**. **Epoc event times** then displays that store's event
onsets and offsets in seconds from block start. This
uses the uploaded `.tsq` index, with optional `.Tbk` metadata; TEV and SEV files
are not needed. `StoresListing.txt` alone cannot supply timestamps. Missing,
non-finite, and open-ended edges are marked explicitly with blank time cells.
For onset-only stores, the SDK can use the next onset as an interval's offset;
this is not necessarily a separately recorded falling edge.
The source recordings are never modified. Uploaded block paths are relative to
the chosen directories, rather than absolute paths on the source computer.

## Timebases and validation

Under **Timebases**, choose **Epoc** or **Stream** using **Timebase reference
type**. Only that type's controls appear. Switch types to configure both in a
row. Configure a reference and click **Add timebase** to append it to the
**Timebase references** list. Repeat to add multiple references of either type.
Select an added reference to edit or remove it; **Update timebase** applies edits
to the list. **Save assignments** (or **Save group assignments** / **Add Group**)
saves the entire list. Unadded editor settings are not saved.
Give every reference a distinct text label, such as `video` and `behavior`.
Each has its own onset/offset choice and reference event number; event **1**
(the first event) is the default. Groups and CSVs preserve every reference;
older tables retain their existing epoc and stream timebases.

For binary stream timebases, **Align only** retains all samples, while **Keep all
high intervals** retains every high interval and preserves gaps in elapsed time.
The chosen reference event controls time zero independently of trimming.

This app records those settings; it does not transform waveforms. A
**Complete** row in Summary has complete role settings, with known source metadata
validated. Missing channel metadata, unverified epoc timestamps, and binary
stream value/transition checks are explicitly reported as pending. The CSV
includes both `assignment_status` and `verification_notes`, including draft rows.

See [AGENTS.md](AGENTS.md) for the role definitions and development conventions.
TDT's [data conversion guide](https://www.tdt.com/docs/sdk/offline-data-analysis/data-conversion/)
documents the native store-listing format, and its
[Python tools guide](https://www.tdt.com/docs/sdk/offline-data-analysis/offline-data-python/)
describes block/header reading.

## Documentation

The [Sphinx documentation](docs/index.rst) covers
[getting started](docs/getting_started.rst), the [app workflow](docs/user_guide.rst),
the [data model](docs/data_model.rst), [development](docs/development.rst), and the
[Python API](docs/api.rst).

Build it locally with:

```sh
uv sync --group docs
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
```

Open `docs/_build/html/index.html` to read the built site. To check executable
documentation examples, run:

```sh
uv run --group docs sphinx-build -W --keep-going -b doctest docs docs/_build/doctest
```

## Development

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

`app.py` is the entry point. `src/fibo_table/` separates discovery, DataFrame
validation, and the Streamlit UI. Tests use synthetic listings and TDT index
headers, plus Streamlit's application testing API; real experimental recordings
are not required.
