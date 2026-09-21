"""Deterministic content and pipeline fingerprints."""

import hashlib
import json

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.profiles import (
    CandidateProfile,
    ProfileFacts,
)


def hash_bytes(content: bytes) -> str:
    """Return a lowercase SHA-256 content hash."""
    return hashlib.sha256(content).hexdigest()


def hash_text(content: str) -> str:
    """Return a lowercase SHA-256 hash of normalized UTF-8 text."""
    return hash_bytes(content.encode("utf-8"))


def facts_content_hash(facts: ProfileFacts) -> str:
    """Fingerprint manually supplied structured facts."""
    return hash_text(_canonical_json(facts.model_dump(mode="json")))


def source_processing_key(
    *,
    source_type: ProfileSourceType,
    source_key: str,
    content_hash: str,
    parser_version: str,
    extractor_version: str | None,
    prompt_version: str | None,
    model_name: str | None,
) -> str:
    """Identify an input processed by one exact extraction pipeline configuration."""
    components = (
        source_type.value,
        source_key,
        content_hash,
        parser_version,
        extractor_version or "",
        prompt_version or "",
        model_name or "",
    )
    return hash_text("\x1f".join(components))


def candidate_profile_hash(profile: CandidateProfile) -> str:
    """Fingerprint material profile content while ignoring only its sequence number."""
    payload = profile.model_dump(mode="json", exclude={"version"})
    return hash_text(_canonical_json(payload))


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
