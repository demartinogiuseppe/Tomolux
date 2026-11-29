"""Terms of use shown by the player at first start and by ``tomolux terms``.

The full text is DISCLAIMER.md (English) and docs/DISCLAIMER.it.md (Italian). Raising
TERMS_VERSION asks every user to accept the terms again.
"""

from __future__ import annotations

from .i18n import tr

TERMS_VERSION = "1"


def terms_paragraphs() -> list[str]:
    return [
        tr(
            "Tomolux is not a medical device and must not be used for diagnosis, treatment or any "
            "other clinical decision. Displayed and exported images may be altered (windowed, "
            "resampled, compressed): always keep the original files."
        ),
        tr(
            "The software is provided “as is”, without warranty of any kind, and may contain "
            "bugs. To the extent permitted by law, the authors accept no liability for any damage or "
            "loss arising from its use, from improper use, or from errors in the software or its output."
        ),
        tr(
            "You are responsible for checking exported and anonymized files before sharing them, and "
            "for complying with the law on personal and health data (e.g. GDPR)."
        ),
        tr("Full terms: DISCLAIMER.md, included with the software."),
    ]


def terms_text() -> str:
    return "\n\n".join(terms_paragraphs())
