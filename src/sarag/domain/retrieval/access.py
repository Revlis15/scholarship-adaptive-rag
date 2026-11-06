"""Server-side retrieval authorization: a principal's scope/role ceiling (PC11 input).

Callers name a principal; they never supply their own ceiling. Deny-all by default.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from sarag.domain.retrieval.models import ScopeFilter


class RetrievalAccessPort(Protocol):
    def ceiling(self, principal_id: str) -> ScopeFilter | None:
        """The scopes and roles ``principal_id`` may read, or None when it may read nothing."""
        ...


class DenyAllRetrievalAccess:
    def ceiling(self, principal_id: str) -> ScopeFilter | None:
        return None


class StaticRetrievalAccess:
    """Fixed server-side grants (sandbox CLI and tests); unknown principals get nothing."""

    def __init__(self, grants: Mapping[str, ScopeFilter]) -> None:
        self._grants = dict(grants)

    def ceiling(self, principal_id: str) -> ScopeFilter | None:
        return self._grants.get(principal_id)
