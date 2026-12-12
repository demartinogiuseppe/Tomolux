"""Demo video of the player on real, openly licensed (CC BY) exams, with a credits screen.

    QT_QPA_PLATFORM=offscreen python tools/demo_video_public.py OUT.mp4 \
        --ct CT_DIR --pt PET_DIR --us US_DIR [--lang it]

The exams are public, already de-identified datasets from the NCI Imaging Data Commons
(https://imaging.datacommons.cancer.gov), downloaded with idc-index; they are not stored
in this repository. The video ends with the attribution the CC BY licences require
(source, licence, changes made). Keep CREDITS in sync with the collections you pass.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections import deque
from dataclasses import replace
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from demo_video import ACCENT, BAR, BG, FPS, MUTED, TEXT, H, W, card, font, with_caption  # noqa: E402

CAPTIONS = {
    "it": {
        "title": ("Tomolux", "Immagini mediche per la didattica", "gratuito · open source · offline"),
        "scroll": "TC del torace: scorri le fette con la finestra del file",
        "coronal": "Piani coronale e sagittale, con le proporzioni corrette",
        "mpr": "Vista a 3 piani con mirino sincronizzato",
        "pet": "PET: mappe colore per medicina nucleare",
        "us_text": "Ecografia: il testo fuori dall'immagine, dove gli ecografi stampano i dati…",
        "us_masked": "…viene nascosto automaticamente, anche nei file esportati",
        "export": "Esporta in MP4 per le slide, PNG con barra di scala, PDF",
        "end": (
            "Tomolux",
            "github.com/demartinogiuseppe/Tomolux",
            "Non è un dispositivo medico · non per uso diagnostico",
        ),
        "credits_title": "Immagini: esami pubblici, già anonimizzati",
    },
    "en": {
        "title": ("Tomolux", "Medical images for teaching", "free · open source · offline"),
        "scroll": "Chest CT: scroll the slices with the file's own window",
        "coronal": "Coronal and sagittal planes, correctly proportioned",
        "mpr": "3-plane view with linked crosshair",
        "pet": "PET: colour maps for nuclear medicine",
        "us_text": "Ultrasound: text outside the image, where scanners print patient data…",
        "us_masked": "…is hidden automatically, in exported files too",
        "export": "Export MP4 for slides, PNG with scale bar, PDF",
        "end": (
            "Tomolux",
            "github.com/demartinogiuseppe/Tomolux",
            "Not a medical device · not for diagnostic use",
        ),
        "credits_title": "Images: public, already de-identified datasets",
    },
}

# Attribution required by the CC BY licences: source, licence, and the changes made.
CREDITS = [
    "Source: NCI Imaging Data Commons (Fedorov et al., RadioGraphics 2023)",
    "CT: LIDC-IDRI · doi:10.7937/K9/TCIA.2015.LO9QL9SX · CC BY 3.0",
    "PET: ACRIN-NSCLC-FDG-PET · doi:10.7937/tcia.2019.30ilqfcl · CC BY 3.0",
    "Ultrasound: B-mode and CEUS Liver · doi:10.7937/TCIA.2021.V4Z7-TC39 · CC BY 4.0",
    "Licences: creativecommons.org/licenses/by/3.0 and /by/4.0",
    "Changes: displayed in Tomolux (windowed, resliced, colour-mapped, resized, masked).",
    "No endorsement by the data providers is implied.",
]


def credits_card(title: str) -> Image.Image:
    im = Image.new("RGB", (W, H + BAR), BG)
    d = ImageDraw.Draw(im)
    f_title, f_line = font(40, True), font(24)
    d.text(((W - d.textlength(title, font=f_title)) / 2, 150), title, font=f_title, fill=ACCENT)
    y = 260
    for line in CREDITS:
        color = MUTED if line.startswith(("Licences", "Changes", "No endorsement")) else TEXT
        d.text(((W - d.textlength(line, font=f_line)) / 2, y), line, font=f_line, fill=color)
        y += 52
    return im


def changed_boxes(a: np.ndarray, b: np.ndarray, cell: int = 12) -> list[tuple[int, int, int, int]]:
    """Boxes around the areas that differ between two screenshots (coarse grid, 8-connected)."""
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2) > 40
    gh, gw = diff.shape[0] // cell, diff.shape[1] // cell
    grid = diff[: gh * cell, : gw * cell].reshape(gh, cell, gw, cell).any(axis=(1, 3))
    seen = np.zeros_like(grid)
    boxes = []
    for y0, x0 in zip(*np.nonzero(grid), strict=True):
        if seen[y0, x0]:
            continue
        queue, cells = deque([(y0, x0)]), []
        seen[y0, x0] = True
        while queue:
            y, x = queue.popleft()
            cells.append((y, x))
            for dy in (-2, -1, 0, 1, 2):  # bridge small gaps between letters
                for dx in (-2, -1, 0, 1, 2):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < gh and 0 <= nx < gw and grid[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        queue.append((ny, nx))
        ys, xs = [c[0] for c in cells], [c[1] for c in cells]
        boxes.append((min(xs) * cell - 4, min(ys) * cell - 4, (max(xs) + 1) * cell + 4, (max(ys) + 1) * cell + 4))
    return boxes


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--ct", type=Path, required=True)
    ap.add_argument("--pt", type=Path, required=True)
    ap.add_argument("--us", type=Path, required=True)
    ap.add_argument("--lang", choices=sorted(CAPTIONS), default="it")
    args = ap.parse_args(argv)
    text = CAPTIONS[args.lang]

    with tempfile.TemporaryDirectory() as tmp:
        os.environ["TOMOLUX_SETTINGS"] = str(Path(tmp) / "settings.ini")  # never touch the real preferences
        from PySide6.QtWidgets import QApplication

        from tomolux.gui.app import ExportDialog, MainWindow
        from tomolux.gui.settings import Settings, apply_language
        from tomolux.terms import TERMS_VERSION

        app = QApplication.instance() or QApplication(sys.argv[:1])
        apply_language(args.lang)
        writer = imageio_ffmpeg.write_frames(
            str(args.out),
            (W, H + BAR),
            fps=FPS,
            codec="libx264",
            pix_fmt_out="yuv420p",
            quality=8,
            output_params=["-movflags", "+faststart", "-profile:v", "high"],
            macro_block_size=8,
        )
        writer.send(None)

        def emit(im: Image.Image, seconds: float = 0.0, frames: int = 0) -> None:
            raw = np.ascontiguousarray(np.asarray(im.convert("RGB")))
            for _ in range(frames or max(1, round(seconds * FPS))):
                writer.send(raw)

        def pump() -> None:
            for _ in range(20):
                app.processEvents()

        def shot(widget) -> Image.Image:
            img = widget.grab().toImage().convertToFormat(widget.grab().toImage().Format.Format_RGB888)
            arr = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
            return Image.fromarray(arr[:, : img.width() * 3].reshape(img.height(), img.width(), 3).copy())

        def fade(a: Image.Image, b: Image.Image, seconds: float = 0.4) -> None:
            n = round(seconds * FPS)
            for i in range(1, n + 1):
                emit(Image.blend(a, b, i / n), frames=1)

        def scroll(frames, caption: str, step_frames: int = 2) -> Image.Image:
            for k in frames:
                win.set_frame(k, force=True)
                pump()
                emit(with_caption(shot(win), caption), frames=step_frames)
            return with_caption(shot(win), caption)

        win = MainWindow(Settings(language=args.lang, accepted_terms=TERMS_VERSION))
        win.resize(W, H)
        win.show()
        win.open_paths([args.ct, args.pt, args.us], wait=True)
        win.wait_for_tasks()
        ct = next(i for i, s in enumerate(win.series) if s.modality == "CT" and s.kind == "volume")
        pt = next(i for i, s in enumerate(win.series) if s.modality == "PT" and s.kind == "volume")
        us = next(i for i, s in enumerate(win.series) if s.modality == "US" and s.kind == "cine")

        title = card(text["title"])
        emit(title, 2.5)

        # chest CT: slices
        win.select_index(ct)
        n = win.current.num_frames
        lo, hi = n // 6, n * 5 // 6
        win.set_frame(lo, force=True)
        pump()
        fade(title, with_caption(shot(win), text["scroll"]))
        last = scroll(list(range(lo, hi, 2)) + list(range(hi, n // 2, -2)), text["scroll"])

        # coronal plane
        win.plane_combo.setCurrentIndex(win.plane_combo.findData("coronal"))
        pump()
        m = win.current.num_frames
        win.set_frame(m // 3, force=True)
        pump()
        fade(last, with_caption(shot(win), text["coronal"]))
        last = scroll(range(m // 3, m * 2 // 3, 6), text["coronal"])
        win.plane_combo.setCurrentIndex(win.plane_combo.findData("acquired"))
        pump()

        # 3-plane view
        win.set_frame(n // 2, force=True)
        win.set_layout("MPR")
        pump()
        mpr = with_caption(shot(win), text["mpr"])
        fade(last, mpr)
        emit(mpr, 2.6)
        win.set_layout("single")
        pump()

        # PET in its default colour map, coronal
        win.select_index(pt)
        win.plane_combo.setCurrentIndex(win.plane_combo.findData("coronal"))
        pump()
        p = win.current.num_frames
        win.set_frame(p // 3, force=True)
        pump()
        fade(mpr, with_caption(shot(win), text["pet"]))
        last = scroll(range(p // 3, p * 2 // 3, 2), text["pet"], step_frames=3)
        win.plane_combo.setCurrentIndex(win.plane_combo.findData("acquired"))
        pump()

        # ultrasound clip: text outside the image area shown, then masked
        def show_text(on: bool) -> None:  # as Settings -> "show burned-in text" does
            win.apply_settings(replace(win.settings, show_burned_text=on))
            pump()

        win.select_index(us)
        win.set_frame(0, force=True)
        show_text(True)
        shown = np.asarray(shot(win))
        show_text(False)
        hidden = np.asarray(shot(win))
        # only the image viewer: the side panels also change when the setting changes
        from PySide6.QtCore import QPoint

        top_left = win.view.mapTo(win, QPoint(0, 0))
        x0, y0 = top_left.x(), top_left.y()
        x1, y1 = x0 + win.view.width(), y0 + win.view.height()
        boxes = [
            (bx0 + x0, by0 + y0, bx1 + x0, by1 + y0)
            for bx0, by0, bx1, by1 in changed_boxes(shown[y0:y1, x0:x1], hidden[y0:y1, x0:x1])
        ]

        def marked(im: Image.Image) -> Image.Image:
            im = im.copy()
            d = ImageDraw.Draw(im)
            for box in boxes:
                d.rectangle(box, outline=(251, 191, 36), width=3)
            return im

        u = win.current.num_frames
        show_text(True)
        fade(last, with_caption(marked(shot(win)), text["us_text"]))
        for k in range(0, min(u, 30)):
            win.set_frame(k, force=True)
            pump()
            emit(with_caption(marked(shot(win)), text["us_text"]), frames=3)
        before = with_caption(marked(shot(win)), text["us_text"])
        show_text(False)
        fade(before, with_caption(marked(shot(win)), text["us_masked"]), 0.6)
        for k in range(min(u, 30), min(u, 70)):
            win.set_frame(k, force=True)
            pump()
            emit(with_caption(marked(shot(win)), text["us_masked"]), frames=3)
        last = with_caption(shot(win), text["us_masked"])

        # export dialog over the dimmed player
        win.select_index(ct)
        win.set_frame(n // 2, force=True)
        pump()
        back = Image.blend(shot(win).resize((W, H)), Image.new("RGB", (W, H), (0, 0, 0)), 0.55)
        dlg = ExportDialog(win, len(win.series), "~/Documenti/lezione", anonymize=True)
        for f in ("mp4", "png", "pdf"):
            dlg.formats[f].setChecked(True)
        dlg.annotate.setChecked(True)
        dlg.show()
        pump()
        dimg = shot(dlg)
        scale = min(1.0, (H - 40) / dimg.height, (W - 40) / dimg.width)
        dimg = dimg.resize((round(dimg.width * scale), round(dimg.height * scale)), Image.Resampling.LANCZOS)
        back.paste(dimg, ((W - dimg.width) // 2, (H - dimg.height) // 2))
        export = with_caption(back, text["export"])
        fade(last, export)
        emit(export, 3.2)
        dlg.close()

        end = card(text["end"])
        fade(export, end, 0.6)
        emit(end, 3.0)
        credits = credits_card(text["credits_title"])
        fade(end, credits, 0.6)
        emit(credits, 6.0)
        writer.close()
        win.close()
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
