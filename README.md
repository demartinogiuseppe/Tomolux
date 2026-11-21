# medconv

Viewer and converter for medical imaging files. It reads DICOM from ultrasound,
CT, MR, nuclear medicine, angiography, endoscopy and other modalities, and writes
standard **PNG / JPEG / TIFF / MP4 / GIF** files.

> Not a medical device. Output is for viewing, teaching and sharing, **not for diagnosis**.

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Core library + CLI: DICOM → PNG/JPEG/TIFF/MP4/GIF, windowing, batch, anonymization | done |
| 2 | More inputs: NIfTI, NRRD/MHA, Interfile, plain video files | planned |
| 3 | Desktop player (PySide6): series browser, scroll/cine playback, window/level, metadata, export | planned |

## Install

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

ffmpeg comes bundled with `imageio-ffmpeg`, so nothing else is needed.

## Usage

```bash
# What is in this folder?
medconv info /path/to/exam

# Convert everything with sensible defaults:
#   single images -> PNG, cine loops / videos -> MP4, CT/MR stacks -> PNG slices + MP4 scroll
medconv convert /path/to/exam -o out/

# Choose formats and window
medconv convert exam/ -o out/ -f png -f mp4 -w lung
medconv convert exam/ -o out/ -w 40,400          # center,width
medconv convert scinti.dcm -o out/ --scale 4     # enlarge small NM matrices

# De-identified DICOM copies (pixel data is NOT modified)
medconv anonymize exam/ -o anon/ --salt my-secret
```

### Windows (`-w`)
- `dicom` (default): the window stored in the file, or `auto` if missing
- `auto`: 0.5–99.5 percentile over the whole series (no flicker in videos)
- `full`: min–max
- CT presets (HU): `brain`, `subdural`, `stroke`, `soft`, `mediastinum`, `liver`, `lung`, `bone`
- `C,W`: explicit center and width

### What is handled
- Transfer syntaxes: uncompressed (LE/BE, implicit/explicit, deflated), RLE, JPEG baseline/extended/lossless,
  JPEG-LS, JPEG 2000 (via pylibjpeg and GDCM), and **encapsulated MPEG-2 / H.264 / HEVC video**
- Single-frame series are grouped by Series Instance UID and ordered by slice position
- Multi-frame: US/XA/RF cine, NM dynamic/gated, enhanced CT/MR (per-frame rescale)
- Rescale slope/intercept (Hounsfield units), MONOCHROME1 inversion, YBR → RGB, palette color, 16-bit RGB
- Frame rate from Recommended Display Frame Rate, Cine Rate, Frame Time, Frame Time Vector, NM frame duration
- Non-square pixels (Pixel Spacing / Pixel Aspect Ratio) are corrected unless `--no-aspect`

### Privacy
- Output file names are `<Modality>_S<series>_<hash>`: no names or IDs.
- PNG/JPEG/MP4 are written without any DICOM metadata.
- **Burned-in text** (common in ultrasound and screenshots) stays in the pixels. `medconv` warns when this is likely.

## Development

```bash
pytest -q
```

Tests use synthetic DICOM files (including an encapsulated H.264 clip) and pydicom's bundled samples.
