Getting started
===============

Install and run
---------------

The project uses Python 3.12 or newer and
`uv <https://docs.astral.sh/uv/getting-started/installation/>`_ for environments
and dependency management. From the repository root, run:

.. code-block:: console

   uv sync
   uv run streamlit run app.py

Open the local URL printed by Streamlit, usually ``http://localhost:8501``.
The ``.python-version`` file selects Python 3.12, and ``uv.lock`` records the
resolved dependencies. The core packages are Streamlit, pandas, and ``tdt``.

Publish to Posit Connect
------------------------

The repository includes ``manifest.json`` for
`Posit Connect publishing <https://docs.posit.co/connect/user/manifest/>`_. It
specifies the ``python-streamlit`` app mode, ``app.py`` entry point, and Python
3.12. The Connect server must have a compatible Python 3.12 installation and
access to the Python package repository used for environment restoration.

``requirements.txt`` is generated from ``uv.lock`` with runtime dependencies
only. Its ``.`` entry installs the local ``fibo-table`` package from
``pyproject.toml`` and ``src/``; source package builds must be enabled on Connect.
The deployment also includes the browser upload filter and
``.streamlit/config.toml``, preserving the configured upload limit. Development
tools, generated documentation, and the reference PDF are outside the bundle.

For a `Git-backed deployment <https://docs.posit.co/connect/user/git-backed/>`_,
commit the manifest, requirements, and bundled source files, push the branch,
then import the repository in Connect. Select that branch and the repository
root as the content directory containing ``manifest.json``.

Alternatively, with a server nickname and credentials already configured in
``rsconnect-python``, publish from the repository root:

.. code-block:: console

   uv tool run --from rsconnect-python rsconnect deploy manifest --name YOUR_SERVER manifest.json

Replace ``YOUR_SERVER`` with the configured server nickname. The publishing CLI
runs as an isolated uv tool; it is not an application dependency.

Regenerate deployment files
~~~~~~~~~~~~~~~~~~~~~~~~~~~

After changing dependencies or any bundled file, regenerate both deployment
files from the repository root:

.. code-block:: console

   uv sync
   uv export --frozen --no-dev --no-editable --no-hashes \
       --no-annotate --no-header --output-file requirements.txt
   uv tool run --from rsconnect-python rsconnect write-manifest streamlit \
       --overwrite --entrypoint app.py --python .venv/bin/python \
       --exclude '**' . app.py .python-version .streamlit/config.toml \
       pyproject.toml README.md LICENSE requirements.txt \
       src/fibo_table/*.py src/fibo_table/*.html

The export keeps ``pyproject.toml`` and ``uv.lock`` authoritative for dependency
management and excludes development and documentation groups. The manifest
command excludes other files, then explicitly includes the application sources,
HTML resource, package metadata, configuration, and runtime requirements.
Include additional runtime files here if the package gains new resources or
subdirectories. The manifest records checksums, so rerun it after editing a
bundled file, including ``README.md`` or ``.streamlit/config.toml``. Commit the
updated ``requirements.txt`` and ``manifest.json`` with those changes.

Recording paths must be accessible to the Connect server for direct disk reads.
Browser directory uploads transfer metadata only and do not mount local tanks
on Connect. Assignments remain in the Streamlit session; download the CSV to
retain work across sessions and server restarts.

.. _upload-size-limit:

Upload size limit
-----------------

Set the maximum upload size in ``.streamlit/config.toml``. For example, this
configuration allows 200 MB per file:

.. code-block:: toml

   [server]
   maxUploadSize = 200

Change this value to the desired positive number of megabytes. The limit applies
to each file in a directory upload and to assignment CSV restores. Both upload
widgets inherit the setting.

For a single run, override it from the command line:

.. code-block:: console

   uv run streamlit run app.py --server.maxUploadSize 1024

Or set an environment variable, for example in a macOS/Linux shell:

.. code-block:: console

   STREAMLIT_SERVER_MAX_UPLOAD_SIZE=1024 uv run streamlit run app.py

Command-line flags take precedence over environment variables, which take
precedence over the configuration file. Run from the repository root so
Streamlit finds the project's configuration, and restart Streamlit after
changing the setting. See the
`Streamlit configuration guide <https://docs.streamlit.io/develop/concepts/configuration/options>`_
for more configuration options.

Prepare a tank directory
------------------------

Choose a tank directory containing one or more recording blocks. Each block
must have a ``StoresListing.txt`` file. A typical directory selection looks like:

.. code-block:: text

   MyTank/
   ├── Block-001/
   │   ├── StoresListing.txt
   │   ├── MyTank_Block-001.tsq
   │   └── MyTank_Block-001.Tbk
   └── Block-002/
       └── StoresListing.txt

The listing is sufficient for initial discovery. Optional TDT index and settings
files supply additional channel and epoc metadata. You can choose an individual
block directory instead of its parent tank, or add several directories through
the uploader.

Select or drop the original directory without removing its large files. Before
transfer, the browser keeps only ``StoresListing.txt`` and optional ``.tsq``,
``.Tbk``, and ``.tnt`` metadata, matching names without regard to case. Waveforms
(``.tev``, ``.sev``), videos, unrelated text files, and other contents stay on
your computer and do not count toward the upload size limit. Metadata files
still inherit the configured per-file limit.

The app uses relative upload paths to identify blocks; selecting whole tanks
preserves the tank name as well as the block name. If you prepare a metadata-only
copy, keep the original tank/block names and relative structure, including when
restoring saved CSV assignments. The SDK reads the optional headers with
``tdt.read_block(headers=1)``; no ``.tev`` file is required for that read.
Stores labeled as streams remain selectable when missing from the index, with
verification pending. Use **Discovered stores** → **Check stream metadata** to
have TDT verify exact store types, channels, and rates from the available index.
Streams saved only in SEV files require their source recordings for confirmation;
SEV files stay outside the metadata upload.
Include the matching ``.tsq`` file to inspect epoc onsets and offsets. After
creating a recording row, open **Streams and Epocs (S&E)** → **Timebases**,
choose **Epoc**, and select **Timebase epoc store** to show **Epoc event times**.
``StoresListing.txt`` alone cannot
provide event timestamps; neither TEV nor SEV waveforms are needed for this view.

In **Subject-Site-Session (3S)**, choose **New**. Before creating the first row for a
block, review the subject ID prefilled from ``StoresListing.txt``
and enter the site ID. Session date and time are prefilled from a Synapse
directory suffix such as ``-260616-131252`` when available. All detected values
remain editable; enter any missing values manually. See
:ref:`session-datetime` for detection and precision options, and
:doc:`user_guide` for the full assignment workflow.
Creating the first saved row in a block opens it automatically in **Edit
Existing**, with role assignment controls available immediately. Choose **New**
to add another site. Later creations remain in **New** and reset the creation
form; select those saved **Recording rows** explicitly to edit or assign them.

For repeated configurations, create an assignment group from the first row's
role selections. **Batch** then prepares the remaining uploaded blocks using
detected subjects and sessions. A sole group and sole saved site are prefilled;
review the table and click **Approve batch** to create assignments for CSV
export. See :ref:`batch-automation` for multiple groups, extra subjects/sites,
and compatibility checks.

In **Streams and Epocs (S&E)**, expand **Data streams** to add auxiliary inputs
such as optogenetic signals. Give each a distinct label, stream store, and
channel, click **Add data stream** for each entry, then **Save assignments**.
Choose **Data Stream** in Summary to review all inputs. See :ref:`data-streams`
for editing, groups, validation, and CSV behavior.

Build this documentation
------------------------

Documentation dependencies are in the separate ``docs`` dependency group:

.. code-block:: console

   uv sync --group docs
   uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html

Open ``docs/_build/html/index.html`` in your browser. Alternatively, serve the
built site locally:

.. code-block:: console

   uv run --group docs python -m http.server 8000 --bind 127.0.0.1 --directory docs/_build/html

Then visit ``http://127.0.0.1:8000``. Build output is ignored by Git. See
:doc:`development` for documentation conventions and executable examples.
