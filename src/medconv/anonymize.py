"""Basic DICOM de-identification (a pragmatic subset of the PS3.15 Basic Profile).

Legally this is pseudonymisation, not anonymisation: UIDs are remapped with a salted
hash, so whoever holds the salt and the originals can re-link records (GDPR Recital 26).

It removes or blanks patient/staff/institution identifiers, dates and private tags,
and remaps UIDs consistently. For ultrasound with valid Ultrasound Regions it also
blacks out the burned-in text outside the image areas (pixel data rewritten
uncompressed). Other burned-in text (screenshots, scanned films, ultrasound without
regions, text drawn inside the image area) survives and must be checked by eye.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset
from pydicom.pixels import apply_color_lut
from pydicom.uid import MPEGTransferSyntaxes, generate_uid

from .decoders import pixel_array
from .masking import Region, mask_pixels, normalize_rect, ultrasound_regions

REMOVE = [
    "PatientID",
    "OtherPatientIDs",
    "OtherPatientIDsSequence",
    "OtherPatientNames",
    "PatientBirthDate",
    "PatientBirthTime",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "PatientMotherBirthName",
    "MilitaryRank",
    "EthnicGroup",
    "PatientReligiousPreference",
    "MedicalRecordLocator",
    "PatientInsurancePlanCodeSequence",
    "IssuerOfPatientID",
    "AccessionNumber",
    "StudyID",
    "RequestAttributesSequence",
    "ReferencedPatientSequence",
    "InstitutionName",
    "InstitutionAddress",
    "InstitutionalDepartmentName",
    "StationName",
    "DeviceSerialNumber",
    "PlateID",
    "DetectorID",
    "ReferringPhysicianAddress",
    "ReferringPhysicianTelephoneNumbers",
    "RequestingService",
    "AdmissionID",
    "CurrentPatientLocation",
    "PerformedProcedureStepID",
    "ScheduledProcedureStepID",
    "RequestedProcedureID",
    "FillerOrderNumberImagingServiceRequest",
    "PlacerOrderNumberImagingServiceRequest",
    "ImageComments",
    "AdditionalPatientHistory",
    "PatientComments",
    "StudyComments",
    "AcquisitionComments",
    "TextComments",
    "Occupation",
    "CountryOfResidence",
    "RegionOfResidence",
]

_UID_KEEP = {
    "SOPClassUID",
    "TransferSyntaxUID",
    "MediaStorageSOPClassUID",
    "ReferencedSOPClassUID",
    "ImplementationClassUID",
    "CodingSchemeUID",
    "ContextGroupExtensionCreatorUID",
}


def _remap_uid(uid: str, salt: str) -> str:
    return generate_uid(entropy_srcs=[salt, uid])


# free-text fields that often carry names or clinical details (PS3.15 basic profile: X/Z)
DESCRIPTIONS = [
    "StudyDescription",
    "SeriesDescription",
    "ProtocolName",
    "PerformedProcedureStepDescription",
    "RequestedProcedureDescription",
    "ReasonForTheRequestedProcedure",
    "AdmittingDiagnosesDescription",
    "DerivationDescription",
    "ImageComments",
    "RequestedProcedureComments",
    "InterpretationText",
]
# PS3.15 "Retain Patient Characteristics Option"
CHARACTERISTICS = [
    "PatientAge",
    "PatientSex",
    "PatientSize",
    "PatientWeight",
    "EthnicGroup",
    "SmokingStatus",
    "PregnancyStatus",
    "PatientSexNeutered",
]
DATE_MODES = ("remove", "shift", "keep")


@dataclass
class AnonymizeOptions:
    """What to keep. Defaults follow the DICOM PS3.15 Basic Application Level Confidentiality Profile."""

    dates: str = "remove"  # remove | shift (keep intervals, secret per-patient offset) | keep
    keep_descriptions: bool = False
    keep_characteristics: bool = False  # age, sex, size, weight
    pseudonym: bool = True  # ANON-<hash> per patient instead of one shared "ANONYMOUS"

    def describe(self) -> str:
        parts = [f"dates {self.dates}"]
        if self.keep_descriptions:
            parts.append("descriptions kept")
        if self.keep_characteristics:
            parts.append("patient characteristics kept")
        return "; ".join(parts)


def patient_pseudonym(patient_id: str, salt: str) -> str:
    """Stable code for one patient within one salt (re-identifiable only with the salt)."""
    return "ANON-" + hashlib.sha256(f"{salt}|patient|{patient_id}".encode()).hexdigest()[:8].upper()


def date_offset_days(patient_id: str, salt: str) -> int:
    """Secret shift, the same for every file of a patient: 1 to 10 years back."""
    h = int(hashlib.sha256(f"{salt}|dates|{patient_id}".encode()).hexdigest()[:8], 16)
    return 365 + h % 3286


def _shift_date(value: str, days: int) -> str:
    value = str(value).strip()
    if len(value) < 8 or not value[:8].isdigit():
        return ""
    try:
        d = dt.date(int(value[:4]), int(value[4:6]), int(value[6:8])) - dt.timedelta(days=days)
    except ValueError:
        return ""
    return d.strftime("%Y%m%d") + value[8:]  # DT keeps its time part


def anonymize_dataset(
    ds: Dataset,
    salt: str = "medconv",
    patient_label: str | None = None,
    options: AnonymizeOptions | None = None,
) -> Dataset:
    opts = options or AnonymizeOptions()
    patient_id = str(ds.get("PatientID", "") or "") + "|" + str(ds.get("PatientName", "") or "")
    label = patient_label or (patient_pseudonym(patient_id, salt) if opts.pseudonym else "ANONYMOUS")
    offset = date_offset_days(patient_id, salt) if opts.dates == "shift" else 0

    ds.remove_private_tags()
    remove = set(REMOVE)
    if not opts.keep_descriptions:
        remove |= set(DESCRIPTIONS)
    if not opts.keep_characteristics:
        remove |= set(CHARACTERISTICS)
    for kw in remove:
        if kw in ds:
            delattr(ds, kw)

    def scrub(dataset: Dataset, elem) -> None:
        if elem.VR == "PN":
            elem.value = ""
        elif elem.VR in ("DA", "DT"):
            if opts.dates == "shift" and elem.value:
                if isinstance(elem.value, (list, pydicom.multival.MultiValue)):
                    elem.value = [_shift_date(v, offset) for v in elem.value]
                else:
                    elem.value = _shift_date(elem.value, offset)
            elif opts.dates != "keep":
                elem.value = ""
        elif elem.VR == "TM":
            if opts.dates == "remove":
                elem.value = ""
        elif elem.VR == "UI" and elem.keyword not in _UID_KEEP and elem.value:
            if isinstance(elem.value, (list, pydicom.multival.MultiValue)):
                elem.value = [_remap_uid(str(v), salt) for v in elem.value]
            else:
                elem.value = _remap_uid(str(elem.value), salt)

    ds.walk(scrub)
    ds.PatientName = label
    ds.PatientID = label
    ds.PatientIdentityRemoved = "YES"
    ds.DeidentificationMethod = ("medconv: " + opts.describe())[:64]
    if opts.dates == "shift":
        ds.LongitudinalTemporalInformationModified = "MODIFIED"
    elif opts.dates == "remove":
        ds.LongitudinalTemporalInformationModified = "REMOVED"

    meta = getattr(ds, "file_meta", None)
    if meta is not None and "SOPInstanceUID" in ds:
        meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
    return ds


_PALETTE_TAGS = (
    "RedPaletteColorLookupTableDescriptor",
    "GreenPaletteColorLookupTableDescriptor",
    "BluePaletteColorLookupTableDescriptor",
    "RedPaletteColorLookupTableData",
    "GreenPaletteColorLookupTableData",
    "BluePaletteColorLookupTableData",
    "SegmentedRedPaletteColorLookupTableData",
    "SegmentedGreenPaletteColorLookupTableData",
    "SegmentedBluePaletteColorLookupTableData",
    "PaletteColorLookupTableUID",
)

# anonymize_file() results
CLEAN = "clean"  # no burned-in text expected
MASKED = "masked"  # text outside the ultrasound regions was blacked out in the pixel data
UNMASKED = "unmasked"  # burned-in text may remain (no usable regions, video, or masking disabled)


def mask_pixel_data(ds: Dataset, extra: list[Region] | None = None) -> tuple[bool, str]:
    """Black out burned-in text in place: outside the Ultrasound Regions and inside the
    manual rectangles ``extra``. Returns (done, reason)."""
    rows, cols = int(ds.get("Rows", 0) or 0), int(ds.get("Columns", 0) or 0)
    regions, reason = ultrasound_regions(ds, rows, cols)
    hide = [normalize_rect(r, (rows, cols)) for r in extra or []]
    if not regions and not hide:
        return False, reason
    ts = getattr(getattr(ds, "file_meta", None), "TransferSyntaxUID", None)
    if ts in MPEGTransferSyntaxes:
        return False, "pixel masking of encapsulated video is not supported"
    arr = pixel_array(ds)  # YBR is converted to RGB
    photometric = str(ds.get("PhotometricInterpretation", "MONOCHROME2"))
    bits = int(ds.get("BitsStored", 8) or 8)
    if photometric == "PALETTE COLOR":
        arr = apply_color_lut(arr, ds)
        bits = 8 if arr.dtype == np.uint8 else 16
        photometric = "RGB"
        for kw in _PALETTE_TAGS:
            if kw in ds:
                delattr(ds, kw)
    elif int(ds.get("SamplesPerPixel", 1) or 1) == 3:
        photometric = "RGB"
    fill = (1 << bits) - 1 if photometric == "MONOCHROME1" else 0  # displayed as black
    if int(ds.get("PixelRepresentation", 0) or 0) == 1 and photometric.startswith("MONO"):
        fill = int(arr.min()) if photometric == "MONOCHROME2" else int(arr.max())
    arr = mask_pixels(arr, regions, hide, fill, multiframe=int(ds.get("NumberOfFrames", 1) or 1) > 1)
    ds.set_pixel_data(arr, photometric, bits, generate_instance_uid=False)
    return True, ""


def apply_pixel_mask(ds: Dataset, mask: np.ndarray) -> None:
    """Set the voxels where ``mask`` is True to the darkest stored value (e.g. air), in place."""
    arr = pixel_array(ds)
    nframes = int(ds.get("NumberOfFrames", 1) or 1)
    if arr.ndim == 2 and mask.ndim == 3 and mask.shape[0] == 1:
        mask = mask[0]
    if mask.shape != arr.shape[: mask.ndim] or arr.ndim not in (2, 3) or int(ds.get("SamplesPerPixel", 1) or 1) != 1:
        raise ValueError("pixel mask does not match the image")
    arr = arr.copy()
    arr[mask] = arr.min()
    photometric = str(ds.get("PhotometricInterpretation", "MONOCHROME2"))
    ds.set_pixel_data(arr, photometric, int(ds.get("BitsStored", 16) or 16), generate_instance_uid=False)
    if nframes > 1:
        ds.NumberOfFrames = nframes


def anonymize_file(
    src: Path,
    dst: Path,
    salt: str = "medconv",
    mask_pixels: bool = True,
    extra_masks: list[Region] | None = None,
    options: AnonymizeOptions | None = None,
    pixel_mask: np.ndarray | None = None,
) -> str:
    """Write a de-identified copy; returns CLEAN, MASKED or UNMASKED (see above).

    With ``mask_pixels`` (default), ultrasound images with valid Ultrasound Regions get
    the burned-in text outside those regions removed from the pixel data, and any
    ``extra_masks`` rectangles (x0, y0, x1, y1) are blacked out in every image.
    ``pixel_mask`` (bool, image-shaped) blanks arbitrary voxels, e.g. the face (defacing).
    """
    ds = pydicom.dcmread(src)
    risky = str(ds.get("BurnedInAnnotation", "")).upper() == "YES" or (
        str(ds.get("BurnedInAnnotation", "")).upper() != "NO"
        and str(ds.get("Modality", "")) in {"US", "IVUS", "OT", "SC", "XC", "ES", "GM"}
    )
    status = CLEAN if not risky else UNMASKED
    if mask_pixels and "PixelData" in ds:
        done, _reason = mask_pixel_data(ds, extra_masks)
        if done:
            status = MASKED
    if pixel_mask is not None and "PixelData" in ds:
        apply_pixel_mask(ds, pixel_mask)
    anonymize_dataset(ds, salt=salt, options=options)
    notes = []
    if status == MASKED:
        notes.append("burned-in text blacked out")
        ds.BurnedInAnnotation = "NO"  # text outside the image areas is gone from the pixels
    elif status == UNMASKED:
        ds.BurnedInAnnotation = "YES"  # say so explicitly: whoever receives the file must check it
    if pixel_mask is not None:
        notes.append("defaced")
    if notes:
        opts = options or AnonymizeOptions()
        # LO is limited to 64 characters: the pixel operations first, then the options
        ds.DeidentificationMethod = ("medconv: " + "; ".join([*notes, opts.describe()]))[:64]
    dst.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(dst, enforce_file_format=True)
    return status


@dataclass
class FileResult:
    output: Path
    status: str  # CLEAN / MASKED / UNMASKED
    modality: str
    sop_class: str
    defaced: bool
    input_sha256: str  # lets whoever holds the originals match them; identifies nobody by itself
    error: str = ""


LOG_NAME = "anonymization_log.csv"


def anonymize_files(
    files: list[Path],
    outdir: Path,
    salt: str,
    options: AnonymizeOptions | None = None,
    mask_pixels: bool = True,
    extra_masks: list[Region] | None = None,
    deface_volumes: bool = False,
    write_log: bool = True,
    progress=None,
    per_file_masks: dict[Path, list[Region]] | None = None,
) -> list[FileResult]:
    """Anonymize ``files`` into ``outdir`` (IM00001.dcm, ...) and write a PHI-free CSV log.

    With ``deface_volumes``, axial CT/MR head volumes among the inputs are defaced
    (experimental, see :mod:`medconv.deface`).
    """
    opts = options or AnonymizeOptions()
    pixel_masks: dict[Path, np.ndarray] = {}
    deface_notes: list[str] = []
    if deface_volumes:
        from .deface import DefaceError, deface_mask
        from .dicom import load_series

        for s in load_series(list(files)):
            if s.modality not in ("CT", "MR") or s.kind != "volume":
                continue
            try:
                mask = deface_mask(s)
            except DefaceError as exc:
                deface_notes.append(f"{s.label}: {exc}")
                continue
            if len(s.source_files) == mask.shape[0]:
                for f, m in zip(s.source_files, mask, strict=True):
                    pixel_masks[f] = m
            elif len(s.source_files) == 1:
                pixel_masks[s.source_files[0]] = mask
    results: list[FileResult] = []
    outdir.mkdir(parents=True, exist_ok=True)
    for n, src in enumerate(files, 1):
        if progress is not None:
            progress("Anonymizing", n, len(files))
        dst = outdir / f"IM{n:05d}.dcm"
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:16] if src.is_file() else ""
        try:
            status = anonymize_file(
                src,
                dst,
                salt=salt,
                mask_pixels=mask_pixels,
                extra_masks=list(extra_masks or []) + list((per_file_masks or {}).get(src, [])),
                options=opts,
                pixel_mask=pixel_masks.get(src),
            )
            hdr = pydicom.dcmread(dst, stop_before_pixels=True)
            results.append(
                FileResult(
                    dst,
                    status,
                    str(hdr.get("Modality", "")),
                    getattr(hdr.get("SOPClassUID"), "name", ""),
                    src in pixel_masks,
                    digest,
                )
            )
        except Exception as exc:  # noqa: BLE001 - logged, the batch goes on
            results.append(FileResult(dst, "error", "", "", False, digest, type(exc).__name__))
    if write_log:
        _write_log(outdir / LOG_NAME, results, opts, deface_notes)
    return results


def _write_log(path: Path, results: list[FileResult], opts: AnonymizeOptions, notes: list[str]) -> None:
    import csv

    from . import __version__

    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(f"# medconv {__version__} anonymization log, {dt.datetime.now():%Y-%m-%d %H:%M}\n")
        fh.write(f"# options: {opts.describe()}; pseudonyms {'on' if opts.pseudonym else 'off'}\n")
        for note in notes:
            fh.write(f"# not defaced: {note}\n")
        fh.write("# input paths are not recorded (folder names often contain patient names)\n")
        writer = csv.writer(fh)
        writer.writerow(["output", "modality", "sop_class", "burned_in_text", "defaced", "input_sha256", "error"])
        for r in results:
            writer.writerow(
                [
                    r.output.name,
                    r.modality,
                    r.sop_class,
                    r.status,
                    "yes" if r.defaced else "no",
                    r.input_sha256,
                    r.error,
                ]
            )
