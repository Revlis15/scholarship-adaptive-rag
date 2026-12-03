"""F2: the history and provenance contract between the BFF and the API, one set of limits.

The BFF (``web/lib/chat/answer-provenance.mjs``) uses the same values; a test reads both sources
and compares them. Each limit is separate:

* ``HISTORY_MESSAGES``, ``HISTORY_MESSAGE_CHARS``: earlier messages in one ``/api/v1/answer``
  request (prompt context, not dependencies);
* ``MAX_DEPENDENCIES``: documents one answer may depend on, its own evidence plus everything it
  inherits from the history it was given (at least the context's ``max_chunks``). The BFF stores
  that complete set with the answer; a history turn carries it unchanged, never a part of it. A
  turn that does not fit is left out whole (with the question it answered), never cut;
* ``PROVENANCE_BATCH``: document IDs per ``/api/v1/provenance`` request (the BFF checks a thread
  in batches; a failed batch makes only its own dependencies unknown);
* ``REQUEST_BODY_BYTES``: the byte cap of ``/api/v1/answer`` and ``/api/v1/provenance`` bodies
  (the BFF leaves out the oldest turns until the body fits; the largest provenance batch fits).

Dependencies are bound to the index identity they were checked against (``INDEX_REF``,
``<index_id>@<identity>``): after a cutover to another index or member set, a stored answer is not
confirmed by document IDs that only happen to exist in the new index.
"""

from __future__ import annotations

HISTORY_MESSAGES = 6
HISTORY_MESSAGE_CHARS = 1500
MAX_DEPENDENCIES = 64
PROVENANCE_BATCH = 128
REQUEST_BODY_BYTES = 32_768
DOCUMENT_ID = r"^[A-Za-z0-9:._-]{1,200}$"
INDEX_REF = r"^[A-Za-z0-9._-]{1,80}@[0-9a-f]{64}$"
