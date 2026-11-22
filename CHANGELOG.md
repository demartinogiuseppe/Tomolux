# Changelog

All notable changes to medconv. The format follows [Keep a Changelog](https://keepachangelog.com/)
and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-11-22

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

## [0.1.0] - 2026-11-22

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

[Unreleased]: https://github.com/demartinogiuseppe/MedConv/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/demartinogiuseppe/MedConv/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/demartinogiuseppe/MedConv/releases/tag/v0.1.0
