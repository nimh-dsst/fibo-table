"""Opt-in browser checks: ``uv run pytest tests/browser_uploads.py``.

Use Playwright's Chromium or set FIBO_TABLE_BROWSER_EXECUTABLE to a local browser.
These checks start their own Streamlit server with a 1 MB per-file limit.
"""

import csv
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import pytest
from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LISTING = (
    "Subject : 001\nObject ID : Wave1 - Stream Data Storage\n"
    "Store ID : Wav1\nChannels : 1\n"
)


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log = tmp_path_factory.mktemp("streamlit") / "server.log"
    with log.open("w") as output:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "app.py",
                "--server.headless=true",
                "--server.address=127.0.0.1",
                f"--server.port={port}",
                "--server.fileWatcherType=none",
                "--server.maxUploadSize=1",
                "--browser.gatherUsageStats=false",
            ],
            cwd=ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    with urlopen(f"{url}/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except (OSError, URLError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    pytest.fail(log.read_text())
                time.sleep(0.1)
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        executable = os.environ.get("FIBO_TABLE_BROWSER_EXECUTABLE")
        instance = playwright.chromium.launch(
            headless=True, **({"executable_path": executable} if executable else {})
        )
        yield instance
        instance.close()


@pytest.fixture
def page(browser, app_url, tmp_path):
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    page.set_default_timeout(15000)
    # Observe the File objects actually submitted by the native upload transport.
    page.add_init_script("""
        window.metadataTransfers = [];
        const record = body => {
            if (!(body instanceof FormData)) return;
            for (const value of body.values()) {
                if (value instanceof File) {
                    window.metadataTransfers.push({name: value.name, size: value.size});
                }
            }
        };
        const send = XMLHttpRequest.prototype.send;
        XMLHttpRequest.prototype.send = function(body) {
            record(body);
            return send.apply(this, arguments);
        };
        const fetch = window.fetch;
        window.fetch = function(input, init) {
            record(init?.body);
            return fetch.apply(this, arguments);
        };
    """)
    page.goto(app_url, wait_until="networkidle")
    page.wait_for_function("Boolean(window.fiboTableUploadFilter)")
    yield page
    page.screenshot(path=str(tmp_path / "browser-result.png"), full_page=True)
    (tmp_path / "page-content.txt").write_text(page.locator("body").inner_text())
    page.close()


def transfers(page):
    return {file["name"] for file in page.evaluate("window.metadataTransfers")}


def commit_text(page, label, value):
    field = page.get_by_role("textbox", name=label, exact=True)
    field.fill(value)
    field.press("Enter")


def choose_option(page, label, value):
    # A preceding widget's rerun can close a newly opened popup. Reopen it after
    # that rerun, retrying only this reversible selection, never form submissions.
    for attempt in range(3):
        page.get_by_role("combobox", name=label, exact=True).click()
        try:
            page.get_by_role("option", name=value, exact=True).click(
                force=True, timeout=1000
            )
            return
        except BrowserTimeout:
            if attempt == 2:
                raise
            page.keyboard.press("Escape")


def test_directory_selection_filters_before_transfer_and_adds_tanks(page, tmp_path):
    tank = tmp_path / "TankA"
    block = tank / "Block-260616-131252"
    block.mkdir(parents=True)
    (block / "StoresListing.txt").write_text(LISTING)
    for suffix in ("tsq", "Tbk", "tNt"):
        (block / f"Block.{suffix}").write_bytes(b"synthetic header")
    for name in (
        "Block.tev",
        "Block.SEV",
        "Block.Tdx",
        "Block.tin",
        "video.mp4",
        "Notes.txt",
        "Other.StoresListing.txt",
    ):
        with (block / name).open("wb") as file:
            file.truncate(2 * 1024 * 1024)
    picker = page.locator(".st-key-tank_uploads")
    picker.locator("input[type=file]").set_input_files(str(tank))
    expect(page.get_by_text("Directories: TankA", exact=True)).to_be_visible()
    assert transfers(page) == {
        f"TankA/{block.name}/{name}"
        for name in ("StoresListing.txt", "Block.tsq", "Block.Tbk", "Block.tNt")
    }
    expect(picker.get_by_role("alert")).to_have_count(0)
    assert all(
        not chip.is_visible() for chip in picker.get_by_test_id("stFileChip").all()
    )
    expect(picker.get_by_role("button", name="Add files", exact=True)).to_be_visible()
    assert (
        page.get_by_text("Discovered stores", exact=True).evaluate(
            "element => element.closest('details').open"
        )
        is False
    )

    # A listing alone works, including mixed case and another block in the batch.
    second = tmp_path / "TankB" / block.name
    second.mkdir(parents=True)
    (second / "sToReSlIsTiNg.TXT").write_text(LISTING)
    picker.locator("input[type=file]").set_input_files(str(second.parent))
    expect(page.get_by_text("Directories: TankA, TankB", exact=True)).to_be_visible()
    assert transfers(page) == {
        f"TankA/{block.name}/{name}"
        for name in ("StoresListing.txt", "Block.tsq", "Block.Tbk", "Block.tNt")
    } | {f"TankB/{block.name}/sToReSlIsTiNg.TXT"}
    page.get_by_role("combobox", name="Recording block", exact=True).click()
    expect(
        page.get_by_role("option", name=f"TankB/{block.name}", exact=True)
    ).to_be_visible()
    page.keyboard.press("Escape")
    expect(
        page.get_by_text("Create a recording row to start your table.")
    ).to_be_visible()


def test_directory_drop_preserves_nested_paths_and_skips_nonmetadata_access(page):
    page.evaluate(
        """listing => {
        window.accessedDropFiles = [];
        const file = (name, content) => ({
            name, isFile: true, isDirectory: false,
            file(resolve) {
                window.accessedDropFiles.push(name);
                if (name.endsWith('.tev')) throw new Error('Accessed a waveform');
                resolve(new File([content], name));
            },
        });
        const directory = (name, children) => ({
            name, isDirectory: true, isFile: false,
            createReader() {
                let cursor = 0;
                return {readEntries(resolve) {
                    const batch = children.slice(cursor, cursor + 100);
                    cursor += 100;
                    resolve(batch);
                }};
            },
        });
        const root = directory('DroppedTank', [
            ...Array.from({length: 125}, (_, i) => file(`unused-${i}.tev`, '')),
            directory('Left', [file('StoresListing.txt', listing)]),
            directory('Nested', [
                directory('Right', [file('STORESLISTING.TXT', listing)]),
            ]),
            file('Notes.txt', 'ignored'),
        ]);
        const data = new DataTransfer();
        data.items.add(new File([''], 'DroppedTank'));
        // Model the FileSystemEntry API supplied by the browser for OS folder drops.
        const original = DataTransferItem.prototype.webkitGetAsEntry;
        DataTransferItem.prototype.webkitGetAsEntry = () => root;
        try {
            const target = document.querySelector(
                '.st-key-tank_uploads [data-testid=stFileUploaderDropzone]'
            );
            target.dispatchEvent(new DragEvent('drop', {
                bubbles: true, cancelable: true, dataTransfer: data,
            }));
        } finally {
            DataTransferItem.prototype.webkitGetAsEntry = original;
        }
    }""",
        LISTING,
    )
    expect(page.get_by_text("Directories: DroppedTank", exact=True)).to_be_visible()
    assert transfers(page) == {
        "DroppedTank/Left/StoresListing.txt",
        "DroppedTank/Nested/Right/STORESLISTING.TXT",
    }
    assert page.evaluate("window.accessedDropFiles") == [
        "StoresListing.txt",
        "STORESLISTING.TXT",
    ]
    expect(page.locator(".st-key-tank_uploads").get_by_role("alert")).to_have_count(0)


def test_metadata_size_errors_and_csv_restores_are_preserved(page, tmp_path):
    tank = tmp_path / "Oversized"
    tank.mkdir()
    with (tank / "Block.tsq").open("wb") as file:
        file.truncate(2 * 1024 * 1024)
    picker = page.locator(".st-key-tank_uploads")
    picker.locator("input[type=file]").set_input_files(str(tank))
    expect(picker.get_by_role("alert")).to_contain_text("1.0MB or smaller")
    assert not transfers(page)

    page.get_by_text("Restore saved assignments", exact=True).click()
    restore = page.locator(".st-key-restore_csv")
    restore.locator("input[type=file]").set_input_files(
        {
            "name": "assignments.csv",
            "mimeType": "text/csv",
            "buffer": b"row_id\n",
        }
    )
    expect(restore.get_by_test_id("stFileChipName")).to_be_visible()
    expect(restore.get_by_test_id("stFileChipName")).to_have_attribute(
        "title", "assignments.csv"
    )
    expect(
        page.get_by_role("button", name="Import assignments", exact=True)
    ).to_be_enabled()
    assert transfers(page) == {"assignments.csv"}


def test_assign_multiple_data_inputs_view_and_download(page, tmp_path):
    tank = tmp_path / "InputsTank"
    block = tank / "Block-260616-131252"
    block.mkdir(parents=True)
    (block / "StoresListing.txt").write_text(
        LISTING
        + "Object ID: Input - Data Input Stream\nStore ID: Inp_\nChannels: 3, 7\n"
    )
    page.locator(".st-key-tank_uploads input[type=file]").set_input_files(str(tank))
    expect(page.get_by_text("Directories: InputsTank", exact=True)).to_be_visible()
    page.get_by_role("textbox", name="Site ID", exact=True).fill("left")
    page.get_by_role("button", name="Create row", exact=True).click()
    expect(page.get_by_role("textbox", name="Site ID", exact=True)).to_have_value(
        "left"
    )
    expect(page.get_by_role("radio", name="Edit Existing", exact=True)).to_be_checked()
    choose_option(page, "Experimental signal store", "Wav1")
    page.get_by_text("Data streams", exact=True).click()
    choose_option(page, "Data stream store", "Wav1")
    expect(
        page.get_by_role("combobox", name="Data stream channel", exact=True)
    ).to_have_count(0)
    expect(
        page.get_by_role("spinbutton", name="Data stream channel", exact=True)
    ).to_have_count(0)
    for label, channel in (("opto_left", 3), ("opto_right", 7)):
        commit_text(page, "Data stream label", label)
        choose_option(page, "Data stream store", "Inp_")
        choose_option(page, "Data stream channel", str(channel))
        page.get_by_role("button", name="Add data stream", exact=True).click()
        expect(
            page.get_by_role("textbox", name="Data stream label", exact=True)
        ).to_have_value("")
    page.get_by_role("button", name="Save assignments", exact=True).click()
    expect(page.get_by_text("Assignments saved.", exact=True)).to_be_visible()
    page.get_by_text("Data Stream", exact=True).click()
    expect(
        page.get_by_text(
            "One row per labeled data stream. Recordings without data streams "
            "have blank input fields.",
            exact=True,
        )
    ).to_be_visible()
    with page.expect_download() as event:
        page.get_by_role("button", name="Download assignments CSV", exact=True).click()
    with Path(event.value.path()).open() as file:
        saved = list(csv.DictReader(file))
    assert len(saved) == 1
    assert saved[0]["block_path"] == f"InputsTank/{block.name}"
    assert json.loads(saved[0]["data_streams"]) == [
        {"label": "opto_left", "store": "Inp_", "channel": 3},
        {"label": "opto_right", "store": "Inp_", "channel": 7},
    ]
    assert saved[0]["assignment_status"] == "configured"
    page.screenshot(path=str(tmp_path / "data-stream-view.png"), full_page=True)


def test_3s_removal_requires_confirmation_and_keeps_other_sites(page, tmp_path):
    tank = tmp_path / "RemoveTank"
    block = tank / "Block-260616-131252"
    block.mkdir(parents=True)
    (block / "StoresListing.txt").write_text(LISTING)
    page.locator(".st-key-tank_uploads input[type=file]").set_input_files(str(tank))
    expect(page.get_by_text("Directories: RemoveTank", exact=True)).to_be_visible()
    for site in ("left", "right"):
        if site == "right":
            page.get_by_text("New", exact=True).click()
            expect(
                page.get_by_role("textbox", name="Site ID", exact=True)
            ).to_have_value("")
            expect(
                page.get_by_role("combobox", name="Recording row", exact=True)
            ).to_have_value("")
        page.get_by_role("textbox", name="Site ID", exact=True).fill(site)
        page.get_by_role("button", name="Create row", exact=True).click()
        expect(page.get_by_role("textbox", name="Site ID", exact=True)).to_have_value(
            "left" if site == "left" else ""
        )
        expect(
            page.get_by_role(
                "radio",
                name="Edit Existing" if site == "left" else "New",
                exact=True,
            )
        ).to_be_checked()
        if site == "right":
            expect(
                page.get_by_role("combobox", name="Recording row", exact=True)
            ).to_have_value("")
    page.get_by_text("Remove row", exact=True).click()
    expect(page.get_by_text("Remove 001 / right", exact=False)).to_be_visible()

    def download_rows():
        with page.expect_download() as event:
            page.get_by_role(
                "button", name="Download assignments CSV", exact=True
            ).click()
        with Path(event.value.path()).open() as file:
            return list(csv.DictReader(file))

    before = download_rows()
    assert len(before) == 2
    page.get_by_role("button", name="Confirm remove row", exact=True).click()
    expect(page.get_by_text("Recording row removed.", exact=True)).to_be_visible()
    expect(page.get_by_role("radio", name="New", exact=True)).to_be_checked()
    expect(
        page.get_by_role("button", name="Confirm remove row", exact=True)
    ).to_have_count(0)
    remaining = download_rows()
    assert len(remaining) == 1
    assert remaining[0]["site_id"] == "left"
    assert remaining[0]["row_id"] == before[0]["row_id"]


def test_delete_linked_group_preserves_recording_and_assignments(page, tmp_path):
    tank = tmp_path / "GroupTank"
    block = tank / "Block-260616-131252"
    block.mkdir(parents=True)
    (block / "StoresListing.txt").write_text(LISTING)
    page.locator(".st-key-tank_uploads input[type=file]").set_input_files(str(tank))
    expect(page.get_by_text("Directories: GroupTank", exact=True)).to_be_visible()
    page.get_by_role("textbox", name="Site ID", exact=True).fill("left")
    page.get_by_role("button", name="Create row", exact=True).click()
    expect(page.get_by_role("textbox", name="Site ID", exact=True)).to_have_value(
        "left"
    )
    expect(page.get_by_role("radio", name="Edit Existing", exact=True)).to_be_checked()
    choose_option(page, "Experimental signal store", "Wav1")
    page.get_by_role("textbox", name="New group name", exact=True).fill("Input rig")
    page.get_by_role("button", name="Add Group", exact=True).click()
    expect(
        page.get_by_role("button", name="Save group assignments", exact=True)
    ).to_be_visible()

    def download_row():
        with page.expect_download() as event:
            page.get_by_role(
                "button", name="Download assignments CSV", exact=True
            ).click()
        with Path(event.value.path()).open() as file:
            rows = list(csv.DictReader(file))
        assert len(rows) == 1
        return rows[0]

    before = download_row()
    assert before["assignment_group"] == "Input rig"
    expect(
        page.get_by_text(
            "Created group 'Input rig' with these assignments.",
            exact=True,
        )
    ).to_have_count(0)
    page.get_by_text("Delete group", exact=True).click()
    choose_option(page, "Group to delete", "Input rig")
    expect(
        page.get_by_text("1 linked recording(s) will become", exact=False)
    ).to_be_visible()
    page.get_by_role("button", name="Confirm delete group", exact=True).click()
    expect(page.get_by_text("Deleted group 'Input rig'.", exact=False)).to_be_visible()
    expect(
        page.get_by_role("button", name="Save assignments", exact=True)
    ).to_be_visible()
    after = download_row()
    assert after.pop("assignment_group") == ""
    before.pop("assignment_group")
    assert after == before
    expect(page.get_by_text("Delete group", exact=True)).to_have_count(0)


def test_batch_prefills_uploaded_tanks_and_approves_for_export(page, tmp_path):
    first = tmp_path / "BatchA" / "Block-260616-131252"
    second = tmp_path / "BatchB" / "Block-260617-101530"
    for block, subject in ((first, "001"), (second, "002")):
        block.mkdir(parents=True)
        (block / "StoresListing.txt").write_text(LISTING.replace("001", subject))
    picker = page.locator(".st-key-tank_uploads input[type=file]")
    picker.set_input_files(str(first.parent))
    expect(page.get_by_text("Directories: BatchA", exact=True)).to_be_visible()
    page.get_by_role("textbox", name="Site ID", exact=True).fill("left")
    page.get_by_role("button", name="Create row", exact=True).click()
    choose_option(page, "Experimental signal store", "Wav1")
    page.get_by_role("textbox", name="New group name", exact=True).fill("Shared rig")
    page.get_by_role("button", name="Add Group", exact=True).click()
    expect(
        page.get_by_role("button", name="Approve batch", exact=True)
    ).not_to_be_visible()
    page.locator("summary").filter(has_text="Batch").click()
    expect(page.get_by_role("button", name="Approve batch", exact=True)).to_be_visible()
    picker.set_input_files(str(second.parent))
    expect(page.get_by_text("Directories: BatchA, BatchB", exact=True)).to_be_visible()
    batch = page.get_by_test_id("stExpander").filter(
        has=page.locator("summary").filter(has_text="Batch")
    )
    expect(batch.get_by_test_id("stDataFrame")).to_be_visible()
    batch.screenshot(path=str(tmp_path / "batch-prefill.png"))
    page.get_by_role("button", name="Approve batch", exact=True).click()
    expect(page.get_by_text("Approved 2 recording(s).", exact=False)).to_be_visible()
    with page.expect_download() as event:
        page.get_by_role("button", name="Download assignments CSV", exact=True).click()
    with Path(event.value.path()).open() as file:
        rows = list(csv.DictReader(file))
    assert [row["subject_id"] for row in rows] == ["001", "002"]
    assert [row["site_id"] for row in rows] == ["left", "left"]
    assert [row["assignment_group"] for row in rows] == ["Shared rig", "Shared rig"]
    assert [row["session_datetime"] for row in rows] == [
        "2026-06-16T13:12:00",
        "2026-06-17T10:15:00",
    ]
    assert all(row["assignment_status"] == "configured" for row in rows)
    expect(
        page.get_by_role("button", name="Approve batch", exact=True)
    ).to_be_disabled()


def test_epoc_times_from_uploaded_index_without_waveforms(
    page, tmp_path, paired_epoc_index
):
    tank = tmp_path / "EpocTank"
    block = tank / "Block-260616-131252"
    block.mkdir(parents=True)
    (block / "StoresListing.txt").write_text(
        "Subject : 001\nObject ID : Camera - Epoch Event Storage\nStore ID : Cam1\n"
    )
    (block / "Block.tsq").write_bytes(paired_epoc_index)
    page.locator(".st-key-tank_uploads input[type=file]").set_input_files(str(tank))
    expect(page.get_by_text("Directories: EpocTank", exact=True)).to_be_visible()
    expect(
        page.get_by_role("heading", name="Epoc event times", exact=True)
    ).to_have_count(0)
    page.get_by_role("textbox", name="Site ID", exact=True).fill("left")
    page.get_by_role("button", name="Create row", exact=True).click()
    page.locator("summary").filter(has_text="Timebases").click()
    page.get_by_text("Epoc", exact=True).click()
    expect(
        page.get_by_role("heading", name="Epoc event times", exact=True)
    ).to_have_count(0)
    choose_option(page, "Timebase epoc store", "Cam1")
    expect(
        page.get_by_role("heading", name="Epoc event times", exact=True)
    ).to_be_visible()
    expect(
        page.get_by_role("combobox", name="Timebase epoc store", exact=True)
    ).to_have_value("Cam1")
    timebases = (
        page.get_by_test_id("stExpander")
        .filter(has=page.locator("summary").filter(has_text="Timebases"))
        .last
    )
    expect(timebases.get_by_test_id("stDataFrame")).to_have_count(1)
    timebases.screenshot(path=str(tmp_path / "epoc-times.png"))
    assert transfers(page) == {
        f"EpocTank/{block.name}/StoresListing.txt",
        f"EpocTank/{block.name}/Block.tsq",
    }
    page.get_by_text("Stream", exact=True).click()
    expect(
        page.get_by_role("heading", name="Epoc event times", exact=True)
    ).to_have_count(0)
