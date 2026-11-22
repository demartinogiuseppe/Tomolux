# Third-party components

medconv's own code is MIT-licensed (see `LICENSE`). It does not vendor third-party
code; the packages below are installed from PyPI as dependencies, each under its
own license. Versions are the ones the project was tested with.

| Package | Version | License | Used for | Install |
|---|---|---|---|---|
| pydicom | 3.0 | MIT | DICOM parsing | core |
| pylibjpeg | 2.1 | MIT | decoder plugin framework | core |
| pylibjpeg-openjpeg (OpenJPEG) | 2.6 | MIT (OpenJPEG: BSD-2-Clause) | JPEG 2000 | core |
| python-gdcm (GDCM) | 3.2 | Apache-2.0 wrapper (GDCM: BSD-3-Clause) | JPEG / JPEG-LS / JPEG 2000 fallback | core |
| pyjpegls (CharLS) | 1.5 | MIT (CharLS: BSD-3-Clause) | JPEG-LS | core |
| numpy | 2.x | BSD-3-Clause and others | arrays | core |
| Pillow | 13 | MIT-CMU (HPND) | PNG/JPEG/TIFF/GIF writing | core |
| imageio-ffmpeg | 0.8 | BSD-2-Clause | ffmpeg wrapper | core |
| ffmpeg binary shipped by imageio-ffmpeg | 9.x | **GPL-3.0** (built with `--enable-gpl`, libx264, libx265) | video decode/encode, run as a separate process | core |
| nibabel | 5.x | MIT | NIfTI / Analyze / MGH | core |
| SimpleITK | 2.5 | Apache-2.0 | NRRD, MetaImage, MINC, ... | core |
| PySide6-Essentials (Qt 6) | 6.x | **LGPL-3.0** (or GPL-2.0/3.0) | desktop player | `[gui]` |
| pylibjpeg-libjpeg (libjpeg 9 by T. Richter) | 2.5 | **GPL-3.0** | 12-bit JPEG Extended only | `[jpeg12]` (optional) |

## What this means

- **Personal use** (installing and running it yourself): no obligations beyond keeping these notices.
- **Redistributing medconv's source** (e.g. on GitHub): fine under MIT; dependencies are not included.
- **The standalone apps built by `.github/workflows/build.yml`** include all of the
  components above, `[jpeg12]` included. They are therefore distributed under **GPL-3.0**.
  Each app contains `BUNDLE_LICENSE.txt`, the full GPL/LGPL texts, every package's own
  licence file, `licenses/VERSIONS.txt` and the ffmpeg build configuration. Qt stays as
  replaceable shared libraries (onedir build).
- **Redistributing a bundled app** (PyInstaller, installer, Docker image, ...):
  - the ffmpeg binary is GPL-3.0: ship its license and offer its source
    (or swap it for an LGPL build without x264/x265);
  - Qt/PySide6 is LGPL-3.0: ship its license, keep the Qt libraries replaceable
    (no static linking), and offer the Qt source or a pointer to it;
  - if the optional `[jpeg12]` extra is bundled, the bundle as a whole must be GPL-3.0.
- **H.264 / HEVC** are covered by patent pools. Non-commercial personal use is normally
  covered; commercial distribution of an encoder may require patent licences.
