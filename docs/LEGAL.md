# Legal and privacy notes

*Practical notes written while building the tool. They are not legal advice. Have a
lawyer or your data protection officer check them before any use beyond personal
or professional use on your own computer.*

**Terms of use:** [DISCLAIMER.md](../DISCLAIMER.md) ([italiano](DISCLAIMER.it.md)): not a
medical device, provided "as is" without warranty, no liability for improper use or bugs to
the extent permitted by law. The player asks every user to accept them at first start;
`medconv terms` prints them.

## 1. Intended purpose: not a medical device

medconv is a **viewer and format converter**. Its stated intended purpose is viewing,
teaching, archiving copies and sharing images. It is **not** for diagnosis, monitoring,
treatment decisions or any other medical purpose.

- Under the EU MDR (Regulation 2017/745), software is a medical device when its
  *manufacturer* intends it for a medical purpose (Art. 2(1)). Classification of software
  follows Rule 11 and the MDCG 2019-11 guidance (rev.1, June 2025). Software that only
  stores, displays, converts or transmits data without altering it for a medical purpose
  is generally not a medical device. Display software that is *intended* to support
  diagnosis can be one.
- MDR obligations apply when a device is **placed on the market or put into service**.
  Writing and using a tool for yourself is neither. That changes if you sell it, give it
  to others or deploy it in a clinic. In particular, offering it to clinicians "to read
  exams" would give it a medical intended purpose.
- What the code does to stay on the safe side:
  - the window title, status bar and About box say "Not a medical device — not for diagnostic use";
  - the player shows the terms of use at first start and cannot be used without accepting them;
  - the command line states them in `--help`, `--version` and `medconv terms`;
  - exported PDF contact sheets carry a "not a medical device" footer;
  - the README states the same intended purpose;
  - no measurement, annotation, CAD or AI features (these push software towards
    Class IIa or higher).
- Exported images are not diagnostic-quality copies. They can be windowed (16-bit reduced
  to 8-bit), resampled (pixel aspect, scale) and lossy-compressed (JPEG, H.264, GIF palette).
  Always keep the original DICOM.

## 2. Personal data (GDPR)

Medical images are **health data**, a special category under GDPR Art. 9.

| Situation | GDPR applies? | Notes |
|---|---|---|
| Your own exams, or family's, on your own PC for personal reasons | No: household exemption, Art. 2(2)(c) | Still handle carefully |
| Patients' exams handled as a professional (clinician, researcher, student) | **Yes** | Need a lawful basis (Art. 6 + Art. 9(2)), security (Art. 32), your organisation's rules |
| Sharing exported images (publication, teaching, chat apps) | **Yes**, unless truly anonymous | See below |

### Anonymization options

- **Pseudonyms, shifted dates and a shared secret** are pseudonymisation. Whoever holds the
  secret and the originals can re-link the data. Keep the secret apart from the shared
  files, or use a random one per run.
- **Defacing is experimental.** It reduces, but does not remove, the risk that a head
  CT/MR is recognisable from a 3D reconstruction. Check every defaced volume visually.
- **The audit log** contains no personal data and no input paths, so it can be stored with
  the anonymized files.

### Anonymous vs pseudonymous
- `medconv anonymize` removes or blanks names, IDs, dates, institution data and private
  tags, and remaps UIDs with a salted hash. That is **pseudonymisation**: whoever holds the
  salt and the originals can re-link the data. Under GDPR (Recital 26) pseudonymised data
  is still personal data.
- Converting to PNG/MP4 strips all DICOM metadata. The **pixels can still identify** a person:
  - burned-in text: name, date of birth and hospital are often printed on ultrasound,
    screenshots, scanned films and endoscopy overlays;
  - faces: a head CT/MR can be 3D-reconstructed into a recognisable face;
  - rare anatomy, implants or the context of the case.
- For **ultrasound**, medconv blacks out everything outside the image regions recorded by
  the scanner (Ultrasound Regions). This is on by default in exports, in the player and in
  `medconv anonymize`. It removes the usual header and footer text (name, date, hospital),
  but not text drawn inside the image area, and it never guesses when the regions are
  missing or stale.
- For everything else (screenshots, scanned films, endoscopy, ultrasound without usable
  regions) medconv flags likely burned-in text but does not remove it. Check exported
  frames by eye before sharing.
- Free-text DICOM fields kept by `anonymize` (series/study/protocol description) are
  occasionally misused for names. Inspect them before sharing anonymised DICOM.

## 3. What the software does with data

- **Runs fully offline.** There is no network code, telemetry or update check. Verified by
  source search; the only external process is the local ffmpeg binary.
- **No PHI in outputs or the UI.**
  - output file names are `<modality>_S<series>_<hash>`;
  - PNG/JPEG/TIFF/GIF/MP4 are written without DICOM metadata, and MP4 with
    `-map_metadata -1`;
  - audio tracks of input videos are dropped;
  - volume files (NIfTI, NRRD, MetaImage, Analyze, Interfile) hold only the voxel grid,
    its geometry and the note "not for diagnostic use"; the patient fields of the formats
    (e.g. Analyze `db_name`, NIfTI `aux_file`) are left empty; ECAT input headers are read
    for technical fields only;
  - the player and `medconv info` show technical metadata only (no patient, physician,
    institution or date fields).
- **Minimal persistent state.** The player stores three preferences only: language,
  anonymization and "show burned-in text". There is no recent-file list and no paths, so
  no folder names (which often contain patient names) are written to disk.
- **Temporary files.** Video bitstreams extracted from DICOM go into a private
  (mode 0700) temp folder, which is deleted when the program exits. After a hard crash,
  the OS temp-folder cleanup removes them.
- Tests use only synthetic data and the public sample files shipped with pydicom and nibabel.

## 4. Licences

See `THIRD_PARTY_NOTICES.md`. In short:
- medconv is MIT; the other libraries inside the app are under permissive licences,
  except Qt/PySide6 (LGPL-3.0, kept as replaceable shared libraries);
- the bundled ffmpeg is a separate program built from source with x264/x265
  (GPL-2.0-or-later);
- every release with apps also carries the complete corresponding source of these
  (L)GPL components, and each app contains all licence texts and attributions.

The volume formats (NIfTI, NRRD, MetaImage, Analyze 7.5, Interfile 3.3) and the ECAT 7
reader were written from the public format specifications, with nibabel (MIT) and SimpleITK
(Apache-2.0). No code of (X)MedCon (LGPL/GPL) or of other converters was copied or consulted;
dcm2niix (BSD) was run only as an independent check of the results.

None of this restricts personal use. It matters only when you redistribute a packaged build.

**Patents.** H.264 and HEVC are covered by patent pools; medconv includes no patent
licence. This is the usual situation of free, non-commercial video software; commercial
redistributors should check whether they need licences.

**Trademarks.** DICOM® is the registered trademark of NEMA for its standards publications
relating to digital communications of medical information. medconv is not affiliated with
or endorsed by NEMA.

## 5. Other EU rules checked

- **European Health Data Space (Reg. 2025/327)**: its obligations target EHR systems placed
  on the market and health-data access services. A personal tool is out of scope; a product
  sold to hospitals would need a fresh assessment, as medical imaging is in the second
  priority group of data categories.
- **AI Act**: medconv contains no AI system.
