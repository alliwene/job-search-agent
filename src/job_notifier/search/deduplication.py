"""Conservative within-run and historical job deduplication."""

from collections.abc import Sequence

from job_notifier.domain.models import JobPosting
from job_notifier.search.fingerprinting import duplicate_evidence
from job_notifier.search.models import DeduplicationResult, DuplicateMatch, DuplicateReason


class JobDeduplicator:
    """Retain one canonical job for deterministic same-job evidence."""

    def deduplicate(
        self,
        jobs: Sequence[JobPosting],
        *,
        historical_jobs: Sequence[JobPosting] = (),
    ) -> DeduplicationResult:
        """Deduplicate current listings against history and earlier current-run listings."""
        evidence_index: dict[tuple[DuplicateReason, str], JobPosting] = {}
        historical_ids = {job.id for job in historical_jobs}
        for historical_job in historical_jobs:
            self._index(evidence_index, historical_job)

        unique_jobs: list[JobPosting] = []
        duplicates: list[DuplicateMatch] = []
        for occurrence_index, job in enumerate(jobs):
            match = next(
                (
                    (reason, evidence_index[(reason, value)])
                    for reason, value in duplicate_evidence(job)
                    if (reason, value) in evidence_index
                ),
                None,
            )
            if match is None:
                unique_jobs.append(job)
                self._index(evidence_index, job)
                continue

            reason, canonical_job = match
            duplicates.append(
                DuplicateMatch(
                    occurrence_index=occurrence_index,
                    duplicate_job=job,
                    canonical_job_id=canonical_job.id,
                    reason=reason,
                    matched_historical=canonical_job.id in historical_ids,
                )
            )

        return DeduplicationResult(jobs=tuple(unique_jobs), duplicates=tuple(duplicates))

    @staticmethod
    def _index(
        evidence_index: dict[tuple[DuplicateReason, str], JobPosting],
        job: JobPosting,
    ) -> None:
        for evidence in duplicate_evidence(job):
            evidence_index.setdefault(evidence, job)
