from __future__ import annotations

from pathlib import Path

from tools import check_docs


def _doc(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def test_valid_doc_with_tbd_placeholders_and_external_links_passes(tmp_path: Path) -> None:
    target = _doc(tmp_path, "target.md", "# target\n")
    doc = _doc(
        tmp_path,
        "ok.md",
        "\n".join(
            [
                "# OK",
                "",
                "See [target](target.md), [web](https://example.com/x), [anchor](#section).",
                "Placeholders such as [TBD] and [RESULT: macro-F1] are intentional.",
                "",
                "```python",
                "print('hi')",
                "```",
                "",
                "```text",
                "block",
                "```",
                "",
            ]
        ),
    )
    assert target.is_file()
    assert check_docs.check_file(doc) == []


def test_broken_relative_link_fails(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "broken.md", "See [missing](missing.md).\n")
    errors = check_docs.check_file(doc)
    assert any("broken relative link" in err for err in errors)


def test_directory_link_fails(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    doc = _doc(tmp_path, "dir.md", "See [sub](sub/).\n")
    errors = check_docs.check_file(doc)
    assert any("directory" in err for err in errors)


def test_fence_without_language_and_unclosed_fence_fail(tmp_path: Path) -> None:
    no_lang = _doc(tmp_path, "nolang.md", "```\ncode\n```\n")
    assert any("missing a language tag" in err for err in check_docs.check_file(no_lang))

    unclosed = _doc(tmp_path, "unclosed.md", "```python\ncode\n")
    assert any("unclosed code fence" in err for err in check_docs.check_file(unclosed))
