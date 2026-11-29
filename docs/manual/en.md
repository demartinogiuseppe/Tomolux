# Tomolux user manual

Tomolux opens medical images and videos (DICOM, NIfTI, NRRD, Interfile, video files)
and converts them to ordinary images, videos, PDF sheets or DICOM copies. It is made above
all for **teaching**: lessons, talks, courses and outreach. It also serves research and
personal archives. **It is not a medical device and must not be used for diagnosis.**

**A teaching case in three steps:** open the exam (section 2), choose the frames and the
window you want to show (section 3), then *Export…* with the **slides** or **teaching**
profile (section 5). Before showing the images, check by eye that no patient data is
left (section 4).

This manual is organised by task. The full reference of options is in the
[README](../../README.md); every command also has `--help`.

Contents:
1. [Getting started](#1-getting-started)
2. [Opening an exam](#2-opening-an-exam)
3. [Looking at images](#3-looking-at-images)
4. [Sharing images safely](#4-sharing-images-safely)
5. [Exporting for slides, teaching and papers](#5-exporting-for-slides-teaching-and-papers)
6. [Exporting for analysis and archiving](#6-exporting-for-analysis-and-archiving)
7. [Anonymized DICOM copies](#7-anonymized-dicom-copies)
8. [Automating: profiles and watch folder](#8-automating-profiles-and-watch-folder)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. Getting started

**Standalone app.** Download the archive for your system from the Releases page, unpack
it and start `tomolux-view` (the player) or use `tomolux` (the command line) from the
same folder. Nothing else needs to be installed. On first start:

- the player shows the **terms of use** ([DISCLAIMER.md](../../DISCLAIMER.md)): Tomolux is not a
  medical device, is provided "as is" without warranty, and you are responsible for how you
  use it and for checking what you share. It starts only if you accept them;

- **Windows**: SmartScreen may warn about an unknown publisher: *More info → Run anyway*.
- **macOS**: right-click the app → *Open*, the first time only.

**Check the installation** at any time with `tomolux selftest`: it tests every decoder,
the video encoder, the translations and the player, and prints `all checks passed`.

**Language.** English is the default. *Settings → Language* in the player, or `--lang it`
on the command line (also `TOMOLUX_LANG`). Italian, French, German and Spanish are available.

## 2. Opening an exam

- **Player**: *Open files* / *Open folder* on the toolbar, or drag files and folders onto
  the window.
- **Command line**: `tomolux info /path/to/exam` lists what is inside without converting.

What Tomolux recognises:

| You have | What happens |
|---|---|
| An exam **CD/DVD** with `DICOMDIR` | only the images it lists are read; viewer programs on the disc are ignored |
| A folder of **DICOM slices** (CT, MR) | slices are grouped in series and sorted by position |
| An **ultrasound** or **angiography** cine loop | shown as a playable clip with its frame rate |
| A DICOM with **embedded video** (MPEG-2, H.264, HEVC) | played and converted without re-reading the whole file |
| **NIfTI / Analyze / MGH / NRRD / MetaImage** | shown in radiological orientation |
| **Interfile** (nuclear medicine) | header and data file must be in the same folder |
| An ordinary **video** (endoscopy, MP4, AVI, …) | streamed |
| Separate **captures** of one series (ultrasound stills, X-ray views) | grouped as *stills*: browse them with the slider; exported as PNG |

Several exams in one folder appear in the series tree as *Study 1*, *Study 2*, …;
no patient name is shown.

Big series (more than 256 MB) open immediately and decode slices only when needed.

## 3. Looking at images

![The player with a CT series](img/player.png)

| Action | Mouse / key |
|---|---|
| Next / previous frame | wheel, ← → |
| Ten frames | Shift+← →, PgUp / PgDn |
| Play / pause | Space (J / K / L: backwards / pause / forwards) |
| Zoom / pan / fit | Ctrl+wheel / left drag / double click or F |
| Window / level | right drag; presets in the side panel |
| Invert / reset | I / R |
| Pixel value (HU for CT) | status bar, under the cursor |

The **playback bar** has first/last, step, play backwards, loop, speed (0.25×–4×) and a
scrub slider: hover over it to preview a frame.

**Volumes** (CT, MR): choose *axial*, *coronal* or *sagittal* under *Plane*.
**Layouts** (Ctrl+1/2/3):
- *single*;
- *compare*: put a prior exam next to the current one; scrolling is synchronised;
- *MPR*: three planes with a linked crosshair; click any view to move the others.

![Three-plane view](img/mpr.png)

**Display options** in the side panel: colour map (PET and nuclear medicine open in *hot iron*), thick-slab projection
(MIP for vessels, MinIP for airways, average), and DICOM overlays (off by default because
they can contain text).

**Tags**: *DICOM tags* (Ctrl+T) lists every attribute. Names, dates, IDs and private tags
are hidden until you choose *Show patient data*.

## 4. Sharing images safely

Medical images carry personal data in two places: in the **file metadata** (name,
birth date, IDs, hospital) and sometimes **in the pixels** (text printed by the scanner,
typical in ultrasound, endoscopy and screenshots). Tomolux handles both, but **you are
responsible for checking the result before sharing.**

What Tomolux does by default:
- PNG, JPEG, TIFF, MP4, GIF and PDF exports contain **no DICOM metadata**; file names are
  `<Modality>_S<series>_<hash>`.
- *Anonymize* is **on** by default (*Settings*).
- **Ultrasound**: when the file records its image regions (most modern scanners), the text
  outside the image is blacked out, on screen and in every export.

![Ultrasound with the burned-in header hidden](img/ultrasound_masked.png)

What you must check:
1. After opening, the status bar says how many series may contain burned-in text that
   cannot be hidden automatically (no regions, screenshots, plain videos); for the current
   series, the info panel shows it under *Burned-in text*.
2. For those, press **M** (*Mask area*) and drag a rectangle over the text. The mask applies
   to every frame. *Apply these masks to all series of the same size* (button menu) reuses
   them for the whole exam.
   On the command line: `--mask x0,y0,x1,y1`.
3. Text **inside** the image (measurements, labels typed by the operator) is kept: mask it
   too if it identifies someone.
4. Open the exported files and look at them before sending.

Legally, anonymized exports are usually **pseudonymised** data (GDPR): treat them as
personal data unless you are sure nobody can identify the patient. See
[LEGAL.md](../LEGAL.md).

## 5. Exporting for slides, teaching and papers

**Player**: *Export…* exports the current series as you see it (window, plane,
projection, colour map, masks) or all series. **Save frame** saves just the visible image.

![The export dialog](img/export_dialog.png)

Good choices:

| Goal | Choice |
|---|---|
| A slide | profile **slides** (PNG, 2× size, scale bar and orientation letters) |
| A teaching case | profile **teaching** (PNG, plus MP4 for clips and volumes; annotated) |
| An overview of a whole series | profile **contact-sheet** (one PNG page + a PDF) |
| A clip for PowerPoint/Keynote | MP4, codec `h264` |
| A figure with smooth gradients | PNG, depth `16` |

Command line examples:

```bash
tomolux convert exam/ -o out/ --profile slides
tomolux convert ct/ -o out/ -f mp4 -w lung -p coronal
tomolux convert echo.dcm -o out/ -f mp4 -f gif
tomolux convert ct/ -o out/ -f png --slab mip:15 --annotate
```

**Scale bar and orientation letters** (`--annotate`) are computed from the DICOM
geometry: R/L, A/P, S/I, oblique planes included; for ultrasound, from the probe
calibration. When the geometry is missing they are left out rather than guessed.

## 6. Exporting for analysis and archiving

8-bit images keep only the window you see. To keep the original values:

| Depth | Keeps | Formats |
|---|---|---|
| `full` | every original value, losslessly (e.g. all HU) | 16-bit PNG/TIFF, MKV (FFV1) |
| `float` | fractional values (PET SUV, dose maps) | 32-bit TIFF |

Profiles **archive** (`full`) and **analysis** (`float`, no resampling) set this up.
A `<series>.json` file next to the images says how to recover the real value
(`value = pixel × slope + intercept`), the units, pixel spacing and frame rate. ImageJ/Fiji,
Python and MATLAB read these files directly.

For a PACS or another DICOM viewer, the **pacs** profile writes **DICOM Secondary
Capture** files (format `dcm`), anonymous by default.

### Volume files for research software

For 3D Slicer, ITK-SNAP, FSL, SPM, AMIDE and similar programs, tick **Volume files** in
*Export…* (or use `-f nii`, `-f nrrd`, `-f mha`, `-f analyze`, `-f interfile`). Each CT, MR,
PET or NM volume becomes one file with all its original values and its position in the
body:

| Format | Files | Position and orientation |
|---|---|---|
| NIfTI | `.nii.gz` | yes (recommended) |
| NRRD, MetaImage | `.nrrd`, `.mha` | yes |
| Analyze 7.5 | `.hdr` + `.img` | no, spacing only (old format) |
| Interfile 3.3 | `.hv` + `.v` | no, spacing only (nuclear medicine) |

NIfTI files also keep the window you see (e.g. CT 40/400), so they open with the same
contrast. These files hold no patient data. Colour images, videos and reformatted planes are not
written as volumes; neither are series that are not one regular stack of slices (e.g.
diffusion MR with several volumes at the same positions): a message says so. Tomolux also
*opens* ECAT 7 PET files (`.v`). These files are for research and teaching, **not for
diagnostic use**.

## 7. Anonymized DICOM copies

To give DICOM files to someone else (a colleague, a research project):

- **Player**: *Anonymize…*; **command line**: `tomolux anonymize exam/ -o anon/`.
- The originals are never modified.
- Names, IDs, institution and device data, descriptions and private tags are removed;
  UIDs are replaced; burned-in ultrasound text and your manual masks are blacked out in
  the pixel data.
- Each patient gets a pseudonym such as `ANON-3F9A2C1B`.
- **Dates**: removed by default. `--dates shift` moves all dates of a patient by the same
  secret offset (1–10 years), so the time between exams is preserved: useful for
  follow-up studies.
- **Same codes across runs**: pass the same secret each time, with `--salt` or, better, the
  `TOMOLUX_SALT` environment variable. Keep the secret private: with it, pseudonyms can be
  linked back to the original patient IDs.
- `anonymization_log.csv` documents what was done to each file (no names, no paths).
- **Head CT/MR**: a 3D rendering can show the face. `--deface` (experimental) removes the
  face region of axial head volumes. Always check the result, for example with a contact
  sheet.

## 8. Automating: profiles and watch folder

**Profiles** save a set of export options under a name:

```bash
tomolux profiles list
tomolux profiles save lecture -f png -f mp4 --annotate -w soft
tomolux convert exam/ -o out/ --profile lecture
```

In the player: *Export… → Save as profile…*. Profiles are small JSON files and never
contain paths or patient data.

**Watch folder**: converts every exam that arrives in a folder.

```bash
tomolux watch /path/to/inbox -o /path/to/out --profile teaching
tomolux watch /path/to/inbox -o /path/to/out --profile teaching --once   # from a scheduled task
```

Files are converted once they have stopped changing for 10 seconds (`--settle`), so a copy
in progress is never processed half-way. Already converted files are remembered (as
hashes) in `.tomolux_watch.json` in the output folder.

## 9. Troubleshooting

| Problem | Solution |
|---|---|
| A file is skipped with "Unable to decode the pixel data" | the compressed image is damaged; Tomolux rejects it without closing. Try another copy of the exam |
| "… above the … MB limit" | the header asks for a huge image. If the file is genuine, raise `TOMOLUX_MAX_MEMORY_MB` |
| A CT looks washed out | choose a CT window (`-w soft`, `lung`, `bone`, …) or `-w auto` |
| Video does not play in PowerPoint | export with `--video-codec h264` (`h265` and `ffv1` need modern players or VLC) |
| An Interfile or MHD file does not open | its data file must be in the same folder as the header |
| Interface in the wrong language | *Settings → Language*, or `--lang en` |
| Anything else | run `tomolux selftest` and include its output when reporting the problem |
