# Notes for AI coding assistants

- The GitHub workflows `tests` and `fuzz` run **only manually** (maintainer's choice; the
  repository is public, so they are free). After any code change, and before any release,
  **remind the maintainer to run them** (Actions -> tests / fuzz -> Run workflow), or offer
  to trigger them. Do not trigger GitHub Actions without the maintainer's consent.
- Releases: `build apps` workflow with a version tag, only after `tests` and `fuzz` passed.
  Follow `docs/RELEASE_CHECKLIST.it.md`.
- Talk to the maintainer in Italian; code, comments and docs in English.
- Never commit exams or any patient data; tests use synthetic data only.
