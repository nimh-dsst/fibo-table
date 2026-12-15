# Instructions for agents working in fibo-table

## Purpose and scope

Build a single-page Python Streamlit application for assigning TDT streams, channels, and
epocs to predefined fiber photometry roles across batches of recordings. The
central application model is a pandas DataFrame of assignments.

Each recording row represents one subject/site/session within a block. Multiple
rows may share a recording block. Every completed row must identify exactly one
experimental signal containing an already demodulated fiber
photometry signal. All other signal and timebase roles are optional. Prioritize
discovering recordings, editing assignments, and validating the table.
Demodulation, signal correction, normalization, and other analysis pipelines
require a separate feature request.

## Required stack and dependency management

- Write application and domain code in Python.
- Use `uv` for Python environments, dependency management, locking, and commands.
- Declare `streamlit`, `pandas`, and `tdt` as direct runtime dependencies in
  `pyproject.toml`. Declare other packages, such as `numpy`, directly if imported.
- Commit `pyproject.toml` and `uv.lock` when scaffolding the application. Declare
  the supported Python version and select mutually compatible dependency versions.
- Add runtime dependencies with `uv add PACKAGE` and development tools with
  `uv add --dev PACKAGE`. Use `uv sync` to reproduce the environment.
- Use `pytest` for domain tests and `ruff` for linting and formatting when those
  tools are introduced. Keep development tools out of runtime dependencies.
- Use Sphinx for project documentation. Keep documentation dependencies in the
  `docs` dependency group, managed with `uv add --group docs PACKAGE`.

The app uses `app.py` as its entry point, with domain and UI modules under
`src/fibo_table/`. Use these commands for setup, running, and checks:

```sh
uv sync
uv run streamlit run app.py
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
uv run --group docs sphinx-build -W --keep-going -b doctest docs docs/_build/doctest
```

Run `uv sync --group docs` to install the documentation toolchain.

## Documentation

- Maintain the Sphinx site under `docs/`, using reStructuredText and the
  `docs/index.rst` table of contents. Configuration lives in `docs/conf.py`.
- Keep getting-started, user workflow, data-model, development, and Python API
  documentation aligned with the implementation. Update the relevant pages when
  changing roles, validation, state/persistence behavior, or the CSV schema.
- Use `sphinx.ext.autodoc` for domain API signatures and docstrings, `viewcode`
  for source links, and `doctest` for executable documentation examples. Import
  the installed domain modules; do not import `app.py` or run the Streamlit app
  during documentation builds. Read the version from package metadata.
- Keep documentation packages out of runtime dependencies and commit changes to
  `pyproject.toml` and `uv.lock` together.
- Build HTML with warnings treated as errors (`-W --keep-going`) and run the
  Sphinx doctest builder after documentation changes. Documentation-only edits
  require these documentation checks, without application tests unless behavior
  also changes.
- Keep the README's documentation links and build commands accurate. Commit
  documentation sources; leave generated HTML and doctrees in the ignored
  `docs/_build/` directory.

## Background references and TDT terminology

Read [SynapseAPIManual.pdf](SynapseAPIManual.pdf) for acquisition background. It
is a 57-page Synapse control API manual, updated December 4, 2026, rather than the
complete offline Python SDK reference. Relevant sections are:

- Page 5: offline import through Python's `read_block`.
- Pages 50–51, “Export Continuous Data To Corpus Emulator”: reading a stream
  store, its sampling rate and channels, and a binary validity signal.
- Page 52: using an epoc's onset/offset pair to extract a valid time interval.

The runtime control examples involving `tdt.SynapseAPI` are acquisition examples.
This application's reader should use the offline SDK and work with recordings
on disk without requiring a running Synapse server or acquisition hardware.

Use TDT's official [data storage documentation](https://www.tdt.com/docs/sdk/offline-data-analysis/tdt-data-storage/)
for the data model. A **tank** contains recording **blocks**. A block contains
named **stores**, which may record different event types at different rates:

| SDK category | Contents | Relevance here |
| --- | --- | --- |
| `streams` | Continuous single-channel or multichannel samples and sampling rate | Photometry signals, controls, raw signals, modulation signals, binary timebases |
| `epocs` | Event values with onset and offset timestamps | TTL timebase events |
| `snips` | Triggered waveforms, timestamps, channels, sort codes, sampling rate | Recognize during discovery; outside the initial role set |
| `scalars` | Triggered values and timestamps, possibly multichannel | Recognize during discovery; outside the initial role set |
| `info` | Block metadata, including timing and available recording context | Recording identity and provenance |

A store name and a channel number are different identifiers. Preserve exact
store names, including case and underscores. A stream assignment must identify
both the store and its specific channel, even for a single-channel store.
For experimental and isosbestic signals and labeled data stream inputs, hide the
channel selector when discovery confirms exactly one channel and automatically
use that channel (normally 1).
Preserve the discovered TDT channel identifier if it differs from 1. Keep selection for
multichannel stores and manual entry when channel metadata is unknown.

Consult the official [Python offline tools overview](https://www.tdt.com/docs/sdk/offline-data-analysis/offline-data-python/)
and [Python SDK introduction](https://www.tdt.com/docs/sdk/offline-data-analysis/offline-data-python/examples/00_Intro/)
for API behavior. `tdt.read_block` reads a **block path**, not an entire tank in
one call. It supports event-type, store, channel, and time-range selection, and
automatically handles SEV stream files found in a block. Header-only reads
(`headers=1`) and header reuse can reduce repeated parsing.

The SDK exposes stream samples through `data` and their sampling rate through
`fs`; epocs expose `onset`, `offset`, and event values in `data`. SDK channel
selection uses TDT channel numbers; Python array indices are zero-based. Check
channel metadata before mapping channel identifiers to array positions,
especially after selecting a subset. Verify details against the installed SDK
instead of copying MATLAB parameter names from the PDF.

## Assignment table and required roles

Keep the DataFrame as the authoritative assignment table. Store references and
configuration in its cells; keep sample arrays and loaded SDK objects outside
the table. Use clear UI labels and consistently spelled `snake_case` identifiers
in code, including `experimental`, `isosbestic`, and `modulating`.

| Role identifier | Required | Valid source and meaning |
| --- | --- | --- |
| `experimental_signal` | Yes, in every completed row | One stream/channel containing the demodulated experimental photometry signal |
| `timebase_epoc` | No | TTL epoc store providing a user-labeled timebase; select an event and choose onset or offset when both exist |
| `timebase_stream` | No | Binary stream/channel providing a user-labeled timebase; select an event, choose onset or offset, and select a trimming mode |
| `isosbestic_signal` | No | One stream/channel containing the demodulated isosbestic control signal |
| `experimental_raw_signal` | No | One stream/channel containing the experimental signal before demodulation |
| `experimental_modulating_signal` | No | One stream/channel containing the experimental modulation signal |
| `isosbestic_raw_signal` | No | One stream/channel containing the isosbestic signal before demodulation |
| `isosbestic_modulating_signal` | No | One stream/channel containing the isosbestic modulation signal |
| `data_streams` | No | Multiple labeled stream/channel inputs, such as optogenetic signals or other auxiliary continuous data |

Table design rules:

- Give each row a stable `row_id` that survives sorting, filtering, and editing.
- Retain an unambiguous `block_path` and tank/block provenance. A display name
  alone is insufficient to distinguish recordings in different directories.
- Allow multiple rows per block for different subjects, sites, or sessions. Use
  `row_id` to target edits and group operations; `block_path` identifies shared
  source metadata, not a unique row. Reject duplicate combinations of block,
  subject, site, and session datetime on create, edit, CSV restore, and merge.
  Compare saved datetimes after applying precision. Reimporting metadata or
  selecting another timebase event must not create rows automatically.
- Put a top-level **New** / **Edit Existing** / **Remove row** mode control in Recording details.
  New creates a distinct row only on **Create row**; Edit Existing selects a
  saved row and changes it only on **Update recording details**, preserving its
  ID, roles, and membership. When a block has no saved rows, creating its first
  row selects it automatically in Edit Existing and opens assignment controls,
  after applying any chosen group successfully. Later creations remain in New
  and reset the form to its New defaults; select those saved rows explicitly.
  Keep form state separate by block, mode, and row. Default New to the block's
  latest saved subject/session/precision, leaving site blank; use detected
  defaults when no saved rows exist. Do not infer intent from field changes.
- **Remove row** must identify the saved row by block, subject, site, and session
  and require an explicit **Confirm remove row** button. Selecting that mode,
  changing the selected row, or switching modes/blocks must not remove rows.
  Confirmation targets the stable row ID and removes only that row's assignments
  and membership, retaining shared block metadata, source recordings, other
  rows, and session group presets. Reset to **New** and clear row selection after
  removal; suppress assignment editing while removal is pending.
- Require `subject_id`, `site_id`, and a `session_datetime` before creating a row.
  Prefill the editable subject ID from explicit `Subject`, `Subject ID`, or
  `Subject Name` metadata in that block's `StoresListing.txt`. Preserve text,
  including leading zeros. Missing or conflicting subject metadata requires
  manual entry; conflicts must not hide otherwise valid stores. Saved subject
  values take precedence over detection. Never infer a subject from store names.
  Prefill editable session values from a terminal Synapse
  `-yymmdd-hhmmss` directory suffix, checking the block first and then its nearest
  parents. Interpret two-digit years as 2000–2099; absent or invalid timestamps
  require manual entry. Saved values take precedence over detection.
- Default `session_datetime_precision` to `second` (full precision). Support
  `minute`, `hour`, `day`, `month`, and `year`, truncating smaller components when
  recording details are created or updated. Day precision uses midnight;
  month/year also use the first day. A manual date suffices for day/month/year
  precision. Apply no timezone conversion.
- Persist datetime precision in the DataFrame and CSV. Accept earlier CSVs and
  existing session tables without that column by defaulting them to `second`.
  Create a draft row first, then assign roles.
- Represent stream references with separate scalar fields such as
  `experimental_signal_store` and `experimental_signal_channel`. An epoc
  reference needs its store identifier rather than an invented stream channel.
- Use nullable string and integer columns for optional references. A missing
  value means unassigned; do not use channel `0` or a literal `"None"` as a sentinel.
  The SDK uses channel `0` to request all channels, which is not a specific role.
- Keep edge choice, event selection, and trimming configuration separate from
  store/channel identity. Use explicit `onset` and `offset` values for edges.
- Allow both `timebase_epoc` and `timebase_stream` in the same row, provided they
  represent different timebases. Require a nonempty user-entered text label for
  each assigned timebase, such as `behavior` or `video`; the two labels must be
  distinct within the row. Store labels explicitly, for example in
  `timebase_epoc_label` and `timebase_stream_label`.
- Store each timebase's event selection independently, defaulting to the first
  recorded event and allowing the user to select a different event. Store event
  numbers starting at 1, matching the UI and CSV exports.
- Optional roles are independent. Assigning an isosbestic raw or modulation
  signal must not make the demodulated isosbestic signal mandatory.
- Allow multiple optional labeled data stream inputs per recording, using
  existing TDT `streams` stores. Each needs an exact store and positive channel;
  labels must be nonempty and unique within that collection ignoring case and
  surrounding whitespace. Keep data-stream labels independent of timebases.
  Persist the full list as scalar JSON in nullable `data_streams` cells, include
  it in groups and CSVs, and default older tables to no inputs. Show every input
  in a separate row in the **Data Stream** assignment-table view, retaining
  recordings without inputs with blank fields. Do not infer waveform formats,
  thresholds, or optogenetic pulse semantics from labels or store names.
- Permit unfinished edits as visibly invalid drafts, but require an experimental
  signal and all applicable validation before treating a row as complete.

## Assignment groups

- Groups are named, linked presets of the complete role configuration, including
  optional nulls and timebase settings. Keep recording identifiers, subject/site
  IDs, session datetimes, and datetime precision outside the group.
- Within **Assign roles**, create groups using only a **New group name** field
  and **Add Group** button. Use the current role selections, including unsaved
  edits; validate, save those roles, and link the current row atomically. Do not
  require a separate assignment save or a source-row selector. Keep bulk controls
  in a collapsed **Apply groups to recordings** expander in the same section.
  Allow bulk membership selection for existing rows and group selection when
  creating a new row. Validate every target against its own block metadata;
  report skipped rows and preserve their assignments and membership.
- Editing a member and saving group assignments updates all members. Validate
  all members before committing; any failure preserves the prior group and
  every saved row. Refresh role-widget state after batch changes so stale
  selectors cannot overwrite a newly applied group.
- Leaving a group retains the row's saved assignments for independent editing.
  Group names are nonempty and unique ignoring case. Creating another group from
  a member moves only that row to the new group; other members keep their roles.
- Allow deleting linked or unused group presets through a **Delete group** panel
  in **Streams and Epocs (S&E)**, available without a selected row or uploaded
  metadata. Require an explicit confirmation showing the name and member count.
  Deleting a group unlinks its members while preserving all recordings and saved
  assignments, other presets, and pending role edits. Clear stale group choices
  so deleted presets cannot be applied again; an older CSV may restore them.
- Persist membership in nullable `assignment_group` values in the assignment
  DataFrame/CSV. Earlier tables without the column default to ungrouped. Restore
  definitions from matching member settings and reject conflicting presets on
  import. Groups with no members remain session-only and are absent from CSVs.
- Keep group operations in `groups.py` and controls in `group_ui.py`, and test
  propagation, incompatible destinations, independent metadata, stale widget
  refresh, and CSV restore behavior.
- Key group failures by row ID so multiple sites sharing a block are counted and
  reported independently. Include block, subject, site, and session in batch
  row labels and error messages.

## Timebase semantics

Time alignment and trimming are separate operations. The selected reference
edge determines time zero for its labeled timebase:
`aligned_time[label] = block_time - reference_time[label]`. When both timebase
roles are assigned, maintain their independent references and labels; one must
not silently override the other. A stream mask describes intervals in block
time independently of the epoc's reference time. Without a selected timebase,
retain the recording's native block-relative time coordinate.

For each assigned timebase, let the user select the reference event and default
to the first recorded event. Event selection and onset/offset selection are
separate settings. Selecting an event changes that timebase's reference time;
it does not create another row or limit a stream mask to that event's interval.

For an epoc, validate that the selected event has the requested usable timestamp.
If both onset and offset are available, require an explicit edge choice. If only
onset is available, expose onset as the available choice. Missing, non-finite,
or open-ended offsets must not silently become valid reference times.

For a binary stream:

- Onset is a low-to-high transition; offset is a high-to-low transition.
- Require an explicit trimming mode. In `align_only` mode, retain all samples
  and shift timestamps relative to the selected reference edge. In `high_only`
  mode, retain every interval where the binary stream is 1, including intervals
  other than the selected reference event's interval.
- Preserve gaps between retained high intervals in the time coordinates. Do not
  concatenate the intervals into a continuous time axis or reset time at each
  interval. The selected reference edge defines the same time zero throughout.
- Validate binary values. Thresholding an analog signal or decoding a packed
  digital word requires explicit configuration rather than a guessed conversion.
- Handle initial/final high states, absent transitions, and incomplete intervals
  explicitly. Do not invent observed edges at recording boundaries.
- When applying a high-state filter, derive intervals in block time and apply
  them to each associated stream using that stream's own sampling rate and start
  time. Streams need not share sample counts or rates.
- Preserve original timing and provenance. Define interval boundary conventions
  and test them before implementing filtering; avoid implicit resampling or
  concatenation that changes elapsed time.

Keep these rules in the assignment/validation model even before any waveform
transformation is implemented. Never rewrite source recordings to apply a role,
time shift, or mask.

## Streamlit workflow and validation

- Support discovering recording blocks from selected tank directories and
  working across batches. Paths must be accessible to the Streamlit server;
  a browser file upload is not automatically access to a local tank directory.
- Parse each block's `StoresListing.txt` for store discovery. Filter directory
  selections and drops in the browser before transfer: upload only that listing
  and optional TSQ/Tbk/TNT metadata, matching names case-insensitively. Skip
  waveforms and unrelated files without file-type or size-limit errors. Keep
  genuine metadata upload errors visible. Retain the server-side metadata filter
  before payload reads, parsing, and fingerprinting.
  Preserve relative block paths and keep different tanks' blocks distinct.
- Keep the batch layout compact: summarize uploads by selected parent directory
  name, keep Discovered stores collapsed by default, and omit the recording-block
  and assignment-row metric cards. Scope upload styling to the tank uploader;
  preserve add-directory controls, upload progress/errors, and CSV restore UI.
  Check the browser display when changing Streamlit's uploader styling.
- Configure the per-file upload limit through `server.maxUploadSize` in
  `.streamlit/config.toml`. Let both upload widgets inherit it so command-line
  and environment-variable overrides remain effective. Document changes in the
  README and Sphinx setup guide.
- Use optional uploaded TSQ/Tbk headers to supplement channel and epoc metadata.
  TDT's `StructType` is attribute-backed: normalize through `.items()` before
  using standard dictionary `.get()` or membership checks.
- Leave ambiguous store types for user confirmation. If channel counts or event
  timestamps are missing, show pending checks. A configured metadata assignment
  is distinct from validation against waveform values; never claim binary
  values or stream transitions were checked without loading samples.
- Show an editable DataFrame, using `st.data_editor` or an equivalent Streamlit
  interface. Offer discovered source choices, readable labels, and a clear way
  to clear optional assignments.
- Validate every assigned store/channel against its own block and expected data
  type. Validate timebase choices and their dependent settings together.
- Do not infer a scientific role solely from a store name. Naming conventions
  may suggest choices for review; they must not silently finalize assignments.
- Make batch assignment easy, but check each destination block for compatible
  sources. Report incompatible rows and preserve their existing assignments.
- Keep row identifiers stable through Streamlit reruns and preserve user edits
  in session state. Separate mutable assignment state from cached metadata.
- Surface errors beside the affected rows and roles. Report unreadable blocks,
  absent stores, invalid channels, and missing transitions clearly. Never
  silently substitute another source or drop invalid rows.
- If saving or exporting is added, preserve source identity, nullable values,
  role references, and all timebase settings. Distinguish draft saves from
  validated assignments, and test the supported import/export round trip.

## Implementation guidance

Use a thin Streamlit entry point (`app.py` is the suggested initial name) and
small modules under `src/fibo_table/` for TDT discovery/reading, assignment
models, and validation. Keep domain logic callable without importing or running
the UI. Prefer explicit functions and type hints over unnecessary frameworks.

Use `pathlib` for paths and the `tdt` SDK for supported recording formats. Keep
data access read-only. Discover metadata before loading full waveforms, load
only requested stores/channels when needed, and avoid rereading recordings on
every widget change. Cache with keys that account for source identity and
changes. Do not assume header-only reads include every datum needed to validate
a binary timebase; load its samples explicitly when necessary.

Use small synthetic fixtures or mocked SDK structures for routine tests. Do not
commit experimental recordings, personal paths, or large data downloads. Cover
the behaviors affected by a change, particularly required experimental signals,
optional nulls, store/channel distinctions, incompatible batch assignments,
multi-site row identity and New/Edit Existing isolation, distinct timebase labels
and independent references,
event selection defaulting to the first event, edge selection, repeated or
missing events, invalid offsets, and high-state intervals across different
sampling rates with preserved gaps. Add focused Streamlit interaction checks
when changing stateful editing behavior. Documentation-only edits do not require
application tests.

Keep the README's setup and run instructions accurate as the application is
introduced. Report what changed, which checks actually ran, and any unresolved
limitations. Preserve user-provided files, including the reference PDF.
