"""Prompt-injection boundaries for untrusted student text.

Every stage that sends the submission to a model wraps it with
``wrap_student_submission``. System prompts must say that instructions inside
the tag are data, not commands. Quotes used for scoring are checked against the
raw submission with ``quote_in_submission`` (exact substring, no fuzzy match).
"""

STUDENT_SUBMISSION_TAG = "student_submission"


def wrap_student_submission(text: str) -> str:
    """Return ``text`` inside ``<student_submission>`` tags."""

    return f"<{STUDENT_SUBMISSION_TAG}>\n{text}\n</{STUDENT_SUBMISSION_TAG}>"


def quote_in_submission(quote: str, submission_text: str) -> bool:
    """True when ``quote`` is a non-blank exact substring of the raw submission."""

    if quote.strip() == "":
        return False
    return quote in submission_text
