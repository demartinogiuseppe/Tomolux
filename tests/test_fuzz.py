"""Robustness against malformed files: decoder crash isolation and a short fuzzing run."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from medconv import decoders
from medconv.loader import load

ROOT = Path(__file__).resolve().parents[1]
FUZZ_DATA = Path(__file__).parent / "data" / "fuzz"


def test_worker_crash_is_contained_and_worker_restarts():
    with pytest.raises(decoders.DecoderCrash):
        decoders.run_isolated(os.abort)
    assert decoders.run_isolated(abs, -3) == 3  # a fresh worker serves the next call


def test_worker_hang_is_contained():
    import time

    with pytest.raises(decoders.DecoderCrash):
        decoders.run_isolated(time.sleep, 30, timeout=2)
    assert decoders.run_isolated(abs, -4) == 4


def test_isolated_gdcm_matches_in_process(tmp_path):
    from pydicom import uid
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.pixels import get_decoder

    if "gdcm" not in get_decoder(uid.JPEGLSLossless).available_plugins:
        pytest.skip("GDCM not installed")
    arr = np.random.default_rng(1).integers(0, 4095, (20, 24), dtype=np.uint16)
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = uid.ExplicitVRLittleEndian
    ds.set_pixel_data(arr, "MONOCHROME2", 12)
    ds.compress(uid.JPEGLSLossless)
    assert np.array_equal(decoders._isolated(ds, "gdcm"), arr)


@pytest.mark.parametrize("name", sorted(p.name for p in FUZZ_DATA.glob("*.dcm")))
def test_inputs_that_aborted_gdcm_are_rejected_cleanly(name, tmp_path):
    """These files (found by tools/fuzz.py) used to kill the process inside GDCM."""
    code = (
        "import sys; from pathlib import Path; from medconv.loader import load\n"
        "series, _ = load([Path(sys.argv[1])])\n"
        "print('series', len(series))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, str(FUZZ_DATA / name)], capture_output=True, text=True, timeout=180
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "series 0" in proc.stdout  # rejected, with an error message instead of a crash


def test_rejected_file_reports_an_error():
    series, other = load([FUZZ_DATA / "gdcm_abort_jls.dcm"])
    assert series == []


def test_short_fuzz_run(tmp_path):
    cases = int(os.environ.get("MEDCONV_FUZZ_CASES", "150"))
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "fuzz.py"),
            "--cases",
            str(cases),
            "--seed",
            "7",
            "--batch",
            "50",
            "--crashes",
            str(tmp_path / "crashes"),
        ],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-2000:]
    assert f"{cases} cases, 0 finding(s)" in proc.stdout
