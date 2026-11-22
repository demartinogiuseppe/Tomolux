# PyInstaller spec: builds one folder ("onedir") with two programs sharing the same libraries:
#   medconv-view  the desktop player (no console window)
#   medconv       the command line tool
# On macOS the folder becomes medconv.app. Build with:  pyinstaller packaging/medconv.spec
# ruff: noqa
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT / "packaging"))
from collect_licenses import collect, prune_linux, system_library_notices  # noqa: E402

datas = collect(ROOT, Path(workpath))
datas += collect_data_files("medconv")  # translations
# ffmpeg: the program built from source by packaging/ffmpeg/build.sh (releases), or
# imageio-ffmpeg's own binary for local test builds only (see collect_licenses)
FFMPEG_DIR = os.environ.get("MEDCONV_FFMPEG_DIR")
ffmpeg_bins = []
if FFMPEG_DIR:
    exe = (ROOT / FFMPEG_DIR) / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    ffmpeg_bins = [(str(exe), "ffmpeg")]
else:
    datas += collect_data_files("imageio_ffmpeg", includes=["binaries/*"])
datas += collect_data_files("gdcm")
datas += collect_data_files("pydicom")
datas += collect_data_files("nibabel")
# decoder plugins are discovered through package metadata (entry points)
for dist in ("pydicom", "pylibjpeg", "pylibjpeg-openjpeg", "pyjpegls", "python-gdcm", "imagecodecs",
             "imageio-ffmpeg", "nibabel", "SimpleITK", "numpy", "pillow", "medconv"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        print(f"WARNING: no metadata for {dist}")

binaries = collect_dynamic_libs("gdcm") + collect_dynamic_libs("SimpleITK") + ffmpeg_bins
hidden = (
    collect_submodules("pydicom.pixels")
    + collect_submodules("pylibjpeg")
    + ["openjpeg", "jpeg_ls", "_CharLS", "gdcm", "_gdcmswig"]
    # imagecodecs: only the JPEG codec (libjpeg-turbo) is bundled, not its other ~70 codecs
    + ["imagecodecs", "imagecodecs.imagecodecs", "imagecodecs._jpeg", "imagecodecs._shared",
       "imagecodecs._shared_cython"]
    + collect_submodules("medconv")
)
excludes = ["tkinter", "matplotlib", "IPython", "PyQt5", "PyQt6", "pytest", "PySide6.QtWebEngineCore",
            "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia"]

common = dict(pathex=[str(ROOT / "src"), str(ROOT / "packaging")], binaries=binaries, datas=datas, hiddenimports=hidden,
              excludes=excludes, noarchive=False)
a_gui = Analysis([str(ROOT / "packaging" / "entry_gui.py")], **common)
a_cli = Analysis([str(ROOT / "packaging" / "entry_cli.py")], **common)
# release builds: imageio-ffmpeg's own ffmpeg download (pulled in by its PyInstaller hook)
# must not be in the app, only the program built from source
if FFMPEG_DIR:
    for a in (a_gui, a_cli):
        a.datas = [d for d in a.datas if "imageio_ffmpeg/binaries" not in d[0].replace("\\", "/")]
        a.binaries = [b for b in a.binaries if "imageio_ffmpeg/binaries" not in b[0].replace("\\", "/")]

# Linux: no unused Qt plugins (GTK theme, kiosk platforms) nor the libraries only they need
a_gui.binaries = prune_linux(a_gui.binaries)
a_cli.binaries = prune_linux(a_cli.binaries)
system_notices = [(str(Path(dest) / Path(src).name), src, "DATA")
                  for src, dest in system_library_notices(a_gui.binaries + a_cli.binaries, Path(workpath))]
pyz_gui = PYZ(a_gui.pure)
pyz_cli = PYZ(a_cli.pure)

exe_gui = EXE(pyz_gui, a_gui.scripts, [], exclude_binaries=True, name="medconv-view",
              console=False, upx=False, argv_emulation=False)
exe_cli = EXE(pyz_cli, a_cli.scripts, [], exclude_binaries=True, name="medconv",
              console=True, upx=False)

coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas,
               exe_cli, a_cli.binaries, a_cli.datas, system_notices,
               strip=False, upx=False, name="medconv")

if sys.platform == "darwin":
    app = BUNDLE(coll, name="medconv.app", bundle_identifier="io.github.medconv",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.2.1",
                             "LSApplicationCategoryType": "public.app-category.utilities"})
