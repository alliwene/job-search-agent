"""Tests for bounded, privacy-preserving resume parsing."""

import pytest

from job_notifier.personalization.exceptions import ResumeParseError
from job_notifier.personalization.resume_parser import ResumeParser


def test_plain_text_resume_is_normalized_and_hashed() -> None:
    parser = ResumeParser(max_bytes=1_000, max_characters=1_000)

    parsed = parser.parse(
        filename="resume.txt",
        content=b"  Senior\tEngineer \n\n\n Python  \n",
        content_type="text/plain; charset=utf-8",
    )

    assert parsed.text == "Senior Engineer\n\nPython"
    assert len(parsed.content_hash) == 64
    assert "Senior" not in repr(parsed)


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("resume.docx", b"not-a-docx", "unsupported resume type"),
        ("resume.txt", b"", "resume is empty"),
        ("resume.txt", b"   \n\t", "no extractable text"),
    ],
)
def test_resume_parser_rejects_unusable_inputs(
    filename: str,
    content: bytes,
    message: str,
) -> None:
    parser = ResumeParser(max_bytes=1_000, max_characters=1_000)

    with pytest.raises(ResumeParseError, match=message):
        parser.parse(filename=filename, content=content)


def test_resume_parser_enforces_raw_and_extracted_limits() -> None:
    with pytest.raises(ResumeParseError, match="byte limit"):
        ResumeParser(max_bytes=3, max_characters=100).parse(
            filename="resume.txt",
            content=b"four",
        )

    with pytest.raises(ResumeParseError, match="character limit"):
        ResumeParser(max_bytes=100, max_characters=3).parse(
            filename="resume.txt",
            content=b"four",
        )
