"""Gather licence texts and versions of everything that goes into the bundle.

Called from medconv.spec; writes into build/licenses and returns PyInstaller datas.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from importlib.metadata import distributions
from pathlib import Path

LICENSE_NAMES = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)


def collect(root: Path, build: Path) -> list[tuple[str, str]]:
    out = build / "licenses"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    versions = []
    for dist in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = dist.metadata["Name"]
        if name.lower() in {
            "pip",
            "setuptools",
            "wheel",
            "pyinstaller",
            "pyinstaller-hooks-contrib",
            "pytest",
            "pluggy",
            "iniconfig",
            "packaging",
            "altgraph",
            "pyflakes",
        }:
            continue
        lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        versions.append(f"{name}=={dist.version}    {lic.splitlines()[0] if lic else ''}")
        for f in dist.files or []:
            if LICENSE_NAMES.search(f.name):
                src = Path(dist.locate_file(f))
                if src.is_file():
                    dst = out / name / f.name
                    dst.parent.mkdir(exist_ok=True)
                    shutil.copyfile(src, dst)
    try:
        from PySide6.QtCore import qVersion

        versions.append(f"Qt=={qVersion()}    LGPL-3.0-only")
    except ImportError:
        pass
    (out / "VERSIONS.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")

    import imageio_ffmpeg

    ff = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-version"], capture_output=True, text=True, check=False
    )
    (out / "ffmpeg-version.txt").write_text(ff.stdout or ff.stderr, encoding="utf-8")

    # full GPL/LGPL texts are kept in packaging/licenses (from the SPDX licence list);
    # GPL falls back to the copy shipped with pylibjpeg-libjpeg
    texts = root / "packaging" / "licenses"
    for name in ("GPL-3.0.txt", "LGPL-3.0.txt"):
        src = texts / name
        if src.is_file():
            shutil.copyfile(src, out / name)
    if not (out / "GPL-3.0.txt").exists():
        lib = out / "pylibjpeg-libjpeg" / "LICENSE"
        if lib.is_file():
            text = lib.read_text(encoding="utf-8")
            start = text.find("GNU GENERAL PUBLIC LICENSE")
            if start >= 0:
                (out / "GPL-3.0.txt").write_text(text[start:], encoding="utf-8")
    if not (out / "LGPL-3.0.txt").exists():
        print("WARNING: LGPL-3.0.txt not found; put it in packaging/licenses before distributing")

    datas = [(str(p), str(Path("licenses") / p.relative_to(out).parent)) for p in out.rglob("*") if p.is_file()]
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md"):
        datas.append((str(root / name), "."))
    datas.append((str(root / "packaging" / "BUNDLE_LICENSE.txt"), "."))
    for name in ("LEGAL.md", "SECURITY.md"):
        datas.append((str(root / "docs" / name), "docs"))
    return datas
