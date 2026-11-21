"""Basic DICOM de-identification (a pragmatic subset of the PS3.15 Basic Profile).

Legally this is pseudonymisation, not anonymisation: UIDs are remapped with a salted
hash, so whoever holds the salt and the originals can re-link records (GDPR Recital 26).

It removes or blanks patient/staff/institution identifiers, dates and private tags,
and remaps UIDs consistently. It does NOT touch pixel data: text burned into the
image (common in ultrasound and screenshots) survives and must be checked by eye.
"""

from __future__ import annotations

from pathlib import Path

import pydicom
from pydicom.dataset import Dataset
from pydicom.uid import generate_uid

REMOVE = [
    "PatientID", "OtherPatientIDs", "OtherPatientIDsSequence", "OtherPatientNames",
    "PatientBirthDate", "PatientBirthTime", "PatientAddress", "PatientTelephoneNumbers",
    "PatientMotherBirthName", "MilitaryRank", "EthnicGroup", "PatientReligiousPreference",
    "MedicalRecordLocator", "PatientInsurancePlanCodeSequence", "IssuerOfPatientID",
    "AccessionNumber", "StudyID", "RequestAttributesSequence", "ReferencedPatientSequence",
    "InstitutionName", "InstitutionAddress", "InstitutionalDepartmentName",
    "StationName", "DeviceSerialNumber", "PlateID", "DetectorID",
    "ReferringPhysicianAddress", "ReferringPhysicianTelephoneNumbers",
    "RequestingService", "AdmissionID", "CurrentPatientLocation",
    "PerformedProcedureStepID", "ScheduledProcedureStepID", "RequestedProcedureID",
    "FillerOrderNumberImagingServiceRequest", "PlacerOrderNumberImagingServiceRequest",
    "ImageComments", "AdditionalPatientHistory", "PatientComments",
    "StudyComments", "AcquisitionComments", "TextComments",
    "Occupation", "CountryOfResidence", "RegionOfResidence",
]

_UID_KEEP = {"SOPClassUID", "TransferSyntaxUID", "MediaStorageSOPClassUID", "ReferencedSOPClassUID",
             "ImplementationClassUID", "CodingSchemeUID", "ContextGroupExtensionCreatorUID"}


def _remap_uid(uid: str, salt: str) -> str:
    return generate_uid(entropy_srcs=[salt, uid])


def anonymize_dataset(ds: Dataset, salt: str = "medconv", patient_label: str = "ANONYMOUS") -> Dataset:
    ds.remove_private_tags()
    for kw in REMOVE:
        if kw in ds:
            delattr(ds, kw)

    def scrub(dataset: Dataset, elem) -> None:
        if elem.VR == "PN":
            elem.value = ""
        elif elem.VR in ("DA", "DT", "TM"):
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


def anonymize_file(src: Path, dst: Path, salt: str = "medconv") -> bool:
    """Write a de-identified copy. Returns True if burned-in text may be present."""
    ds = pydicom.dcmread(src)
    burned = str(ds.get("BurnedInAnnotation", "")).upper() != "NO" and str(ds.get("Modality", "")) in {
        "US", "OT", "SC", "XC", "ES", "GM"
    }
    anonymize_dataset(ds, salt=salt)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(dst, enforce_file_format=True)
    return burned
