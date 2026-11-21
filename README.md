# medconv

Viewer and converter for medical imaging files. It reads DICOM (ultrasound, CT, MR,
nuclear medicine, angiography, endoscopy, ...), NIfTI, Analyze, MGH, NRRD, MetaImage,
Interfile and ordinary video files, and writes standard **PNG / JPEG / TIFF / MP4 / GIF**.

> **Not a medical device — not for diagnostic use.** Output is for viewing, teaching and
> sharing. Always keep the original files. See [docs/LEGAL.md](docs/LEGAL.md).

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Core library + CLI: DICOM → PNG/JPEG/TIFF/MP4/GIF, windowing, batch, anonymization | done |
| 2 | More inputs: NIfTI/Analyze/MGH, NRRD/MetaImage, Interfile, plain video; MPR reformats | done |
| 3 | Desktop player (PySide6): series browser, scroll/cine playback, window/level, planes, export | done |

## Install

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[gui]"          # converter + desktop player
pip install -e ".[gui,jpeg12]"   # + 12-bit JPEG Extended decoder (GPL-3.0, see notices)
pip install -e ".[gui,dev]"      # + test tools
```

ffmpeg comes bundled with `imageio-ffmpeg`, so nothing else is needed.
Linux needs the usual Qt runtime libraries (e.g. `libegl1 libxkbcommon0 libfontconfig1`).

## Desktop player

```bash
medconv view /path/to/exam      # or: medconv-view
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
- The status bar shows the pixel value under the cursor (HU for CT)
- **Export…** writes the current series (with your window, plane and inversion) or all series;
  **Save frame** saves what you see

## Usage

```bash
# What is in this folder?
medconv info /path/to/exam

# Convert everything with sensible defaults:
#   single images -> PNG, cine loops / videos -> MP4, CT/MR stacks -> PNG slices + MP4 scroll
medconv convert /path/to/exam -o out/

# Choose formats, window and planes
medconv convert exam/ -o out/ -f png -f mp4 -w lung
medconv convert ct/ -o out/ -f mp4 -p axial -p coronal -p sagittal
medconv convert exam/ -o out/ -w 40,400          # center,width
medconv convert scinti.dcm -o out/ --scale 4     # enlarge small NM matrices

# De-identified (pseudonymised) DICOM copies; pixel data is NOT modified
medconv anonymize exam/ -o anon/                     # random salt per run
medconv anonymize exam/ -o anon/ --salt my-secret    # same UIDs mapping across runs
```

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
| Video | `.mp4`, `.avi`, `.mov`, `.mkv`, `.mpg`, `.wmv`, ... | streamed, never fully loaded for export; audio dropped |

### What is handled
- Transfer syntaxes: uncompressed (LE/BE, implicit/explicit, deflated), RLE, JPEG baseline/extended/lossless,
  JPEG-LS, JPEG 2000 (via pylibjpeg and GDCM), and **encapsulated MPEG-2 / H.264 / HEVC video**
- Single-frame series are grouped by Series Instance UID and ordered by slice position
- Multi-frame: US/XA/RF cine, NM dynamic/gated, enhanced CT/MR (per-frame rescale)
- Rescale slope/intercept (Hounsfield units), MONOCHROME1 inversion, YBR → RGB, palette color, 16-bit RGB
- Frame rate from Recommended Display Frame Rate, Cine Rate, Frame Time, Frame Time Vector, NM frame duration
- Non-square pixels (Pixel Spacing / Pixel Aspect Ratio) are corrected unless `--no-aspect`

### Privacy and legal
- Everything runs locally; no network access, no telemetry, nothing saved between sessions.
- Output file names are `<Modality>_S<series>_<hash>`: no names or IDs.
- PNG/JPEG/MP4 are written without any DICOM metadata.
- **Burned-in text** (common in ultrasound and screenshots) stays in the pixels. `medconv` warns when this is likely.
- `anonymize` is pseudonymisation in GDPR terms.
- Hostile input files are handled defensively: see [docs/SECURITY.md](docs/SECURITY.md).
- Details: [docs/LEGAL.md](docs/LEGAL.md). Dependency licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Development

```bash
pytest -q
```

Tests use synthetic DICOM files (including an encapsulated H.264 clip) and pydicom's bundled samples.
