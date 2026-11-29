"""Mutation fuzzing of medconv's file readers.

    python tools/fuzz.py --minutes 5            # fuzz for 5 minutes
    python tools/fuzz.py --cases 300 --seed 1   # a fixed number of cases (reproducible)
    python tools/fuzz.py --replay fuzz-crashes/  # re-run saved crashing inputs

Valid files of every supported format are generated, then mutated (bit flips, special
bytes, truncation, duplicated or inserted chunks). Each batch runs in a child process
with a time and memory limit; the reader must either load the file or reject it with a
Python exception. A native crash, a hang or a runaway allocation is a finding: the
input is isolated, saved under ``fuzz-crashes/`` and the run fails.
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CASE_TIMEOUT = 20  # seconds per case in the worker
SPECIAL = [0x00, 0xFF, 0x7F, 0x80, 0x01, 0xFE]


# --------------------------------------------------------------------------- seed corpus


def make_corpus(folder: Path) -> list[Path]:
    """Small valid files of every format medconv reads (synthetic data only)."""
    import nibabel as nib
    import numpy as np
    import SimpleITK as sitk
    from pydicom import uid
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.sequence import Sequence

    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    files: list[Path] = []

    def dicom(name, arr, photometric="MONOCHROME2", bits=12, ts=None, modality="CT", extra=None):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = uid.UID("1.2.840.10008.5.1.4.1.1.7")
        meta.MediaStorageSOPInstanceUID = uid.generate_uid()
        meta.TransferSyntaxUID = uid.ExplicitVRLittleEndian
        ds = Dataset()
        ds.file_meta = meta
        ds.SOPClassUID, ds.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
        ds.SeriesInstanceUID, ds.StudyInstanceUID = uid.generate_uid(), uid.generate_uid()
        ds.Modality = modality
        ds.set_pixel_data(arr, photometric, bits)
        ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, 0]
        ds.PixelSpacing = [0.5, 0.5]
        ds.WindowCenter, ds.WindowWidth = 40, 400
        if extra:
            extra(ds)
        if ts is not None:
            try:
                ds.compress(ts)
            except RuntimeError:  # encoder not available for this image: skip this seed
                return
        path = folder / name
        ds.save_as(path, enforce_file_format=True)
        files.append(path)

    gray = rng.integers(0, 4095, (24, 32), dtype=np.uint16)
    dicom("plain.dcm", gray)
    dicom("rle.dcm", gray, ts=uid.RLELossless)
    dicom("jls.dcm", gray, ts=uid.JPEGLSLossless)
    dicom("j2k.dcm", rng.integers(0, 4095, (64, 64), dtype=np.uint16), ts=uid.JPEG2000Lossless)
    dicom("multi.dcm", rng.integers(0, 4095, (4, 16, 20), dtype=np.uint16))

    def jpeg(ts, **kwargs):  # 12-bit JPEG streams (libjpeg-turbo through imagecodecs)
        def apply(ds):
            import imagecodecs
            from pydicom.encaps import encapsulate

            ds.PixelData = encapsulate([imagecodecs.jpeg8_encode(ds.pixel_array, bitspersample=12, **kwargs)])
            ds["PixelData"].is_undefined_length = True
            ds.file_meta.TransferSyntaxUID = ts

        return apply

    smooth = (np.add.outer(np.arange(48), np.arange(64)) * 30 % 4096).astype(np.uint16)
    dicom("jll.dcm", smooth, extra=jpeg(uid.JPEGLosslessSV1, lossless=True))
    dicom("jext.dcm", smooth, extra=jpeg(uid.JPEGExtended12Bit, level=90))

    def regions(ds):
        item = Dataset()
        item.RegionSpatialFormat, item.RegionDataType, item.RegionFlags = 1, 1, 0
        item.RegionLocationMinX0, item.RegionLocationMinY0 = 2, 2
        item.RegionLocationMaxX1, item.RegionLocationMaxY1 = 20, 12
        item.PhysicalUnitsXDirection = item.PhysicalUnitsYDirection = 3
        item.PhysicalDeltaX = item.PhysicalDeltaY = 0.02
        ds.SequenceOfUltrasoundRegions = Sequence([item])
        ds.add_new(0x60000010, "US", 16)
        ds.add_new(0x60000011, "US", 24)
        ds.add_new(0x60000040, "CS", "G")
        ds.add_new(0x60000050, "SS", [1, 1])
        ds.add_new(0x60000100, "US", 1)
        ds.add_new(0x60000102, "US", 0)
        ds.add_new(0x60003000, "OW", bytes(48))

    dicom("us.dcm", rng.integers(0, 255, (3, 16, 24, 3), dtype=np.uint8), "RGB", 8, modality="US", extra=regions)

    vol = rng.normal(0, 1, (6, 7, 5)).astype(np.float32)
    nib.save(nib.Nifti1Image(vol, np.eye(4)), folder / "v.nii")
    files.append(folder / "v.nii")
    img = sitk.GetImageFromArray(rng.integers(0, 100, (4, 6, 5)).astype(np.int16))
    for ext in (".nrrd", ".mha"):
        sitk.WriteImage(img, str(folder / f"v{ext}"))
        files.append(folder / f"v{ext}")
    (folder / "m.raw").write_bytes(bytes(range(30)))
    (folder / "m.mhd").write_text(
        "ObjectType = Image\nNDims = 2\nDimSize = 6 5\nElementType = MET_UCHAR\nElementDataFile = m.raw\n"
    )
    files.append(folder / "m.mhd")
    (folder / "i.i33").write_bytes(rng.integers(0, 255, 4 * 6 * 2, dtype=np.uint8).tobytes())
    (folder / "i.hv").write_text(
        "!INTERFILE :=\n!name of data file := i.i33\n!matrix size [1] := 4\n!matrix size [2] := 6\n"
        "!number format := unsigned integer\n!number of bytes per pixel := 1\n!total number of images := 2\n"
        "!type of data := Dynamic\nimage duration (sec) := 0.5\n"
    )
    files.append(folder / "i.hv")
    ecat = Path(nib.__file__).parent / "tests" / "data" / "tinypet.v"  # ECAT 7 sample shipped with nibabel
    if ecat.is_file():
        (folder / "e.v").write_bytes(ecat.read_bytes())
        files.append(folder / "e.v")
    return files


# --------------------------------------------------------------------------- mutations


def mutate(data: bytes, rnd: random.Random) -> bytes:
    buf = bytearray(data)
    for _ in range(rnd.randint(1, 4)):
        if not buf:
            break
        op = rnd.random()
        pos = rnd.randrange(len(buf))
        if op < 0.35:  # bit flip
            buf[pos] ^= 1 << rnd.randrange(8)
        elif op < 0.6:  # special byte(s), e.g. huge lengths
            for k in range(rnd.choice((1, 2, 4))):
                if pos + k < len(buf):
                    buf[pos + k] = rnd.choice(SPECIAL)
        elif op < 0.7:  # truncate
            del buf[pos:]
        elif op < 0.85:  # duplicate a chunk
            n = rnd.randint(1, 64)
            buf[pos:pos] = buf[pos : pos + n]
        else:  # insert random bytes
            buf[pos:pos] = bytes(rnd.randrange(256) for _ in range(rnd.randint(1, 16)))
    return bytes(buf)


# --------------------------------------------------------------------------- worker


def run_case(path: Path, outdir: Path) -> None:
    """Load, render and export one file; Python exceptions are acceptable outcomes."""
    import warnings

    from medconv.export import export_series
    from medconv.loader import load
    from medconv.render import render_frame

    warnings.simplefilter("ignore")
    try:
        series, _ = load([path.parent] if path.suffix in (".i33", ".raw") else [path])
    except Exception:  # noqa: BLE001
        return
    for s in series[:3]:
        try:
            render_frame(s, 0, mask=True)
            export_series(s, outdir, ["png", "nii", "interfile"], depth="8")
        except Exception:  # noqa: BLE001 - rejected cleanly
            pass


def worker(case_dir: Path) -> int:
    """Run every case folder in ``case_dir``; a native crash ends the process."""
    import signal

    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError()))
    for case in sorted(p for p in case_dir.iterdir() if p.is_dir()):
        (case_dir / "current").write_text(case.name)
        target = next((p for p in case.iterdir() if p.name.startswith("target")), None)
        if target is None:
            continue
        real = case / target.name.removeprefix("target_")
        target.rename(real)
        out = case / "out"
        if hasattr(signal, "alarm"):
            signal.alarm(CASE_TIMEOUT)
        try:
            run_case(real, out)
        except TimeoutError:
            print(f"HANG {case.name}", flush=True)
            return 3
        finally:
            if hasattr(signal, "alarm"):
                signal.alarm(0)
        shutil.rmtree(out, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------- driver


def build_case(case: Path, seed: Path, corpus: Path, data: bytes) -> None:
    """A case folder holds the mutated file and, untouched, the companion files it needs."""
    case.mkdir(parents=True)
    for f in corpus.iterdir():
        if f.is_file() and f.suffix in (".raw", ".i33") and f != seed:
            shutil.copy(f, case / f.name)
    (case / f"target_{seed.name}").write_bytes(data)


def run_batch(cases: Path, timeout: float) -> tuple[int, str]:
    env = {**os.environ, "MEDCONV_MAX_MEMORY_MB": "512", "QT_QPA_PLATFORM": "offscreen"}
    try:
        proc = subprocess.run(
            [sys.executable, __file__, "--worker", str(cases)], capture_output=True, text=True, timeout=timeout, env=env
        )
        return proc.returncode, proc.stdout + proc.stderr[-2000:]
    except subprocess.TimeoutExpired:
        return -999, "batch timeout"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=0)
    ap.add_argument("--cases", type=int, default=200)
    ap.add_argument("--batch", type=int, default=50)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--crashes", type=Path, default=Path("fuzz-crashes"))
    ap.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--replay", type=Path)
    args = ap.parse_args()
    if args.worker:
        return worker(args.worker)

    tmp = Path(tempfile.mkdtemp(prefix="medconv_fuzz_"))
    corpus_dir = tmp / "corpus"
    seeds = make_corpus(corpus_dir)
    rnd = random.Random(args.seed if args.seed is not None else time.time_ns())
    deadline = time.time() + args.minutes * 60 if args.minutes else None
    total = findings = 0
    try:
        if args.replay:
            inputs = sorted(p for p in args.replay.rglob("*") if p.is_file())
            batch = tmp / "replay"
            for i, p in enumerate(inputs):
                build_case(batch / f"{i:06d}", p, corpus_dir, p.read_bytes())
            code, out = run_batch(batch, timeout=CASE_TIMEOUT * (len(inputs) + 2))
            print(f"replayed {len(inputs)} input(s): exit {code}\n{out}")
            return 0 if code == 0 else 1
        n_batch = 0
        while (deadline and time.time() < deadline) or (not deadline and total < args.cases):
            n_batch += 1
            batch = tmp / f"batch{n_batch}"
            size = args.batch if deadline else min(args.batch, args.cases - total)
            originals = {}
            for i in range(size):
                seed = rnd.choice(seeds)
                data = mutate(seed.read_bytes(), rnd)
                name = f"{i:06d}"
                build_case(batch / name, seed, corpus_dir, data)
                originals[name] = (seed.name, data)
            code, out = run_batch(batch, timeout=CASE_TIMEOUT * size + 60)
            total += size
            if code != 0:
                current = (batch / "current").read_text() if (batch / "current").exists() else ""
                findings += 1
                args.crashes.mkdir(parents=True, exist_ok=True)
                seed_name, data = originals.get(current, ("unknown", b""))
                dst = args.crashes / f"crash_{int(time.time())}_{current}_{seed_name}"
                dst.write_bytes(data)
                print(f"FINDING exit={code} seed={seed_name} saved={dst}\n{out[-1500:]}", flush=True)
            shutil.rmtree(batch, ignore_errors=True)
            print(f"{total} cases, {findings} finding(s)", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
