# Roadmap

Planned changes, not yet implemented. Done items move to `CHANGELOG.md`.

## 0.3.1

- **Display window in volume files.** NIfTI files written by Tomolux carry no display
  window, so viewers (Tomolux included) open them with an automatic, narrower contrast.
  Store the series' stored DICOM window (e.g. CT C 40 / W 400) in the standard NIfTI
  `cal_min`/`cal_max` fields (`C - W/2`, `C + W/2`), and read them back as the default
  window when loading NIfTI. Check how 3D Slicer and ITK-SNAP use these fields; look at
  whether NRRD/MetaImage have an equivalent (metadata keys only, no patient data).
  Values stay untouched: this only changes the initial contrast.
  Reported during the 0.3.0 user test on Windows (synthetic CT phantom).
