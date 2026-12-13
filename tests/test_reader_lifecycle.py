"""A failed reader setup must never expose a partially initialized cache."""

from unittest.mock import Mock, patch

import pytest

from sarag.app.pg_rag import PgRag
from sarag.jobs.cli import load_pipeline


@pytest.mark.parametrize("failure", ["open", "verify", "load"])
def test_failed_reader_setup_reconnects(failure: str) -> None:
    first, second = Mock(closed=False), Mock(closed=False)
    connect = Mock(side_effect=[first, second])
    reader = PgRag("unused", "ix", load_pipeline("smoke-hashing"), connect=connect)
    events = []

    def stage(name: str, result: object) -> object:
        events.append(name)
        if name == failure and events.count(name) == 1:
            raise OSError("interrupted")
        return result

    search = Mock()
    with (
        patch("sarag.app.pg_rag.PgIndexSearch", side_effect=lambda *_: stage("open", search)),
        patch.object(reader, "_verify", side_effect=lambda _: stage("verify", 4)),
        patch.object(reader, "_load", side_effect=lambda _: stage("load", None)),
    ):
        with pytest.raises(OSError, match="interrupted"):
            reader._open()
        first.close.assert_called_once()
        assert reader._open() == (second, search)
        assert reader._open() == (second, search)
        assert events[-3:] == ["open", "verify", "load"]
        second.close.assert_not_called()
