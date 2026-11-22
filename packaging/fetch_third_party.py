"""Licence texts and sources of components whose wheels do not carry them.

Run in CI (needs internet) in an environment with the app's packages installed:

    python packaging/fetch_third_party.py OUTDIR

OUTDIR/licenses/   goes into every app (collect_licenses.py copies it):
  qt/               Qt licence texts and the attributions of the third-party code inside Qt
  itk/              ITK (inside SimpleITK) and its third-party modules
  gdcm/             GDCM and the libraries it bundles, OpenSSL included
  libjpeg-turbo/    the JPEG library inside imagecodecs
  versions.txt      the versions these texts were taken from
OUTDIR/sources/    attached to each release next to the apps:
  qt-sources/       the Qt modules and PySide6/Shiboken6 sources (LGPL-3.0), as released

Everything is taken from the exact versions installed here, so the texts match the apps.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

LICENSE_FILE = re.compile(r"^(LICEN[CS]E|COPYING|COPYRIGHT|NOTICE|README\.ijg)([._-].*)?$", re.IGNORECASE)
# Qt modules whose libraries or plugins are in the apps
QT_MODULES = ("qtbase", "qtsvg", "qtimageformats", "qtwayland")


def _text(value) -> str:
    """qt_attribution.json fields are strings or lists of strings."""
    if isinstance(value, list):
        return "\n  ".join(str(v).strip() for v in value)
    return str(value).strip()


def fetch(*urls: str) -> bytes:
    """The first of these URLs that answers (alternative locations of the same file)."""
    errors = []
    for url in urls:
        req = urllib.request.Request(url, headers={"User-Agent": "medconv-build"})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310 - fixed https URLs
                data = resp.read()
            print(f"fetched {url} ({len(data) // 1024} KB)", flush=True)
            return data
        except Exception as exc:  # noqa: BLE001 - try the next location
            errors.append(f"{url}: {exc}")
    raise RuntimeError("could not download:\n  " + "\n  ".join(errors))


def licence_files(tar: tarfile.TarFile, dest: Path, keep=lambda path: True) -> int:
    """Copy every licence-like file of an archive, keeping its relative path."""
    count = 0
    for member in tar.getmembers():
        name = member.name.split("/", 1)[-1]  # drop the top folder
        if not member.isfile() or not keep(name) or not LICENSE_FILE.match(Path(name).name):
            continue
        if name.startswith(("/", "\\")) or ".." in Path(name).parts:  # never write outside dest
            continue
        data = tar.extractfile(member)
        if data is None:
            continue
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data.read())
        count += 1
    return count


def qt(out: Path, sources: Path) -> str:
    from PySide6 import __version__ as pyside_version
    from PySide6.QtCore import qVersion

    version = qVersion()
    major_minor = ".".join(version.split(".")[:2])
    dest = out / "qt"
    attributions: list[str] = []
    qt_src = sources / "qt-sources"
    qt_src.mkdir(parents=True, exist_ok=True)
    for module in QT_MODULES:
        name = f"{module}-everywhere-src-{version}.tar.xz"
        data = fetch(
            f"https://download.qt.io/official_releases/qt/{major_minor}/{version}/submodules/{name}",
            f"https://download.qt.io/archive/qt/{major_minor}/{version}/submodules/{name}",
        )
        (qt_src / name).write_bytes(data)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tar:
            # the SPDX licence texts of the module, and every third-party attribution
            licence_files(tar, dest / module, keep=lambda p: p.startswith("LICENSES/") or "3rdparty" in p)
            for member in tar.getmembers():
                if member.isfile() and member.name.endswith("qt_attribution.json"):
                    raw = tar.extractfile(member).read().decode("utf-8", "replace")  # type: ignore[union-attr]
                    try:  # some files have raw control characters in their strings
                        entries = json.loads(raw, strict=False)
                    except json.JSONDecodeError:
                        attributions.append(f"(unparsed) {member.name.split('/', 1)[-1]}\n{raw}\n")
                        continue
                    for e in entries if isinstance(entries, list) else [entries]:
                        attributions.append(
                            f"{_text(e.get('Name', '?'))} {_text(e.get('Version', ''))}\n"
                            f"  in {module} ({member.name.split('/', 1)[-1].rsplit('/', 1)[0]})\n"
                            f"  licence: {_text(e.get('License', '?'))} ({_text(e.get('LicenseId', ''))})\n"
                            f"  {_text(e.get('Copyright', ''))}\n"
                        )
    (dest / "THIRD-PARTY-ATTRIBUTIONS.txt").write_text(
        f"Third-party code inside Qt {version} (from the qt_attribution.json files of its sources)\n\n"
        + "\n".join(attributions),
        encoding="utf-8",
    )
    name = f"pyside-setup-everywhere-src-{pyside_version}.tar.xz"
    base = f"QtForPython/pyside6/PySide6-{pyside_version}-src"
    data = fetch(
        f"https://download.qt.io/official_releases/{base}/{name}",
        f"https://download.qt.io/archive/qt-for-python/{base}/{name}",
        f"https://download.qt.io/official_releases/{base}/pyside-setup-opensource-src-{pyside_version}.tar.xz",
    )
    (qt_src / name).write_bytes(data)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tar:
        licence_files(tar, dest / "pyside-setup", keep=lambda p: p.startswith("LICENSES/") or p.count("/") == 0)
    # the PySide6 wheels for Linux also carry ICU
    from PySide6 import __file__ as pyside_init

    icu = sorted(Path(pyside_init).parent.glob("Qt/lib/libicuuc.so.*"))
    if icu:
        major = icu[-1].name.rsplit(".", 1)[-1]
        (dest / "ICU-LICENSE").write_bytes(
            fetch(
                f"https://raw.githubusercontent.com/unicode-org/icu/release-{major}-1/icu4c/LICENSE",
                f"https://raw.githubusercontent.com/unicode-org/icu/release-{major}-2/icu4c/LICENSE",
                f"https://raw.githubusercontent.com/unicode-org/icu/maint/maint-{major}/icu4c/LICENSE",
            )
        )
    return f"Qt {version}, PySide6/Shiboken6 {pyside_version}" + (f", ICU {major}" if icu else "")


def itk(out: Path) -> str:
    import SimpleITK as sitk

    v = sitk.Version
    version = f"{v.ITKMajorVersion()}.{v.ITKMinorVersion()}.{v.ITKPatchVersion()}"  # ITKVersionString is "5.4"
    data = fetch(
        f"https://github.com/InsightSoftwareConsortium/ITK/releases/download/v{version}/InsightToolkit-{version}.tar.gz",
        f"https://github.com/InsightSoftwareConsortium/ITK/archive/refs/tags/v{version}.tar.gz",
    )
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        n = licence_files(tar, out / "itk", keep=lambda p: p.count("/") == 0 or p.startswith("Modules/ThirdParty/"))
    return f"ITK {version} ({n} files; SimpleITK {sitk.Version.VersionString()})"


def gdcm(out: Path) -> str:
    import gdcm as gdcm_module

    version = gdcm_module.Version.GetVersion()
    data = fetch(
        f"https://github.com/malaterre/GDCM/archive/refs/tags/v{version}.tar.gz",
        f"https://github.com/malaterre/GDCM/archive/refs/tags/{version}.tar.gz",
    )
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        licence_files(tar, out / "gdcm", keep=lambda p: p.count("/") == 0 or p.startswith("Utilities/"))
    # the python-gdcm wheel also bundles OpenSSL 1.1.1 (libssl/libcrypto)
    openssl = ""
    for lib in Path(gdcm_module.__file__).resolve().parents[1].glob("python_gdcm*/*"):
        m = re.search(r"(1\.1\.1[a-z]?)", lib.name)
        if m and ("ssl" in lib.name or "crypto" in lib.name):
            openssl = m.group(1)
    if not openssl:  # macOS / Windows wheels name the libraries differently: take the newest 1.1.1
        openssl = "1.1.1w"
    tag = "OpenSSL_" + openssl.replace(".", "_")
    (out / "gdcm" / "OpenSSL-LICENSE").write_bytes(
        fetch(f"https://raw.githubusercontent.com/openssl/openssl/{tag}/LICENSE")
    )
    return f"GDCM {version}, OpenSSL {openssl} licence"


def libjpeg_turbo(out: Path) -> str:
    import imagecodecs

    version = imagecodecs.jpeg8_version().split()[-1].split("/")[0]  # "libjpeg_turbo 3.2.1/8.0"
    dest = out / "libjpeg-turbo"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("LICENSE.md", "README.ijg"):
        (dest / name).write_bytes(
            fetch(
                f"https://raw.githubusercontent.com/libjpeg-turbo/libjpeg-turbo/{version}/{name}",
                f"https://raw.githubusercontent.com/libjpeg-turbo/libjpeg-turbo/main/{name}",
            )
        )
    return f"libjpeg-turbo {version} (imagecodecs {imagecodecs.__version__})"


def pyjpegls(out: Path) -> str:
    """pyjpegls ships no licence file in its wheel: take its own and CharLS's."""
    from importlib.metadata import version as dist_version

    version = dist_version("pyjpegls")
    dest = out / "pyjpegls"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "LICENSE").write_bytes(
        fetch(
            f"https://raw.githubusercontent.com/pydicom/pyjpegls/v{version}/license.txt",
            f"https://raw.githubusercontent.com/pydicom/pyjpegls/{version}/license.txt",
            "https://raw.githubusercontent.com/pydicom/pyjpegls/main/license.txt",
        )
    )
    (dest / "CharLS-LICENSE.md").write_bytes(
        fetch(
            "https://raw.githubusercontent.com/team-charls/charls/main/LICENSE.md",
            "https://raw.githubusercontent.com/team-charls/charls/master/LICENSE.md",
        )
    )
    return f"pyjpegls {version} and CharLS licences"


def main(argv: list[str]) -> int:
    out = Path(argv[0])
    if out.exists():
        shutil.rmtree(out)
    lic, src = out / "licenses", out / "sources"
    lic.mkdir(parents=True)
    src.mkdir(parents=True)
    lines = [qt(lic, src), itk(lic), gdcm(lic), libjpeg_turbo(lic), pyjpegls(lic)]
    (lic / "versions.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
