"""Synthetic policy dedupe controls; never index or merge real corpus via a digest alone."""

from __future__ import annotations

import pytest

from sarag.adapters.parsers.policy_dedupe import policy_text_fingerprint


def _key(html: str, cycle: str = "2026.1", programme: str = "NhatMinh") -> str:
    return policy_text_fingerprint(html, programme_id=programme, cycle_id=cycle)


def test_equivalent_policy_markup_share_fingerprint() -> None:
    ctsv = "<p>Hoc bong Nhat Minh</p><p>10 trieu dong cho sinh vien K69</p>"
    ehust = (
        "<style>font{color:red}</style><section>"
        "<p>Hoc bong Nhat Minh</p><div><p>10 trieu dong cho sinh vien K69</p></div>"
        "</section><script>secret operational metadata</script>"
    )
    assert _key(ctsv) == _key(ehust)


def test_policy_difference_or_cycle_change_stops_dedupe() -> None:
    a = "<p>10 trieu dong</p><p>K69</p>"
    assert _key(a) != _key(a, cycle="2026.2")
    assert _key(a) != _key(a, programme="SamsungSTP")
    assert _key(a) != _key("<p>12 trieu dong</p><p>K69</p>")


def test_empty_or_unscoped_policy_fails_closed() -> None:
    with pytest.raises(ValueError, match="no usable"):
        _key("<script>private</script>")
    with pytest.raises(ValueError, match="required"):
        policy_text_fingerprint("<p>text</p>", programme_id="", cycle_id="2026.1")
    with pytest.raises(ValueError, match="required"):
        policy_text_fingerprint("<p>text</p>", programme_id="NhatMinh", cycle_id="")


def test_script_and_metadata_are_not_semantic_claims() -> None:
    a = "<p>Chi tiet hoc bong 10 trieu</p>"
    b = "<script>registerNum=64;contact='private'</script>" + a
    assert _key(a) == _key(b)
