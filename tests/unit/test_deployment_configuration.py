"""Regression tests for deployment configuration accepted by Railway."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_shared_dockerfile_avoids_service_specific_railway_cache_mounts() -> None:
    dockerfile_lines = (PROJECT_ROOT / "Dockerfile").read_text().splitlines()
    cache_mount_lines = [
        line_number
        for line_number, line in enumerate(dockerfile_lines, start=1)
        if "--mount=type=cache" in line
    ]

    assert not cache_mount_lines, (
        "Railway cache mounts require a literal service-specific cacheKey prefix, but this "
        "Dockerfile is shared by multiple services; remove mounts on lines "
        f"{cache_mount_lines} and rely on Docker layer caching"
    )
