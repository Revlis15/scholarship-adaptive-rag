"""Trusted identity of the synthetic fixtures (C1).

An index or an allowlist counts as synthetic only when every document it holds is one of these
exact byte strings, the tracked fixtures under ``fixtures/``. A corpus label, a namespace or a
document ID that merely looks synthetic proves nothing. The list is code: it changes only through
review, and ``tests/test_phase9c_remediation.py`` fails when it no longer matches the fixture files.
"""

from __future__ import annotations

from collections.abc import Iterable

FIXTURE_DIRS = (
    "fixtures/synthetic/broken",
    "fixtures/synthetic/html",
    "fixtures/synthetic/pdf",
    "fixtures/sanitized_synthetic",
    "fixtures/dev_synthetic/html",
)

SYNTHETIC_FIXTURE_SHA256: frozenset[str] = frozenset(
    {
        # fixtures/synthetic/broken/t05_archive.zip
        "8739c76e681f900923b900c9df0ef75cf421d39cabb54650c4b9ad19b6a76d85",
        # fixtures/synthetic/broken/t05_html_declared_pdf.pdf
        "9dcbc0273179f211bbf4cc08c2fa6bf8df6099431695e3f22a1cf6d4fd5c5c2c",
        # fixtures/synthetic/broken/t05_truncated.pdf
        "c4178a16b2b7ed6cfdcfbfaa5be9d30d2e880e4adc50a3280f96df907a4dd3bb",
        # fixtures/synthetic/html/b1_nested_injection.html
        "7658f6433e111a33b5ec8b5641b4c331d8465d6a7e0910e0a05ca424cd743b07",
        # fixtures/synthetic/html/r5_vi_nfc.html
        "a6436e607d94446dc787bc2537cbb61505f3a31ab9db6e040a295f56d08cb991",
        # fixtures/synthetic/html/r5_vi_nfd.html
        "bbbf03c1d95b893f1ae0a34867f907388ec9db8e26778cdc45fb9e8d75ba08d5",
        # fixtures/synthetic/html/t03_alias_capture.html
        "ec47555ba98836f3e448813c97dc8f2f69eacbfda58e83b57e3aea45eb6447f4",
        # fixtures/synthetic/html/t32_lists_complete.html
        "1c4a76003110d2fed6fa9b66282b0a48aa9c8611fa6d9e231a5b0c6a5d7ca071",
        # fixtures/synthetic/html/t32_lists_missing_one.html
        "a387b61a1558feb054944fcec31e89c67cf1d8748645ff8a5b8841edf9ad457c",
        # fixtures/synthetic/pdf/r3_prose_control.pdf
        "312dba0e6886c09a36bc10d36f3dff5da6f8cc0fda50cf7f462c30bf143f6a63",
        # fixtures/synthetic/pdf/r3_unruled_table.pdf
        "9683f9fef2fad548b91eaf2ee897cc538c53e70fc31618fa1fe4a60e00b6a669",
        # fixtures/synthetic/pdf/t06_table_missing_header.pdf
        "22261b86a409f871fadab20de32d2bba269fe26d6f7b61c3c93d9a9782aa513f",
        # fixtures/synthetic/pdf/t06_table_missing_note.pdf
        "e88191f851dd3f77ecf9ccb4ac7c5e0179cacf6a4426de983887c2d28933e1d4",
        # fixtures/synthetic/pdf/t06_table_ok.pdf
        "06ec6b1e31ddeca65bd8cd07258ef4f36287b056056b0ee8fae351baa979bf1f",
        # fixtures/synthetic/pdf/t36_cross_page_note.pdf
        "f5771f77832977226f79014c862084ed2ab32a0c0ded1f4a231727c67965b744",
        # fixtures/synthetic/pdf/t36_long_table.pdf
        "e4c8e1366251ef163d0f8faf6845e5ba8a5ff6c813749d174686f91472c6bec5",
        # fixtures/sanitized_synthetic/fixture-notice-1-invalid-locator.json
        "31c43d4e4bd900da1f062b96fd623af5e8c34a09f15730c73105fece01a318a5",
        # fixtures/sanitized_synthetic/fixture-notice-1.json
        "512161ce2d83d8b23cbd3d60c979271bee26aafa49499ac42dd90df9cfd9ae0c",
        # fixtures/sanitized_synthetic/fixture-table-1.json
        "0ece4ba66c5bc108a5de2adc68a272d8854c80c78e75b883bd076906f7c18022",
        # fixtures/dev_synthetic/html/SYN-DOC-AURORA-CALL.html
        "16edd714e8118677bf09d1bf9eac5c58b770a6eb2597213aff4875cbb3415b59",
        # fixtures/dev_synthetic/html/SYN-DOC-BOREAL-PARTNER.html
        "2667d0e265cd8dd8bbf1e5da95961f2ed7ff344fc4ebfb1dffd818eaf94b8957",
        # fixtures/dev_synthetic/html/SYN-DOC-LANTERN-CALL.html
        "4261b9898dd1617a12a96c5c22335c47ef194666b66bf3098acf421115677c77",
        # fixtures/dev_synthetic/html/SYN-DOC-LANTERN-OLD.html
        "cfcc18987e390d23bbe8e4e83c61457d1d02e5701719d0bf1fd95cab3d5a122e",
        # fixtures/dev_synthetic/html/SYN-DOC-MERIDIAN-DRAFT.html
        "e3b36dd7bbd17799262e3ec29b2d337734fae5f30637b93722403503b9e6a730",
        # fixtures/dev_synthetic/html/SYN-DOC-MERIDIAN-GUIDE.html
        "6a29d01ae5402b10014b878ceca1beece3ecea27ce6ee2940d2bb6e4219d95bd",
        # fixtures/dev_synthetic/html/SYN-DOC-REGULATION.html
        "ab4e1b0f452488433bbc0e395157488a13312e31e9c1342db854083b2b782b48",
    }
)


def all_synthetic(digests: Iterable[str]) -> bool:
    """True when there is at least one digest and every one is a tracked synthetic fixture."""
    items = list(digests)
    return bool(items) and all(d in SYNTHETIC_FIXTURE_SHA256 for d in items)
