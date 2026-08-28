"""Bounded resume text extraction for PDF and plain-text uploads."""

import re
import unicodedata
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from job_notifier.personalization.exceptions import ResumeParseError
from job_notifier.personalization.hashing import hash_bytes

RESUME_PARSER_VERSION = "resume_text_v1"
_PLAIN_TEXT_TYPES = {"text/markdown", "text/plain"}
_WHITESPACE = re.compile(r"[\t\f\v ]+")
_EXCESS_BLANK_LINES = re.compile(r"\n{3,}")


@dataclass(frozen=True, slots=True)
class ParsedResume:
    """Clean text and reproducibility metadata from an uploaded resume."""

    text: str = field(repr=False)
    content_hash: str
    parser_version: str = RESUME_PARSER_VERSION


class ResumeParser:
    """Extract resume text without persisting raw document bytes."""

    def __init__(self, *, max_bytes: int, max_characters: int) -> None:
        self._max_bytes = max_bytes
        self._max_characters = max_characters

    def parse(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str | None = None,
    ) -> ParsedResume:
        """Validate, extract, and normalize an uploaded PDF or text resume."""
        if not filename.strip():
            raise ResumeParseError("resume filename is required")
        if not content:
            raise ResumeParseError("resume is empty")
        if len(content) > self._max_bytes:
            raise ResumeParseError("resume exceeds the configured byte limit")

        suffix = Path(filename).suffix.casefold()
        normalized_type = (
            content_type.partition(";")[0].strip().casefold() if content_type else None
        )
        if content.startswith(b"%PDF-") or suffix == ".pdf" or normalized_type == "application/pdf":
            text = self._extract_pdf(content)
        elif suffix in {".txt", ".md"} or normalized_type in _PLAIN_TEXT_TYPES:
            text = self._decode_text(content)
        else:
            raise ResumeParseError("unsupported resume type; upload PDF, TXT, or Markdown")

        cleaned = clean_profile_text(text)
        if not cleaned:
            raise ResumeParseError("resume contains no extractable text")
        if len(cleaned) > self._max_characters:
            raise ResumeParseError("extracted resume text exceeds the configured character limit")
        return ParsedResume(text=cleaned, content_hash=hash_bytes(content))

    @staticmethod
    def _decode_text(content: bytes) -> str:
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ResumeParseError("plain-text resumes must use UTF-8 encoding") from error

    @staticmethod
    def _extract_pdf(content: bytes) -> str:
        try:
            reader = PdfReader(BytesIO(content))
            if reader.is_encrypted and reader.decrypt("") == 0:
                raise ResumeParseError("encrypted resumes are not supported")
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except ResumeParseError:
            raise
        except Exception as error:
            raise ResumeParseError("resume PDF could not be parsed") from error


def clean_profile_text(text: str) -> str:
    """Normalize Unicode and whitespace without changing semantic content."""
    normalized = unicodedata.normalize("NFKC", text).replace("\x00", "")
    lines = (_WHITESPACE.sub(" ", line).strip() for line in normalized.splitlines())
    return _EXCESS_BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
