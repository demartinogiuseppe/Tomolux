# Security

## Threat model

medconv runs locally and has no network code. The realistic attacker is a **malicious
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
| 5 | **Memory exhaustion**: header dimensions (Rows×Columns×Frames, NIfTI/ITK sizes) are attacker-controlled | Crash or freeze | Size checked before decoding (default 4 GiB, `MEDCONV_MAX_MEMORY_MB`); Interfile data must be a regular file (no `/dev/zero`) | `test_memory_limit` |
| 6 | **Terminal escape injection**: warnings quoted file names / DICOM text | Spoofed terminal output | Control characters are stripped from printed text | `test_printable_strips_terminal_escapes` |
| 7 | **Qt rich text**: error dialogs auto-detected HTML in messages that quote file contents | Misleading dialogs | Message boxes are plain text | — |
| 8 | **Salt on the command line** is visible in shell history / process list | Weakens pseudonymisation | `MEDCONV_SALT` environment variable; random salt by default | `test_cli_anonymize_random_salt…` |

Already in place before the review:
- the extracted video temp folder is private (0700) and deleted at exit;
- ffmpeg is called with argument lists, never a shell;
- no `eval`, `pickle` or YAML loading;
- no recent-file history or paths are written to disk; only three preferences are stored.

## Residual risks

- **Native decoders** (OpenJPEG, GDCM, CharLS, libjpeg, ffmpeg, Qt) are written in C/C++.
  A memory-safety bug in them can be triggered by a crafted file. Keep dependencies
  updated (`pip install -U ...`) and run `pip-audit` from time to time. The audit of
  21 Nov 2026 found no known vulnerabilities.
- **Deflated DICOM** (transfer syntax 1.2.840.10008.1.2.1.99) is inflated fully by pydicom,
  so a small file can still use a lot of memory before the pixel-size check runs.
  This is denial of service only.
- **Dependencies are not pinned with hashes.** Before distributing a packaged build,
  generate a lock file with hashes (e.g. `pip-compile --generate-hashes`).

## Reporting

This is a personal project: open a private security advisory on the GitHub repository.
