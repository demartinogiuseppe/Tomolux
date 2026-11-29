# Security

## Threat model

Tomolux runs locally and has no network code. The realistic attacker is a **malicious
or malformed input file**: an exam CD, a file downloaded from the internet, or a colleague's
export. Untrusted input passes through file names, DICOM strings, header formats that
reference other files, video containers and native image decoders.

## Review of November 2026: findings and fixes

| # | Issue | Impact | Fix | Test |
|---|---|---|---|---|
| 1 | **Path traversal on export**: the DICOM `Modality` string was used in output file names (`../../../x`) | A crafted DICOM could create files outside the output folder (name ending in `_S000_<hash>.png`; no overwrite of existing names) | Labels are sanitised (`safe_name`); every output path is checked to stay inside the output folder (`output_path`) | `test_dicom_strings_cannot_escape_output_dir`, `test_export_rejects_unsafe_label…` |
| 2 | **Arbitrary local file read**: Interfile `name of data file`, MetaImage `ElementDataFile`, NRRD `data file` could point anywhere (`/home/user/.ssh/…`) | Contents of a private file shown as an image, then possibly exported and shared | Data files must resolve (symlinks followed) to regular files inside the header's folder; `LIST` and pattern references are checked too | `test_interfile_*`, `test_itk_headers_*`, `test_contained_file_rules` |
| 3 | **MINC (HDF5) external storage** can reference arbitrary files | Same as 2 | MINC support removed | — |
| 4 | **ffmpeg input hardening**: playlists (HLS), concat lists and network protocols are classic ffmpeg file-read/SSRF vectors | Blocked by ffmpeg's own defaults in tests, but defaults change between versions | Every ffmpeg input uses `-protocol_whitelist file,pipe` and a `-format_whitelist` of video demuxers | `test_ffmpeg_refuses_playlists_and_concat…` |
| 5 | **Memory exhaustion**: header dimensions (Rows×Columns×Frames, NIfTI/ITK sizes) are attacker-controlled | Crash or freeze | Size checked before decoding (default 4 GiB, `TOMOLUX_MAX_MEMORY_MB`); Interfile data must be a regular file (no `/dev/zero`) | `test_memory_limit` |
| 6 | **Terminal escape injection**: warnings quoted file names / DICOM text | Spoofed terminal output | Control characters are stripped from printed text | `test_printable_strips_terminal_escapes` |
| 7 | **Qt rich text**: error dialogs auto-detected HTML in messages that quote file contents | Misleading dialogs | Message boxes are plain text | — |
| 8 | **Salt on the command line** is visible in shell history / process list | Weakens pseudonymisation | `TOMOLUX_SALT` environment variable; random salt by default | `test_cli_anonymize_random_salt…` |

Already in place before the review:
- the extracted video temp folder is private (0700) and deleted at exit;
- ffmpeg is called with argument lists, never a shell;
- no `eval`, YAML loading or `pickle` of external data (the isolated decoder worker
  exchanges pickled arrays only with Tomolux's own child process);
- no recent-file history or paths are written to disk; only three preferences are stored.

## Fuzzing

`tools/fuzz.py` generates valid files of every supported format (DICOM uncompressed, RLE,
JPEG-LS, JPEG 2000, multi-frame, ultrasound with regions and overlays; NIfTI, NRRD, MHA,
MHD, Interfile), mutates them (bit flips, special values such as `0xFFFF` lengths,
truncation, duplicated and inserted bytes) and loads, renders and exports each one in a
child process with a memory cap and a per-case time limit. Rejecting a file with a Python
exception is fine; a native crash, a hang or a runaway allocation is a finding, and the
input is saved in `fuzz-crashes/`.

    python tools/fuzz.py --minutes 10
    python tools/fuzz.py --replay fuzz-crashes/

- every test run includes a short fixed-seed session (`tests/test_fuzz.py`,
  `TOMOLUX_FUZZ_CASES`, default 150 cases);
- `.github/workflows/fuzz.yml` fuzzes for 40 minutes every week and on demand, and keeps
  crashing inputs as an artifact.

**Finding of November 2026.** Within the first 40,000 cases, malformed JPEG-LS and JPEG
2000 streams made **GDCM abort the process** (an uncaught C++ exception ends in
`std::terminate`), which would close the viewer without a message. pydicom tries GDCM
after the other decoders have failed, so any corrupt compressed file could reach it.
Fix (`tomolux/decoders.py`): the in-process decoders (pylibjpeg, pyjpegls) are tried
first; GDCM, the last resort, runs in a separate worker process. If the worker crashes or
does not answer within 120 s, the file is rejected with an error and a new worker serves
the next file. The inputs are kept as regression tests (`tests/data/fuzz/`). The
standalone apps call `multiprocessing.freeze_support()`, and `tomolux selftest` checks
that the worker starts inside the bundle.

## Review of 22 November 2026 (licence-clean apps)

- **libjpeg-turbo path** (12-bit and lossless JPEG through imagecodecs): the JPEG frame
  header is read before decoding and must match the dataset's Rows/Columns, so a stream
  that promises a huge image is rejected before the decoder allocates memory for it.
  Fuzz corpus extended with 12-bit lossy and lossless seeds.
- **ffmpeg** is now built from source with `--disable-network --disable-autodetect`: only
  native codecs plus x264/x265, no network protocols at all (on top of the
  `-protocol_whitelist file,pipe` and the demuxer whitelist Tomolux passes).
- **Licence tooling** (`packaging/fetch_third_party.py`, CI only) never writes archive
  members outside its output folder (no `..` or absolute paths).
- **End-to-end check of every built app** in CI (`tools/e2e_app.py`): conversions,
  lossless round trip, burned-in text removal and anonymization are verified with the
  executable that is shipped, not only with the source tree.
- `pip-audit`: no known vulnerabilities in the Python dependencies.

## Residual risks

- **Native decoders** (OpenJPEG, GDCM, CharLS, libjpeg, ffmpeg, Qt) are written in C/C++.
  A memory-safety bug in them can be triggered by a crafted file; fuzzing finds crashes,
  not every silent memory corruption. GDCM is isolated in its own process (see above);
  the other decoders run in-process. Keep dependencies
  updated (`pip install -U ...`) and run `pip-audit` from time to time. The audit of
  21 Nov 2026 found no known vulnerabilities.
- **Deflated DICOM** (transfer syntax 1.2.840.10008.1.2.1.99) is inflated fully by pydicom,
  so a small file can still use a lot of memory before the pixel-size check runs.
  This is denial of service only.
- **OpenSSL 1.1.1 inside the python-gdcm wheels.** That OpenSSL version is out of support
  and has known vulnerabilities. GDCM uses it only for DICOM encryption (CMS), which Tomolux
  never calls, and GDCM itself runs in a separate worker process; network code is not
  involved. It goes away when python-gdcm ships wheels with a current OpenSSL.
- **Dependencies are pinned by version** (`packaging/constraints.txt`) but not by hash.

## Reporting

This is a personal project: open a private security advisory on the GitHub repository.
