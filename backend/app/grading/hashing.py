"""Cache key for a normalized submission.

The grading cache row is unique on
``(task_id, task_version, rubric_revision, normalized_hash)``.
Hash the normalized document, not the raw student text: equivalent extractions
share a report. A new task version or a new rubric revision misses the cache
because both are part of the row key.
"""

import hashlib
import json

from app.grading.contracts import NormalizedSubmission


def normalized_submission_hash(normalized: NormalizedSubmission) -> str:
    """SHA-256 hex digest of the canonical JSON form.

    ``content_hash`` is excluded so storing the digest on the model does not
    change the digest. Object keys are sorted; list order is preserved.
    """

    payload = normalized.model_dump(mode="json", exclude={"content_hash"})
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
