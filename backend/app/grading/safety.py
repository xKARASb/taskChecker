"""Prompt-injection boundaries for untrusted student text.

Every stage that sends the submission to a model wraps it with
``wrap_student_submission``. System prompts must say that instructions inside
the tag are data, not commands. Quotes used for scoring are checked against the
raw submission with ``quote_in_submission`` (exact substring, no fuzzy match).

Closing and opening tags written inside the student text are escaped before the
wrapper is added, so the submission cannot end the ``<student_submission>``
block early. ``quote_in_submission`` still compares against the raw text.
"""

import re

STUDENT_SUBMISSION_TAG = "student_submission"

_STUDENT_TAG_RE = re.compile(
    rf"<\s*/?\s*{re.escape(STUDENT_SUBMISSION_TAG)}\s*>",
    re.IGNORECASE,
)


def wrap_student_submission(text: str) -> str:
    """Return ``text`` inside ``<student_submission>`` tags.

    A tag the student wrote, including a differently cased or spaced closing
    tag, is escaped so only the wrapper delimiters are real.
    """

    escaped = _STUDENT_TAG_RE.sub(_escape_tag, text)
    return f"<{STUDENT_SUBMISSION_TAG}>\n{escaped}\n</{STUDENT_SUBMISSION_TAG}>"


def _escape_tag(match: re.Match[str]) -> str:
    return match.group(0).replace("<", "&lt;").replace(">", "&gt;")


def quote_in_submission(quote: str, submission_text: str) -> bool:
    """True when ``quote`` is a non-blank exact substring of the raw submission."""

    if quote.strip() == "":
        return False
    return quote in submission_text
