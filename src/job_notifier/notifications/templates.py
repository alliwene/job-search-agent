"""Deterministic, escaped email rendering for selected job matches."""

from html import escape

from job_notifier.domain.models import JobPosting
from job_notifier.scoring.models import ScoredJob


def render_job_digest(selected_jobs: tuple[ScoredJob, ...]) -> tuple[str, str]:
    """Return a concise subject and safe HTML body for one ranked selection."""
    if not selected_jobs:
        raise ValueError("a job digest requires at least one selected job")
    count = len(selected_jobs)
    noun = "match" if count == 1 else "matches"
    subject = f"{count} new job {noun} for you"
    cards = "".join(_render_job_card(item, rank=rank) for rank, item in enumerate(selected_jobs, 1))
    body = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;background:#f4f6f8;color:#17202a;font-family:Arial,sans-serif">
    <div style="max-width:680px;margin:0 auto;padding:28px 16px">
      <div style="background:#ffffff;border-radius:12px;padding:28px">
        <h1 style="font-size:24px;margin:0 0 8px">Your latest job matches</h1>
        <p style="color:#52606d;line-height:1.5;margin:0 0 24px">
          We found {count} role{"" if count == 1 else "s"} that met your search
          and match-score settings.
        </p>
        {cards}
        <p style="color:#7b8794;font-size:12px;line-height:1.5;margin:24px 0 0">
          You received this digest because this address is configured in your
          Job Notifier search preferences.
        </p>
      </div>
    </div>
  </body>
</html>"""
    return subject, body


def _render_job_card(item: ScoredJob, *, rank: int) -> str:
    job = item.job
    score = item.score
    metadata = " · ".join(
        escape(value)
        for value in (
            f"Source: {_source_name(job.source)}",
            job.location,
            job.remote_type.value.replace("_", " ").title() if job.remote_type else None,
            _salary(job),
        )
        if value
    )
    strengths = _render_list("Why it matches", score.strengths)
    gaps = _render_list("Worth checking", score.gaps)
    recommendation = escape(score.recommendation.value.replace("_", " ").title())
    return f"""
        <div style="border:1px solid #dfe3e8;border-radius:10px;padding:20px;margin:0 0 16px">
          <p style="color:#52606d;font-size:12px;font-weight:bold;margin:0 0 6px">
            #{rank} · {score.total_score}% match · {recommendation}
          </p>
          <h2 style="font-size:19px;margin:0 0 4px">{escape(job.title)}</h2>
          <p style="font-weight:bold;margin:0 0 6px">{escape(job.company_name)}</p>
          {f'<p style="color:#52606d;margin:0 0 12px">{metadata}</p>' if metadata else ""}
          {strengths}
          {gaps}
          <a href="{escape(job.canonical_url, quote=True)}"
             style="display:inline-block;background:#2563eb;color:#ffffff;
                    text-decoration:none;border-radius:6px;padding:10px 14px;margin-top:8px">
            View job
          </a>
        </div>"""


def _render_list(label: str, values: tuple[str, ...]) -> str:
    if not values:
        return ""
    items = "".join(f"<li>{escape(value)}</li>" for value in values[:3])
    return (
        f'<p style="font-weight:bold;margin:12px 0 4px">{label}</p>'
        f'<ul style="line-height:1.5;margin:0 0 8px;padding-left:20px">{items}</ul>'
    )


def _salary(job: JobPosting) -> str | None:
    if not job.salary_currency:
        return None
    currency = job.salary_currency
    if job.salary_min is not None and job.salary_max is not None:
        return f"{currency} {job.salary_min:,}-{job.salary_max:,}"
    if job.salary_min is not None:
        return f"{currency} {job.salary_min:,}+"
    if job.salary_max is not None:
        return f"Up to {currency} {job.salary_max:,}"
    return None


def _source_name(source: str) -> str:
    names = {
        "adzuna": "Adzuna",
        "himalayas": "Himalayas",
        "serpapi": "Google Jobs via SerpApi",
    }
    return names.get(source.casefold(), source.replace("_", " ").title())
