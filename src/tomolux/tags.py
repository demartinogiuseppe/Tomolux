"""DICOM tag listing with patient data hidden by default.

Used by the player's tag browser and by ``tomolux tags``. A value is hidden when it may
identify a person: person names, dates and times, identifiers, institution and device
data, free-text comments, instance UIDs and every private tag (whose content is
unknown). Showing them is an explicit choice of the user.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pydicom
from pydicom.dataelem import DataElement
from pydicom.dataset import Dataset

from .anonymize import REMOVE

HIDDEN_TEXT = "•••"
MAX_VALUE = 200

IDENTIFYING_VR = {"PN", "DA", "DT", "TM", "AE"}  # AE titles name devices/sites
IDENTIFYING_KEYWORDS = set(REMOVE) | {
    "PatientName",
    "PatientID",
    "PatientAge",
    "PatientSize",
    "PatientWeight",
    "PatientSex",
    "StudyID",
    "AccessionNumber",
    "InstitutionName",
    "InstitutionAddress",
    "StationName",
    "DeviceSerialNumber",
    "OperatorsName",
    "PerformingPhysicianName",
    "ReferringPhysicianName",
    "RequestingPhysician",
    "NameOfPhysiciansReadingStudy",
    "PhysiciansOfRecord",
    "ProtocolName",
    "StudyDescription",
    "SeriesDescription",
    "PerformedProcedureStepDescription",
    "RequestedProcedureDescription",
    "ReasonForTheRequestedProcedure",
    "AdmittingDiagnosesDescription",
    "DerivationDescription",
    "ContentCreatorName",
}
# UIDs that describe *what* the data is rather than *whose* it is
NON_IDENTIFYING_UIDS = {
    "SOPClassUID",
    "MediaStorageSOPClassUID",
    "TransferSyntaxUID",
    "ImplementationClassUID",
    "ReferencedSOPClassUID",
    "CodingSchemeUID",
    "RelatedGeneralSOPClassUID",
    "OriginalSpecializedSOPClassUID",
}


@dataclass
class TagRow:
    depth: int
    tag: str  # "(0010,0010)"
    name: str
    vr: str
    value: str
    identifying: bool
    is_sequence: bool = False


def is_identifying(elem: DataElement) -> bool:
    if elem.tag.is_private:
        return True
    if elem.VR in IDENTIFYING_VR:
        return True
    if elem.keyword in IDENTIFYING_KEYWORDS:
        return True
    return elem.VR == "UI" and elem.keyword not in NON_IDENTIFYING_UIDS


def _value_text(elem: DataElement) -> str:
    if elem.keyword in ("PixelData", "FloatPixelData", "DoubleFloatPixelData") or elem.tag.group == 0x7FE0:
        size = len(elem.value) if isinstance(elem.value, (bytes, bytearray)) else 0
        return f"<pixel data, {size} bytes>"
    if elem.VR in ("OB", "OW", "OF", "OD", "OL", "OV", "UN"):
        size = len(elem.value) if isinstance(elem.value, (bytes, bytearray)) else 0
        return f"<binary, {size} bytes>"
    try:
        text = str(elem.value)
    except Exception:  # noqa: BLE001 - never fail on a malformed value
        text = "<unreadable>"
    text = text.replace("\r", " ").replace("\n", " ")
    return text if len(text) <= MAX_VALUE else text[:MAX_VALUE] + "…"


def tag_rows(ds: Dataset, reveal: bool = False) -> list[TagRow]:
    """Flatten ``ds`` (file meta + dataset, sequences nested) into display rows."""
    rows: list[TagRow] = []

    def walk(dataset: Dataset, depth: int) -> None:
        for elem in dataset:
            name = elem.name if elem.keyword or not elem.tag.is_private else f"Private {elem.name}"
            tag = f"({elem.tag.group:04X},{elem.tag.element:04X})"
            identifying = is_identifying(elem)
            if elem.VR == "SQ":
                n = len(elem.value or [])
                rows.append(TagRow(depth, tag, name, "SQ", f"{n} item(s)", identifying, True))
                for i, item in enumerate(elem.value or []):
                    rows.append(TagRow(depth + 1, "", f"Item {i + 1}", "", "", identifying, True))
                    walk(item, depth + 2)
                continue
            value = _value_text(elem)
            if identifying and not reveal and value:
                value = HIDDEN_TEXT
            rows.append(TagRow(depth, tag, name, elem.VR, value, identifying))

    meta = getattr(ds, "file_meta", None)
    if meta is not None:
        walk(meta, 0)
    walk(ds, 0)
    return rows


def read_tags(path: Path, reveal: bool = False) -> list[TagRow]:
    ds = pydicom.dcmread(path, stop_before_pixels=False, defer_size="1 KB")
    return tag_rows(ds, reveal)


def filter_rows(rows: list[TagRow], text: str) -> list[TagRow]:
    """Rows whose tag, name, VR or (shown) value contain ``text`` (case-insensitive)."""
    needle = text.strip().lower()
    if not needle:
        return rows
    return [r for r in rows if needle in f"{r.tag} {r.name} {r.vr} {r.value}".lower()]
