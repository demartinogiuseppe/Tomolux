# Tomolux — medical image viewer and converter

*(formerly medconv)*

Tomolux is made for **teaching and outreach**: it turns medical exams into images, videos
and handouts for lessons, talks and courses, with the patient data burned into the images
removed. Typical uses:

- an ultrasound clip or a CT scroll-through as **MP4** that plays in PowerPoint and Keynote;
- key images as **PNG** with scale bar and orientation letters, or a whole exam as a **PDF** sheet;
- coronal and sagittal planes, CT windows, colour maps for PET and nuclear medicine;
- **anonymized** DICOM copies to share a teaching case, with burned-in text masked.

It reads DICOM (ultrasound, CT, MR,
nuclear medicine, angiography, endoscopy, ...), NIfTI, Analyze, MGH, NRRD, MetaImage,
Interfile, ECAT 7 and ordinary video files, and writes standard **PNG / JPEG / TIFF / MP4 / GIF**,
PDF contact sheets, DICOM Secondary Capture and, for research software, volume files
(**NIfTI, NRRD, MetaImage, Analyze 7.5, Interfile 3.3**).

> **Not a medical device — not for diagnostic or clinical use.** Output is for viewing,
> teaching and sharing, and may be altered (windowed, resampled, compressed): always keep the
> original files. Tomolux is provided **"as is", without warranty of any kind**; to the
> extent permitted by law the authors accept **no liability** for damage arising from its
> use, from improper use or from bugs. You are responsible for checking anonymized output and
> for complying with privacy law. Using it means accepting the
> [terms of use](DISCLAIMER.md) ([italiano](docs/DISCLAIMER.it.md)). See also
> [docs/LEGAL.md](docs/LEGAL.md).

![Tomolux in 36 seconds: chest CT scrolling, coronal and 3-plane views, PET colour map, ultrasound text outside the image hidden, export](docs/img/demo.gif)

<sub>Demo images: public, de-identified datasets from the
[NCI Imaging Data Commons](https://imaging.datacommons.cancer.gov) (Fedorov et al., RadioGraphics 2023):
CT from [LIDC-IDRI](https://doi.org/10.7937/K9/TCIA.2015.LO9QL9SX) and PET from
[ACRIN-NSCLC-FDG-PET](https://doi.org/10.7937/tcia.2019.30ilqfcl), both
[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/); ultrasound from
[B-mode and CEUS Liver](https://doi.org/10.7937/TCIA.2021.V4Z7-TC39),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Shown in Tomolux (windowed, resliced,
colour-mapped, resized, masked); no endorsement by the data providers is implied.</sub>

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Core library + CLI: DICOM → PNG/JPEG/TIFF/MP4/GIF, windowing, batch, anonymization | done |
| 2 | More inputs: NIfTI/Analyze/MGH, NRRD/MetaImage, Interfile, plain video; MPR reformats | done |
| 3 | Desktop player (PySide6): series browser, scroll/cine playback, window/level, planes, export | done |
| 4 | Volume files (NIfTI, NRRD, MetaImage, Analyze, Interfile) with exact geometry; ECAT 7 input | done |

## Download (no installation needed)

Standalone apps that include everything (Python, Qt, ffmpeg, all decoders) are built by
GitHub Actions for **Windows (x64)**, **macOS (Apple Silicon)** and **Linux (x64)**:
- *Actions → build apps → latest run → Artifacts*;
- for published versions, *Releases*. To publish one: *Actions → build apps → Run workflow*
  and enter a version such as `v0.2.0`. The apps are built, self-tested, tagged and
  released together.

| System | Unpack, then start | Command line tool |
|---|---|---|
| Windows | `tomolux\tomolux-view.exe` | `tomolux\tomolux.exe` |
| macOS | `tomolux.app` | `tomolux.app/Contents/MacOS/tomolux` |
| Linux | `tomolux/tomolux-view` | `tomolux/tomolux` |

- The apps are **not code-signed**, so the system warns the first time:
  - **Windows** SmartScreen: *More info → Run anyway*.
  - **macOS**: right-click the app → *Open*, or run
    `xattr -dr com.apple.quarantine tomolux.app`.
- Download size: about 110 MB (macOS), 115 MB (Windows) and 180 MB (Linux).
- `tomolux selftest` (or `tomolux-view --self-test`) checks every component of the
  installation.
- **Licences**: Tomolux is MIT; the app also contains Qt (LGPL-3.0) and permissively
  licensed libraries, and runs a bundled ffmpeg program built from source (GPL-2.0-or-later).
  Every licence text is inside the app (`BUNDLE_LICENSE.txt`, `licenses/`), and each release
  offers the complete corresponding source of the (L)GPL components next to the apps.

## Install from source

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[gui]"          # converter + desktop player
pip install -e ".[gui,dev]"      # + test tools
```

ffmpeg comes bundled with `imageio-ffmpeg`, so nothing else is needed.
Linux needs the usual Qt runtime libraries (e.g. `libegl1 libxkbcommon0 libfontconfig1`).

## Desktop player

```bash
tomolux view /path/to/exam      # or: tomolux-view
```

- Open files or folders from the toolbar, or drag & drop them onto the window.
- **Playback bar** for cine loops, videos and slice stacks:
  - ⏮ first, ⏪ previous (hold to repeat), ◀ play backwards, ▶/⏸ play-pause,
    ⏹ stop (rewinds to the first frame), ⏩ next (hold to repeat), ⏭ last;
  - loop on/off, speed 0.25×–4×, and frame rate (read from the file when known);
  - **scrub slider**: the image follows while you drag forwards or backwards, a click
    jumps to that point, and hovering shows a thumbnail of the frame with its time.
- Keys: **Space** play/pause · **J / K / L** backwards / pause / forwards · **← →** one frame ·
  **Shift+← →** or **PgUp/PgDn** ten frames · **Home / End** first / last
- **Wheel**: change frame · **Ctrl+wheel**: zoom · **left drag**: pan · **double click / F**: fit
- **Right drag**: window/level · presets and exact center/width in the side panel · **I**: invert · **R**: reset
- **Plane**: axial / coronal / sagittal for volumes
- **Layout** (toolbar, Ctrl+1/2/3):
  - *single*: one view;
  - *compare*: a second series side by side (e.g. current vs prior exam), with its own window
    and scrolling synced by relative position;
  - *MPR*: axial, coronal and sagittal at once, with a linked crosshair. Click any view to move
    the others; the wheel scrolls the view under the mouse.
- The status bar shows the pixel value under the cursor (HU for CT)
- **Export…** writes the current series (with your window, plane and inversion) or all series,
  at 8-bit, 16-bit, full-range lossless or float depth;
  **Save frame** saves what you see

### Large exams and CDs

- **Exam CDs/DVDs**: when a folder holds a `DICOMDIR`, only the images it lists are read,
  so viewer programs and other files on the disc are ignored. A damaged DICOMDIR falls
  back to scanning the folder.
- The player groups series by **study** (Study 1, Study 2, …, with modality and study
  description). Studies are told apart internally by a hash, and no patient name or date
  is shown.
- **Large series load lazily**: above 256 MB (`TOMOLUX_LAZY_MB`), slices are decoded only when
  shown or exported, with a cache of the most recent ones. A 1000-slice CT opens
  immediately; coronal/sagittal views load the full volume only when you pick them.
- A progress bar shows each stage while reading big folders.

## Usage

```bash
# What is in this folder?
tomolux info /path/to/exam

# Convert everything with sensible defaults:
#   single images -> PNG, cine loops / videos -> MP4, CT/MR stacks -> PNG slices + MP4 scroll
tomolux convert /path/to/exam -o out/

# Choose formats, window and planes
tomolux convert exam/ -o out/ -f png -f mp4 -w lung
tomolux convert ct/ -o out/ -f mp4 -p axial -p coronal -p sagittal
tomolux convert exam/ -o out/ -w 40,400          # center,width
tomolux convert scinti.dcm -o out/ --scale 1     # small NM/PET matrices are enlarged by default; keep 128 px

# De-identified (pseudonymised) DICOM copies; ultrasound burned-in text removed from the pixels
tomolux anonymize exam/ -o anon/                     # random secret per run
tomolux anonymize exam/ -o anon/ --salt my-secret    # same codes, UIDs and date shifts across runs
tomolux anonymize exam/ -o anon/ --dates shift --keep-characteristics   # research datasets
tomolux anonymize head_ct/ -o anon/ --deface         # experimental face removal
```

### Profiles and watch folder

**Profiles** are named sets of export options.

| Profile | Content |
|---|---|
| `teaching` | PNG + MP4 (video only for clips and volumes) with scale bar and orientation, anonymized |
| `slides` | PNG enlarged 2×, annotated |
| `contact-sheet` | one overview page per series (PNG + PDF) |
| `archive` | lossless 16-bit PNG + MKV + JSON |
| `analysis` | exact float TIFF, no resampling |
| `pacs` | DICOM Secondary Capture, anonymized |

```bash
tomolux convert exam/ -o out/ --profile teaching           # a profile...
tomolux convert exam/ -o out/ --profile archive -f tiff    # ...with options on top
tomolux profiles save mine -f png -f pdf --annotate -w lung
tomolux profiles list | show mine | delete mine
```

Your profiles are JSON files in the configuration folder (`%APPDATA%\tomolux`,
`~/Library/Application Support/tomolux`, `~/.config/tomolux`; `TOMOLUX_CONFIG_DIR`
overrides it). In the player's export dialog you can pick a profile or *Save as profile…*.

The **watch folder** converts new exams automatically:

```bash
tomolux watch /path/to/inbox -o /path/to/converted --profile teaching
```

- **New files**: converted once they have not changed for `--settle` seconds (default 10),
  so an exam still being copied is never processed half-way.
- **Memory of past work**: `.tomolux_watch.json` in the output folder records what has been
  processed, as hashes, never as paths.
- **One-off runs**: `--once` converts what is there now and exits, which suits a scheduled task.

### Bit depth (`-d`)

CT and MR store 12–16 bits per pixel (e.g. the whole Hounsfield scale), screens and
ordinary files show 8. Choose what to keep:

| `--depth` | Content | Formats | Typical use |
|---|---|---|---|
| `8` (default) | the window you chose, 256 levels | all | viewing, slides, sharing |
| `16` | the window you chose, 65536 levels: no banding | PNG, TIFF, MP4 (H.265 10-bit), MKV | figures, smooth gradients |
| `full` | **original values, lossless** (e.g. every HU) | PNG, TIFF 16-bit, MKV (FFV1) | analysis, archiving, ImageJ/Fiji |
| `float` | original values as 32-bit float | TIFF | PET/dose and other fractional data |

Above 8 bits a `<series>.json` file sits next to the output. It records how to get the
real values back (`value = pixel * slope + intercept`, units, pixel spacing, frame rate)
and contains no patient data. Integer data such as CT/MR is stored exactly: `"lossless": true`.
JPG, GIF and contact sheets hold 8 bits only: asked for together with a higher depth they
are written at depth 8 next to the other formats.
`full` and `float` never resample pixels (`--scale` and aspect correction are skipped);
spacing is recorded in the JSON instead.
Colour images and videos are 8-bit by nature and stay 8-bit.

```bash
tomolux convert ct/ -o out/ -d full              # lossless 16-bit PNG slices + lossless MKV + JSON
tomolux convert ct/ -o out/ -d 16 -w lung        # smooth 16-bit lung window, 10-bit HEVC video
tomolux convert pet/ -o out/ -d float            # exact float TIFF
```

Video codecs (`--video-codec`):
- `h264`: 8-bit MP4, plays everywhere;
- `h265`: 10-bit MP4, 1024 grey levels; modern players;
- `ffv1`: lossless 16-bit MKV; plays in VLC/ffmpeg and is meant for archiving and analysis.

`auto` picks the right one for the depth.

### DICOM anonymization

`tomolux anonymize`, or *Anonymize…* in the player, writes de-identified copies; the
originals are never changed. The defaults follow the DICOM PS3.15 Basic Profile:
- removes names, IDs, institution and device data, private tags and free-text descriptions;
  remaps UIDs; blacks out burned-in text (Ultrasound Regions and manual masks);
- **Pseudonyms**: each patient gets a code (`ANON-3F9A2C1B`) derived from the secret, so
  patients stay distinguishable in a batch. `--no-pseudonym` uses `ANONYMOUS` for everyone.
- **Dates** (`--dates`): `remove` (default); `shift`, by a secret offset of 1–10 years per
  patient, which keeps the intervals between exams; or `keep`.
- `--keep-descriptions` and `--keep-characteristics` (age, sex, size, weight) retain those data.
- An **`anonymization_log.csv`** lists every output with modality, SOP class, burned-in text
  status, defacing and a hash of the input file. It contains no names and no input paths.
- **`--deface` (experimental)**: removes the face from axial head CT/MR volumes with a
  geometric cut in front of and below the eyes. It is a heuristic and not a validated
  defacing tool: check the result visually, for example on a contact sheet. In
  `convert`, it is applied before any coronal/sagittal reformat.

### Colour maps, projections, overlays

- **Colour maps** for grayscale data (NM, PET, parametric maps): `gray`, `hot`, `hot iron`,
  `viridis`, `rainbow`. Applied after the window; 8-bit output only. `--colormap hot`.
- **Thick-slab projections** for volumes: MIP (e.g. CT angiography), MinIP (airways) and
  average, over a thickness in mm or the whole volume. `--slab mip:10`, `--slab minip:all`.
  The whole-volume projection is a single image. In the player, choose it under
  *Projection*. Lossless `full`/`float` exports project the original values and record it in
  the JSON.
- **DICOM overlays** (60xx graphics planes) are drawn only on request (`--overlays`, or
  *DICOM overlays* in the player), because they can contain text. Masks are applied on top.
- The player remembers these choices per series, and exporting the current series
  reproduces them.

### Annotations and contact sheets

- `--annotate` (or *Add scale bar and orientation letters* in the player's export dialog)
  burns two things into 8-bit images and videos:
  - a **scale bar** in mm/cm, from the pixel spacing or, for ultrasound, the probe calibration;
  - **orientation letters**: R/L, A/P, S/I from the DICOM direction cosines, oblique planes
    included. Coronal/sagittal reformats get the right letters too.
- Formats `sheet` and `pdf` write a **contact sheet**: up to `--sheet-tiles` frames
  (default 30) on one PNG, or on A4-like PDF pages. Each frame is numbered, with a caption
  and a "not for diagnostic use" footer.

### Export to DICOM

Format `dcm` writes the exported images back as **DICOM Secondary Capture** (RLE lossless):
- **SOP class**: single image → SC; cine and volumes → multi-frame SC (8-bit, 16-bit or true colour).
- `-d full` keeps the original values through RescaleSlope/Intercept (e.g. HU).
- **Frame increment**: cine loops keep their frame time; volumes keep their slice positions.
- **Anonymous by default**: new UIDs and an `ANONYMOUS` patient. With `--no-anonymize`, patient
  and study attributes are copied from the source, so the new series attaches to the
  original study in a PACS.
- `BurnedInAnnotation` is set to `YES` when burned-in text may remain.

### Volume files for research software

Formats `nii` (NIfTI-1, `.nii.gz`), `nrrd`, `mha` (MetaImage), `analyze` (Analyze 7.5,
`.hdr`+`.img`) and `interfile` (Interfile 3.3, `.hv`+`.v`) write the **whole volume with its
original values** (HU, activity, ...) for 3D Slicer, ITK-SNAP, FSL, SPM, AMIDE, STIR and
similar tools:

```bash
tomolux convert EXAM/ -o out -f nii -f nrrd
```

- **Exact values**: whole numbers are stored as 16/32-bit integers, others as 32-bit float;
  no window, colour map or resize, whatever `-d` says.
- **Display window**: NIfTI and Analyze files carry the series' stored window as their
  display range (`cal_min`/`cal_max`), so they open with the same contrast; Tomolux reads
  this range back from any NIfTI/Analyze file.
- **Exact geometry** (NIfTI, NRRD, MetaImage): origin, direction cosines and slice step
  from the DICOM positions, oblique planes and gantry tilt included. Checked against
  dcm2niix on real CT, MR and PET exams (same values, same positions).
- **Analyze 7.5 and Interfile 3.3** have no place for position or orientation: only the
  spacing is kept (Analyze voxels are put in the LAS order SPM/FSL expect). Prefer NIfTI.
- **No patient data**: the files hold the voxel grid, its geometry and the note
  "not for diagnostic use"; manual masks are applied. Colour images, videos and separate
  captures (where burned-in text usually is) are not written as volume files.
- Series whose slices are not one evenly spaced stack (several volumes at the same
  positions, as in diffusion MR, or missing slices) are skipped with a message, rather than
  written with a wrong geometry. Reformatted planes are skipped too: a volume file holds
  every plane. Cine loops become 4D files (x, y, 1, time).

### Windows (`-w`)
- `dicom` (default): the window stored in the file, or `auto` if missing
- `auto`: 0.5–99.5 percentile over the whole series (no flicker in videos)
- `full`: min–max
- CT presets (HU): `brain`, `subdural`, `stroke`, `soft`, `mediastinum`, `liver`, `lung`, `bone`
- `C,W`: explicit center and width

### Input formats

| Format | Extensions | Notes |
|---|---|---|
| DICOM | any (detected by content) | single/multi-frame, series, encapsulated MPEG-2/H.264/HEVC |
| NIfTI / Analyze / MGH | `.nii`, `.nii.gz`, `.hdr`+`.img`, `.mgz` | reoriented to radiological view; 4D gives a volume + a time cine |
| ITK formats | `.nrrd`, `.nhdr`, `.mha`, `.mhd`, `.gipl` | via SimpleITK, reoriented to LPS; data files must be in the same folder |
| Interfile (NM) | `.hv`, `.h33`, `.hdr` + data file (same folder) | static, dynamic, gated, tomographic |
| ECAT 7 (PET) | `.v` (detected by content) | image files via nibabel; dynamic studies give a volume + a time cine; ECAT stores no orientation |
| Video | `.mp4`, `.avi`, `.mov`, `.mkv`, `.mpg`, `.wmv`, ... | streamed, never fully loaded for export; audio dropped |

### What is handled
- Transfer syntaxes: uncompressed (LE/BE, implicit/explicit, deflated), RLE, JPEG baseline/extended/lossless,
  JPEG-LS, JPEG 2000 (via pylibjpeg and GDCM), and **encapsulated MPEG-2 / H.264 / HEVC video**
- Single-frame series are grouped by Series Instance UID and ordered by slice position
- Multi-frame: US/XA/RF cine, NM dynamic/gated, enhanced CT/MR (per-frame rescale)
- Rescale slope/intercept (Hounsfield units), MONOCHROME1 inversion, YBR → RGB, palette color, 16-bit RGB
- Frame rate from Recommended Display Frame Rate, Cine Rate, Frame Time, Frame Time Vector, NM frame duration
- Non-square pixels (Pixel Spacing / Pixel Aspect Ratio) are corrected unless `--no-aspect`

### Burned-in text in ultrasound (anonymization)

Ultrasound scanners print the patient's name, date and hospital into the image itself.
Tomolux removes it using the **Ultrasound Regions** stored in the DICOM file
(Sequence of Ultrasound Regions, 0018,6011). These rectangles mark where the real
image is, and everything outside them is blacked out. No OCR is involved.

- **On by default** for every export (`--no-anonymize` keeps the text), and in the
  player's export dialog.
- `tomolux anonymize` also removes the text from the DICOM pixel data
  (`--keep-pixels` skips this).
- The player hides the text on screen too. *Settings → Show burned-in text in the viewer*
  shows it again, but exports still follow the anonymization setting.
- Regions are only trusted when they fit the image. Files without regions, with stale
  regions (image resized after acquisition), plain videos and screenshots are
  **reported, never guessed**: check those by eye before sharing.
- Text that the scanner draws *inside* the image area (measurements, depth scale) is kept.
- **Manual masks** cover everything else: ultrasound without regions, screenshots,
  endoscopy, or text inside the image area.
  - **Player**: *Mask area* (M), then drag a rectangle. The area is hidden in every frame,
    on screen and in exports. The button's menu has *Undo last mask* (Ctrl+Z),
    *Clear masks* and *Apply to all series of the same size* (useful for exams from the
    same scanner).
  - **Command line**: `--mask x0,y0,x1,y1` (pixels, repeatable). It works with `convert`,
    and with `anonymize`, where the rectangles are also written into the DICOM pixel data.

### DICOM tags

- **Player**: *DICOM tags* (Ctrl+T). **Command line**: `tomolux tags file.dcm [-s text]`.
- Every tag is listed, sequences included, and the list can be searched.
- Values that may identify a person are hidden by default: names, dates and times, IDs,
  institution/device/AE titles, free-text descriptions and comments, instance UIDs and all
  private tags. *Show patient data* (after a confirmation) or `--show-patient-data` reveals them.

### Languages

English by default. Italian, French, German and Spanish are also available:
- player: *Settings → Language*;
- command line: `--lang it`, or the `TOMOLUX_LANG` environment variable.

Messages that come from third-party libraries (pydicom, ffmpeg) stay in English.
To add a language, add a column to `tools/locales_src.py` and run it;
`python tools/i18n_extract.py --check` lists anything missing.

### Privacy and legal
- Everything runs locally: no network access and no telemetry. The player saves only three
  preferences (language, anonymization, show burned-in text), never paths or file names.
- Output file names are `<Modality>_S<series>_<hash>`: no names or IDs.
- PNG/JPEG/MP4 are written without any DICOM metadata.
- **Burned-in text**: removed from ultrasound images that record their image regions (see above).
  Elsewhere `tomolux` warns when it is likely.
- `anonymize` is pseudonymisation in GDPR terms, even after the pixel masking.
- Hostile input files are handled defensively: see [docs/SECURITY.md](docs/SECURITY.md).
- Details: [docs/LEGAL.md](docs/LEGAL.md). Dependency licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Related tools and prior art

Everything Tomolux does exists somewhere else. What it adds is the combination: player and
converter in one tool, cross-platform and MIT-licensed, with many input formats, lossless
high-bit-depth export and privacy defaults. If one of these fits your need better, use it.

| Tool | Overlap | Main differences |
|---|---|---|
| [MicroDicom](https://www.microdicom.com/) | Viewer; export to JPEG/PNG/TIFF/GIF and WMV/AVI/MP4 | Windows only, closed source, free for non-commercial use, DICOM only |
| [RadiAnt](https://www.radiantviewer.com/) | Viewer with image and MP4 export, cine playback | Commercial, closed source |
| [Weasis](https://github.com/nroduit/weasis) | Open-source viewer, PNG export | Java; no video export found |
| [Horos](https://horosproject.org/) / OsiriX | Full viewer with movie export | macOS only |
| [3D Slicer](https://www.slicer.org/) | Reads everything, MPR, segmentation, STL | Large research platform rather than a simple player/converter |
| [DCMTK dcm2avi](https://dcmtk.org/en/dcmtk-expansion-modules/dcm2avi/) | Multi-frame DICOM → AVI with VOI windowing | AVI only, command line, commercial module |
| [(X)MedCon](https://xmedcon.sourceforge.io/) | Converts DICOM, Interfile, NIfTI, Analyze, ECAT ↔ PNG/GIF; (L)GPL | Closest multi-format converter; no MP4, no modern player. Tomolux's volume formats were written from the public format specifications with nibabel and SimpleITK; no (X)MedCon code is used |
| [dcm2niix](https://github.com/rordenlab/dcm2niix) | Lossless DICOM → NIfTI/NRRD | Research conversion, no images/videos |
| [dicom2gif](https://pypi.org/project/dicom2gif/) | Python, cine → GIF/APNG/TIFF with windowing | No MP4, no player |
| [DICOM Media Exporter](https://github.com/MedAI-Clemson/dicom-media-exporter) | Python + ffmpeg, ultrasound DICOM → MP4 | Batch extraction for AI datasets, no GUI |
| [US-DICOMizer](https://scitepress.org/PublishedPapers/2025/133794) | Ultrasound anonymisation, cropping and tagging | Focused on preparing ultrasound datasets |

The ultrasound masking follows a known technique: cropping to the *Sequence of Ultrasound
Regions* before making videos (see e.g. [this 2020 study](https://pmc.ncbi.nlm.nih.gov/articles/PMC7256158)).

Patents: a quick search (November 2026) found no patent specific to converting DICOM to
standard images or video; these functions have long been common in viewers. This is
not a freedom-to-operate opinion. H.264/HEVC codec patents are covered in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Development

```bash
pytest -q
```

Tests use synthetic DICOM files (including an encapsulated H.264 clip) and pydicom's bundled samples.

The file readers are fuzzed with malformed inputs (`python tools/fuzz.py --minutes 10`;
a short run is part of the test suite and a longer one runs weekly in CI). Malformed
compressed images that crash the GDCM decoder are handled in a separate worker process,
so a corrupt file is rejected with a message instead of closing the application. See
[docs/SECURITY.md](docs/SECURITY.md#fuzzing).

**Regression check on real exams.** Keep a folder of anonymized exams outside the
repository (one exam per file or subfolder) and record a snapshot before a change:

```bash
python tools/regression.py record ~/tomolux-corpus --snapshots ~/tomolux-snapshots
# ... change the code ...
python tools/regression.py check ~/tomolux-corpus --snapshots ~/tomolux-snapshots
```

`check` compares, per series, the derived metadata (modality, frames, spacing, frame rate,
window, masking status), exact hashes of the decoded values and the 8-bit rendering of the
first, middle and last frame, and flags entries that became much slower. Snapshots contain
image data: never commit them.

User manual: [English](docs/manual/en.md) · [Italiano](docs/manual/it.md). Changes: [CHANGELOG.md](CHANGELOG.md).
Manual acceptance test before a release: [docs/RELEASE_CHECKLIST.it.md](docs/RELEASE_CHECKLIST.it.md) (Italian).

---
DICOM® is the registered trademark of the National Electrical Manufacturers Association (NEMA)
for its standards publications relating to digital communications of medical information.
Tomolux is not affiliated with or endorsed by NEMA.
