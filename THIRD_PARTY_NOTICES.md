# Third-party components

medconv's own code is MIT-licensed (see `LICENSE`). The source repository does not
vendor third-party code: the packages below are installed from PyPI as dependencies,
each under its own licence. The standalone apps contain them, and their exact versions
are pinned in `packaging/constraints.txt`.

| Component | License | Used for |
|---|---|---|
| pydicom | MIT | DICOM parsing |
| pylibjpeg, pylibjpeg-openjpeg (OpenJPEG) | MIT (OpenJPEG: BSD-2-Clause) | JPEG 2000 |
| python-gdcm (GDCM) | Apache-2.0 wrapper; GDCM BSD-3-Clause, with CharLS, OpenJPEG, IJG libjpeg, zlib, expat, socket++ and **OpenSSL 1.1.1** (OpenSSL/SSLeay licence) | fallback decoder, run in a separate process |
| pyjpegls (CharLS) | MIT (CharLS: BSD-3-Clause) | JPEG-LS |
| imagecodecs (JPEG module only) with libjpeg-turbo | BSD-3-Clause; libjpeg-turbo: IJG, BSD-3-Clause, zlib | 12-bit and lossless JPEG |
| numpy (with OpenBLAS) | BSD-3-Clause and others | arrays |
| Pillow (with libjpeg-turbo, libpng, libtiff, FreeType, ...) | MIT-CMU and bundled-library licences | PNG/JPEG/TIFF/GIF writing |
| nibabel | MIT | NIfTI / Analyze / MGH / ECAT 7 reading; NIfTI and Analyze writing |
| SimpleITK with ITK | Apache-2.0; ITK third-party modules under their own licences | NRRD, MetaImage, GIPL reading; NRRD and MetaImage writing |
| imageio-ffmpeg | BSD-2-Clause | runs ffmpeg |
| **ffmpeg** with x264 and x265, built by `packaging/ffmpeg/build.sh` | **GPL-2.0-or-later** | video decoding and encoding, run as a separate program |
| **PySide6-Essentials, Shiboken6, Qt 6** (with ICU on Linux) | **LGPL-3.0** (Qt's third-party code under its own licences) | desktop player |
| Python | PSF-2.0 | runtime |
| Linux only: X11/XCB, fontconfig, FreeType, libpng, zlib, libstdc++ and a few more system libraries | MIT, BSD, zlib, FreeType, GPL-3.0 with GCC Runtime Library Exception, ... | runtime |

When medconv is installed from source, `pip install -e .` uses imageio-ffmpeg's own
ffmpeg download (a GPL-3.0 build) instead of the one above.

## The standalone apps

- **Notices.** Each app contains, in its `licenses` folder: the licence file of every
  package; Python's licence; the Qt, PySide6 and ICU texts with the attributions of all
  third-party code inside Qt (`qt/THIRD-PARTY-ATTRIBUTIONS.txt`); ITK's and GDCM's
  third-party licences, OpenSSL's licence; ffmpeg's, x264's and x265's licences with
  the ffmpeg build information; on Linux, the copyright files of the system libraries
  included (`system/`); and `VERSIONS.txt` with every version.
- **Licence of the bundle.** No GPL code runs inside the app's own process: the apps are
  medconv (MIT) with permissively licensed libraries and Qt under the LGPL. ffmpeg is a
  separate program that the app starts, distributed alongside it under the GPL.
- **Corresponding source.** Every release that contains apps also has, as attached files:
  - `ffmpeg-sources.tar.gz`: the exact ffmpeg, x264 and x265 sources built, with the
    build script and options;
  - `qt*-everywhere-src-*.tar.xz` and `pyside-setup-everywhere-src-*.tar.xz`: the Qt
    modules and the Qt for Python (PySide6/Shiboken6) sources of the version used;
  - medconv's own source (GitHub's source archive of the release tag).
- **LGPL.** Qt and PySide6 stay separate shared libraries in the app folder, so they can
  be replaced with compatible builds.
- **Linux.** Common LGPL system libraries (GLib, D-Bus, systemd, libgcrypt, ...) are not
  copied into the app: the system's own copies are used.

## Patents

H.264 and HEVC (H.265) are covered by patents managed by patent pools. medconv is
free, non-commercial software and does not include patent licences. Anyone who
redistributes it commercially, or builds products on it, should check whether they need
them. MPEG-2 patents have expired.

## Trademarks

DICOM® is the registered trademark of the National Electrical Manufacturers Association
(NEMA) for its standards publications relating to digital communications of medical
information. medconv is not affiliated with or endorsed by NEMA. Other names are
trademarks of their owners and are used only to describe compatibility.
