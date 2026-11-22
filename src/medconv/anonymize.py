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

from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset
from pydicom.pixels import apply_color_lut
from pydicom.uid import MPEGTransferSyntaxes, generate_uid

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


def anonymize_dataset(ds: Dataset, salt: str = "medconv", patient_label: str = "ANONYMOUS") -> Dataset:
    ds.remove_private_tags()
    for kw in REMOVE:
        if kw in ds:
            delattr(ds, kw)

    def scrub(dataset: Dataset, elem) -> None:
        if elem.VR == "PN" or elem.VR in ("DA", "DT", "TM"):
            elem.value = ""
        elif elem.VR == "UI" and elem.keyword not in _UID_KEEP and elem.value:
            if isinstance(elem.value, (list, pydicom.multival.MultiValue)):
                elem.value = [_remap_uid(str(v), salt) for v in elem.value]
            else:
                elem.value = _remap_uid(str(elem.value), salt)

    ds.walk(scrub)
    ds.PatientName = patient_label
    ds.PatientID = patient_label
    ds.PatientIdentityRemoved = "YES"
    ds.DeidentificationMethod = "medconv basic profile; pixel data unchanged"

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
    arr = ds.pixel_array  # YBR is converted to RGB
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


def anonymize_file(
    src: Path, dst: Path, salt: str = "medconv", mask_pixels: bool = True, extra_masks: list[Region] | None = None
) -> str:
    """Write a de-identified copy; returns CLEAN, MASKED or UNMASKED (see above).

    With ``mask_pixels`` (default), ultrasound images with valid Ultrasound Regions get
    the burned-in text outside those regions removed from the pixel data, and any
    ``extra_masks`` rectangles (x0, y0, x1, y1) are blacked out in every image.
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
    anonymize_dataset(ds, salt=salt)
    if status == MASKED:
        ds.DeidentificationMethod = "medconv; burned-in text areas blacked out"  # LO: max 64
    dst.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(dst, enforce_file_format=True)
    return status
