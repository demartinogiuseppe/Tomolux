# Changelog

All notable changes to Tomolux (named medconv up to 0.2.2). The format follows [Keep a Changelog](https://keepachangelog.com/)
and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `tools/demo_video_public.py`: demo video on real, openly licensed exams from the NCI
  Imaging Data Commons (CC BY 3.0/4.0, already de-identified, not stored in the
  repository), ending with the attribution the licences require.

### Changed
- imageio-ffmpeg 0.8.2, packaging 26.4; GitHub Actions cache v6. Qt is no longer
  updated by Dependabot (PySide6 and shiboken6 must move together).

## [0.3.1] - 2026-11-29

### Added
- **Display window in NIfTI and Analyze files**: the series' stored window (e.g. CT
  C 40 / W 400) is written as the standard display range `cal_min`/`cal_max`
  (here -160 … 240), so the file opens with the same contrast in Tomolux and in viewers
  that use these fields. Tomolux also uses `cal_min`/`cal_max` of NIfTI/Analyze files made
  elsewhere as their initial window. The voxel values are unchanged.

### Changed
- README and manuals put teaching first (lessons, talks, courses, outreach), with a
  three-step guide to a teaching case.
- `tools/demo_video.py` records a short demo of the player from synthetic data only
  (CT phantom, ultrasound clip with a made-up name), in Italian or English.

## [0.3.0] - 2026-11-29

### Changed
- **New name: Tomolux — medical image viewer and converter** (formerly *medconv*), to keep
  clear of the similarly named (X)MedCon/`medcon`. The commands are now `tomolux` and
  `tomolux-view`, the Python package `tomolux`, environment variables start with
  `TOMOLUX_` (e.g. `TOMOLUX_MAX_MEMORY_MB`), and the release archives are
  `tomolux-<system>.zip/.tar.gz`. On first start the player keeps the preferences of
  medconv 0.2.x (including the accepted terms); saved profiles and the watch-folder
  memory (`.medconv_watch.json`) are taken over too.

### Added
- **Volume files for research software**: formats `nii` (NIfTI-1, `.nii.gz`), `nrrd`,
  `mha` (MetaImage), `analyze` (Analyze 7.5) and `interfile` (Interfile 3.3), in the command
  line and in the player's export dialog (*Volume files*). They hold the original values
  (integers when exact, otherwise 32-bit float) and, for NIfTI/NRRD/MetaImage, the exact
  geometry: origin, direction cosines and slice step from the DICOM positions, oblique
  planes and gantry tilt included. Cine loops are written as 4D files. Analyze and
  Interfile keep the spacing only, with a message.
- **ECAT 7** input (PET `.v` image files, through nibabel); dynamic studies give a volume
  and a time cine.
- DICOM series now record the volume origin and slice step; NIfTI and ITK inputs keep
  their real direction cosines (oblique volumes get the right orientation letters).

### Safety
- Volume files carry no patient data (checked by tests on files with a patient name) and
  state "not for diagnostic use". Series that are not one evenly spaced stack (several
  volumes at the same positions, missing slices), colour images, videos and reformatted
  planes are skipped with a message instead of being written with a wrong geometry.
- Checked against dcm2niix on real CT, MR and PET exams: identical values (PET within
  float32 precision; lossy 12-bit JPEG ±1 between decoders) and identical voxel positions.
- Written from the public format specifications with nibabel (MIT) and SimpleITK
  (Apache-2.0); no code of other converters is used. No new dependency.

### Security
- ECAT files are checked before nibabel reads them: a matrix list that loops or points
  outside the file (which made the reader run out of memory) and headers declaring more
  voxels than the file holds are refused. Found by a targeted fuzzing run; regression test
  added. ECAT and volume export are part of `tools/fuzz.py`.

## [0.2.2] - 2026-11-22

### Added
- **Terms of use** (`DISCLAIMER.md`, Italian `docs/DISCLAIMER.it.md`): not a medical device
  and not for diagnostic or clinical use; provided "as is" without warranty; no liability,
  to the extent permitted by law, for use, improper use, bugs or incomplete anonymization;
  the user's responsibilities. The player asks to accept them at first start (it quits
  otherwise) and repeats them in About; the command line states them in `--help`,
  `--version` and the new `medconv terms`. Translated into the five languages.
- **End-to-end test of every built app** in CI (`tools/e2e_app.py`): conversions with the
  shipped executable, videos decoded with the bundled ffmpeg, lossless round trip, removal
  of burned-in ultrasound text, clean anonymized DICOM.

### Security
- 12-bit and lossless JPEG: the frame header must match the image size before decoding,
  so a file promising a huge image is rejected before memory is allocated.
- Licence tooling never writes archive members outside its folder.
- Re-checked: 76 conversions of 18 real exams (9,446 output files verified), a 6-minute
  fuzzing run (22,640 corrupted files, no finding), pip-audit clean.

## [0.2.1] - 2026-11-22

Licence review of the standalone apps before making the project public. Releases
v0.1.0 and v0.2.0 were withdrawn: their apps lacked several licence notices and
combined a GPL decoder with OpenSSL 1.1.1 in one process.

### Changed
- **No GPL code inside the app.** 12-bit JPEG Extended and JPEG Lossless are decoded with
  libjpeg-turbo (imagecodecs, BSD) instead of the GPL-3.0 libjpeg 9; on real CTs lossless
  results are identical and 12-bit lossy ones within +-2 (normal between decoders). The
  `[jpeg12]` extra is gone.
- **ffmpeg built from source** (`packaging/ffmpeg/build.sh`: ffmpeg 9.0.2 with only its
  native codecs, x264 and x265 10-bit; GPL-2.0-or-later), run as a separate program.
- **Every release carries the corresponding source** of the (L)GPL components: the exact
  ffmpeg/x264/x265 sources with the build script, and the Qt and Qt for Python sources.
- **Complete licence notices in each app**: Python, Qt with the attributions of its
  third-party code, PySide6, ICU, ITK, GDCM with OpenSSL, libjpeg-turbo, CharLS,
  pyjpegls, ffmpeg, x264, x265, and on Linux the system libraries included.
- Linux app: no GTK theme plugin and none of the ~50 libraries only it needed; common LGPL
  system libraries (GLib, D-Bus, systemd, libgcrypt) are used from the system. Smaller
  download (Linux 179 MB, Windows 115 MB, macOS 108 MB).
- The apps are built from exact package versions (`packaging/constraints.txt`).
- macOS category "Utilities" instead of "Medical"; DICOM® trademark notice; notes on
  H.264/HEVC patents (`THIRD_PARTY_NOTICES.md`, `docs/LEGAL.md`).


## [0.2.0] - 2026-11-22 [withdrawn]

Tested on real exams from the NCI Imaging Data Commons (CT, MR, PET, NM, ultrasound,
mammography, radiography, angiography, fluoroscopy; JPEG 2000, JPEG Lossless, 12-bit JPEG,
Big Endian; a 1004-slice CT). Apps for Windows (x64), macOS (Apple Silicon) and Linux (x64).

### Added
- **Player layouts**: side-by-side comparison of two series with linked scrolling, and a
  three-plane MPR view (axial, coronal, sagittal) with a linked crosshair (Ctrl+1/2/3).
- **DICOM tag browser** (Ctrl+T, `medconv tags`): every attribute of the current file,
  with identifying values (names, dates, IDs, UIDs, private tags) hidden by default.
- **Manual masks** for burned-in text: draw rectangles in the player (M) or pass
  `--mask x,y,w,h`; applied to exports and written into the pixels when anonymizing.
- **Export annotations**: scale bar and orientation letters (`--annotate`).
- **Contact sheets** as PNG or a multi-page PDF (`sheet`, `pdf` formats).
- **Colour maps** (hot, hot iron, viridis, rainbow), **thick-slab projections**
  (MIP, MinIP, average; `--slab mip:10`, `mip:all`) and **DICOM overlay planes** (60xx).
- **DICOM export** as Secondary Capture: single and multi-frame, grayscale 8/16-bit with
  rescale to the original values, true colour, RLE compression (`dcm` format).
- **Advanced anonymization**: date removal or a consistent per-patient shift, option to keep
  descriptions or patient characteristics, stable pseudonyms, a PHI-free CSV audit log,
  and experimental geometric **defacing** of head CT/MR volumes (`--deface`).
- **Export profiles**: built-in (teaching, slides, contact-sheet, archive, analysis, pacs)
  and user-defined (`medconv profiles`, `--profile`, "Save as profile…" in the player).
- **Watch folder** (`medconv watch IN OUT --profile NAME`): new exams are converted
  automatically once they have finished copying.
- **Fuzzing** of the file readers (`tools/fuzz.py`), a short run in the test suite and a
  weekly 40-minute run in CI.
- **Code quality**: ruff, mypy and pip-audit in CI, Dependabot, SBOM in app builds.
- Colour stills of one series (e.g. colour Doppler captures) are grouped into one series
  browsable with the slider, instead of one entry per image. Stacks of ultrasound, X-ray or
  colour images without a frame rate are shown as **stills** (separate captures, browsed at
  1 image/s and exported as PNG) instead of being treated as a 15 fps clip.
- PET and nuclear medicine series open in the *hot iron* colour map (can be changed per series).
- Small images (under 256 pixels on screen, e.g. PET and NM) are enlarged to at least
  512 pixels by default in 8/16-bit exports (`--scale 1` keeps the original size; the
  player's export dialog shows "auto").
- JPG, GIF and contact sheets asked for together with a depth above 8 are written at
  depth 8 next to the other formats, instead of stopping the whole export.
- The **teaching** profile makes videos only of clips and volumes (PNG only for single
  images and stills).
- User manual and README illustrated with screenshots generated from synthetic data
  (`tools/manual_screenshots.py`).

### Fixed
- Memory: uncompressed YBR colour cines are converted to RGB one frame at a time (a real
  contrast-ultrasound clip: 1.6 GB -> 250 MB), rescaled stacks no longer go through a
  float64 copy, and coronal/sagittal reformats are views of the volume instead of copies
  (a 1004-slice CT reformat: 2.2 GB -> 1.2 GB). Values are unchanged.
- Anonymized files state the burned-in text status in *Burned In Annotation* (NO after
  masking, YES when text may remain) and keep the anonymization options in
  *De-identification Method* next to the pixel operations.
- Stacks used the display window of their first slice, which can be an outlier (a real MR
  had C185/W440 on the first slice and C600/W1273 on 131 of 192): the most common window
  of the stack is used now.
- Video formats are skipped for single images (a one-frame MP4 of a radiograph was useless
  and up to 28 Mbit/s); `--profile teaching` on X-rays now gives PNG only.
- Single-frame images of one series were stacked by size alone, and the stack used the
  ultrasound regions of its first image: stills with a different screen layout could keep
  burned-in text visible. Images are now stacked only when their regions and burned-in
  flag match (found testing real ultrasound exams from NCI IDC).
- Malformed JPEG-LS / JPEG 2000 data could make the GDCM decoder abort the whole process
  (found by fuzzing). GDCM now runs in a separate worker process; a crash there rejects
  the file with an error and the application keeps running.
- Defacing now runs before reformatting, so coronal and sagittal exports are defaced too.

## [0.1.0] - 2026-11-22 [withdrawn]

First release, with standalone apps for Windows (x64), macOS (Apple Silicon) and Linux (x64).

### Added
- Readers: DICOM (uncompressed, RLE, JPEG baseline/lossless/extended, JPEG-LS, JPEG 2000,
  encapsulated MPEG-2/H.264/H.265 video, multi-frame, DICOMDIR, palette colour, YBR),
  NIfTI, Analyze, MGH, NRRD, MetaImage, Interfile and plain video files.
- Writers: PNG, JPEG, TIFF, MP4 (H.264, H.265 10-bit), MKV (FFV1 16-bit lossless), GIF,
  with a JSON sidecar for the value encoding.
- Bit depth: 8-bit windowed, 16-bit windowed, lossless full range (16-bit + slope/intercept)
  and 32-bit float TIFF.
- Windowing (DICOM VOI, auto, CT presets), MONOCHROME1, Hounsfield units, pixel aspect
  correction, radiological orientation and MPR reformats of volumes.
- Desktop player (PySide6): study/series tree, transport bar with play, pause, stop,
  rewind and a scrub slider with hover preview, window/level by mouse, export dialog.
- Ultrasound burned-in text masking through the DICOM Ultrasound Regions; anonymization
  on by default; a setting to show or hide the masked text.
- Interface in English (default), Italian, French, German and Spanish.
- Large exams: lazy slice loading with an LRU cache and progress reporting.
- Security hardening against malicious files (path traversal, data-file references,
  ffmpeg input whitelists, memory caps, terminal escapes).
- `medconv selftest` / `medconv-view --self-test`.

[Unreleased]: https://github.com/demartinogiuseppe/Tomolux/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/demartinogiuseppe/Tomolux/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/demartinogiuseppe/Tomolux/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/demartinogiuseppe/Tomolux/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/demartinogiuseppe/Tomolux/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/demartinogiuseppe/Tomolux/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/demartinogiuseppe/Tomolux/releases/tag/v0.1.0
