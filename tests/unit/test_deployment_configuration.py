"""Regression tests for deployment configuration accepted by Railway."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_dockerfile_cache_mounts_have_explicit_ids() -> None:
    dockerfile_lines = (PROJECT_ROOT / "Dockerfile").read_text().splitlines()
    missing_ids = [
        line_number
        for line_number, line in enumerate(dockerfile_lines, start=1)
        if line.startswith("RUN --mount=type=cache,") and "id=" not in line
    ]

    assert not missing_ids, (
        "Railway requires an explicit id= on Dockerfile cache mounts; "
        f"missing on lines {missing_ids}"
    )
