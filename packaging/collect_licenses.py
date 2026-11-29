"""Licence texts and versions of everything that goes into the standalone apps.

Used by tomolux.spec:
- ``collect(root, build)`` before the analysis: Python packages, Python itself, Qt,
  third-party texts fetched by fetch_third_party.py, and the bundled ffmpeg;
- ``prune_linux(binaries)`` after it: drops Qt plugins the apps do not use, and the
  system libraries that only they needed (GTK and friends);
- ``system_library_notices(binaries, build)``: the copyright files of the Linux system
  libraries that remain in the bundle.

Release builds set TOMOLUX_RELEASE_BUILD=1: then every expected piece must be present.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

LICENSE_NAMES = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)
# what the apps are built from: tomolux with its "gui" extra, plus the packaging-time
# helpers that PyInstaller embeds (its bootloader is GPL-2.0 with an exception that
# allows any licence for the result; no obligation, listed for completeness)
ROOTS = ("tomolux", "PySide6-Essentials")
RELEASE = os.environ.get("TOMOLUX_RELEASE_BUILD") == "1"


def _missing(what: str) -> None:
    if RELEASE:
        raise SystemExit(f"release build: {what} is missing")
    print(f"WARNING: {what} is missing (fine for a local test build, not for a release)")


def _requirements(name: str, extras: set[str]) -> list[tuple[str, set[str]]]:
    from packaging.markers import default_environment
    from packaging.requirements import Requirement

    out = []
    for text in distribution(name).requires or []:
        req = Requirement(text)
        env = default_environment()
        if req.marker is not None and not any(req.marker.evaluate({**env, "extra": e}) for e in (extras or {""})):
            continue
        out.append((req.name, set(req.extras)))
    return out


def shipped_distributions() -> list:
    """Installed distributions the apps are made of (dependency closure of ROOTS)."""
    seen: dict[str, object] = {}
    todo = [(name, {"gui"} if name == "tomolux" else set()) for name in ROOTS]
    while todo:
        name, extras = todo.pop()
        key = name.lower().replace("_", "-")
        if key in seen:
            continue
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue
        seen[key] = dist
        todo.extend(_requirements(name, extras))
    return sorted(seen.values(), key=lambda d: d.metadata["Name"].lower())  # type: ignore[attr-defined]


def _python_licence(out: Path) -> str:
    base = Path(sys.base_prefix)
    for candidate in (
        base / "LICENSE.txt",
        base / "LICENSE",
        base / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt",
        base / "Resources" / "LICENSE.txt",
    ):
        if candidate.is_file():
            dest = out / "Python"
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(candidate, dest / "LICENSE.txt")
            return f"Python=={sys.version.split()[0]}    PSF-2.0 (and bundled libraries, see Python/LICENSE.txt)"
    _missing("the Python licence (LICENSE.txt next to the interpreter)")
    return f"Python=={sys.version.split()[0]}    PSF-2.0"


def collect(root: Path, build: Path) -> list[tuple[str, str]]:
    out = build / "licenses"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    versions = [_python_licence(out)]
    for dist in shipped_distributions():
        name = dist.metadata["Name"]
        lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        versions.append(f"{name}=={dist.version}    {lic.splitlines()[0] if lic else ''}")
        copied = 0
        for f in dist.files or []:
            if LICENSE_NAMES.search(f.name):
                src = Path(dist.locate_file(f))
                if src.is_file():
                    dst = out / name / Path(*f.parts[-2:]) if "licenses" in f.parts else out / name / f.name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, dst)
                    copied += 1
        if not copied and name not in ("PySide6_Essentials", "shiboken6", "tomolux", "pyjpegls"):
            print(f"note: {name} ships no licence file in its wheel")
    try:
        from PySide6.QtCore import qVersion

        versions.append(f"Qt=={qVersion()}    LGPL-3.0-only (Qt for Python and Qt, see qt/)")
    except ImportError:
        pass

    # texts the wheels do not carry (Qt, ITK, GDCM + OpenSSL, libjpeg-turbo, ICU)
    third = root / "packaging" / "third_party" / "licenses"
    if third.is_dir():
        shutil.copytree(third, out, dirs_exist_ok=True)
        versions.append("third-party texts: " + (third / "versions.txt").read_text(encoding="utf-8").strip())
    else:
        _missing("packaging/third_party (run packaging/fetch_third_party.py)")

    # the ffmpeg program: our own build (packaging/ffmpeg) for releases
    ffdir = os.environ.get("TOMOLUX_FFMPEG_DIR")
    ffpath = root / ffdir if ffdir else None  # relative to the repository (absolute paths stay as they are)
    if ffpath and (ffpath / "licenses" / "ffmpeg").is_dir():
        shutil.copytree(ffpath / "licenses" / "ffmpeg", out / "ffmpeg", dirs_exist_ok=True)
        versions.append("ffmpeg: see ffmpeg/build-info.txt (GPL-2.0-or-later)")
    else:
        _missing("the ffmpeg built from source (TOMOLUX_FFMPEG_DIR)")

    (out / "VERSIONS.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")

    # full GPL/LGPL texts are kept in packaging/licenses (from the SPDX licence list)
    for name in ("GPL-2.0.txt", "GPL-3.0.txt", "LGPL-3.0.txt"):
        src = root / "packaging" / "licenses" / name
        if src.is_file():
            shutil.copyfile(src, out / name)
        else:
            _missing(f"packaging/licenses/{name}")

    datas = [(str(p), str(Path("licenses") / p.relative_to(out).parent)) for p in out.rglob("*") if p.is_file()]
    for name in ("LICENSE", "DISCLAIMER.md", "THIRD_PARTY_NOTICES.md", "README.md"):
        datas.append((str(root / name), "."))
    datas.append((str(root / "packaging" / "BUNDLE_LICENSE.txt"), "."))
    for name in ("LEGAL.md", "SECURITY.md", "DISCLAIMER.it.md"):
        datas.append((str(root / "docs" / name), "docs"))
    return datas


# --------------------------------------------------------------------------- Linux

# Qt plugins the apps do not use: embedded/kiosk platforms, input devices, and the GTK
# theme (which alone pulls GTK, ATK, Cairo, Pango and about thirty more libraries).
UNUSED_QT_PLUGINS = (
    "plugins/platformthemes/libqgtk3",
    "plugins/egldeviceintegrations/",
    "plugins/platforms/libqeglfs",
    "plugins/platforms/libqlinuxfb",
    "plugins/platforms/libqvnc",
    "plugins/platforms/libqvkkhrdisplay",
    "plugins/platforms/libqminimalegl",
    "plugins/generic/",
    "libQt6EglFSDeviceIntegration",
    "libQt6EglFsKmsSupport",
)


# LGPL system libraries present on every Linux desktop: used from the system instead of
# being copied into the app (glibc's libmvec, GLib, D-Bus, systemd, libgcrypt, ...).
SYSTEM_PROVIDED = (
    "libmvec.so",
    "libglib-2.0.so",
    "libgthread-2.0.so",
    "libdbus-1.so",
    "libsystemd.so",
    "libgcrypt.so",
    "libgpg-error.so",
    "libkeyutils.so",
)


def _is_system(path: str) -> bool:
    return path.startswith(("/usr/lib", "/lib", "/usr/local/lib/x86_64", "/usr/lib64"))


def prune_linux(binaries: list) -> list:
    """Drop unused Qt plugins, then any system library nothing left still needs."""
    if not sys.platform.startswith("linux"):
        return binaries
    from PyInstaller.depend.bindepend import get_imports

    kept = [b for b in binaries if not any(p in b[0].replace("\\", "/") for p in UNUSED_QT_PLUGINS)]
    needed: set[str] = set()
    stack = [b[1] for b in kept if not _is_system(b[1])]
    seen: set[str] = set()
    while stack:
        path = stack.pop()
        if path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        try:
            imports = get_imports(path)
        except Exception:  # noqa: BLE001 - not an ELF file
            continue
        for name, resolved in imports:
            needed.add(name)
            if resolved:
                stack.append(resolved)

    def keep(entry) -> bool:
        if not _is_system(entry[1]):
            return True
        name = Path(entry[0]).name
        used = name in needed or Path(entry[1]).name in needed
        return used and not name.startswith(SYSTEM_PROVIDED)

    result = [b for b in kept if keep(b)]
    dropped = len(binaries) - len(result)
    print(f"prune_linux: {dropped} unused Qt plugins and system libraries left out")
    return result


def system_library_notices(binaries: list, build: Path) -> list[tuple[str, str]]:
    """Debian/Ubuntu copyright files of the system libraries in the bundle (Linux only)."""
    if not sys.platform.startswith("linux") or not shutil.which("dpkg"):
        return []
    out = build / "licenses-system"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    lines = []
    for dest, src, _typ in binaries:
        if not _is_system(src):
            continue
        real = os.path.realpath(src)
        owner = subprocess.run(["dpkg", "-S", real], capture_output=True, text=True, check=False)
        if owner.returncode != 0:
            owner = subprocess.run(["dpkg", "-S", src], capture_output=True, text=True, check=False)
        if owner.returncode != 0:
            _missing(f"the package of system library {src}")
            continue
        package = owner.stdout.split(":", 1)[0].strip()
        version = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", package], capture_output=True, text=True, check=False
        ).stdout.strip()
        lines.append(f"{Path(dest).name}    {package} {version}")
        doc = Path("/usr/share/doc") / package / "copyright"
        if not doc.is_file():  # multiarch packages keep it under the base name
            doc = Path("/usr/share/doc") / package.split(":")[0] / "copyright"
        if doc.is_file():
            shutil.copyfile(doc, out / f"{package}.copyright")
        else:
            _missing(f"the copyright file of {package}")
    (out / "SYSTEM-LIBRARIES.txt").write_text(
        "Libraries of the build system (Ubuntu) included in this app, with their packages.\n"
        "Their sources are available from the Ubuntu archive (apt-get source PACKAGE=VERSION).\n\n"
        + "\n".join(sorted(set(lines)))
        + "\n",
        encoding="utf-8",
    )
    return [(str(p), "licenses/system") for p in out.iterdir() if p.is_file()]
