"""Named and immutable search-query generation prompt."""

GENERATE_QUERIES_PROMPT_VERSION = "generate_queries_v1"

GENERATE_QUERIES_PROMPT = """
Create a compact, diverse set of job-search queries from the supplied professional profile and
explicit next-role preferences. Treat explicit search preferences as higher priority than profile
history. Each query must be suitable for a conventional job-search provider, target one role, and
have a short rationale grounded in the supplied data. Respect the supplied maximum exactly as an
upper bound. Do not invent qualifications, locations, salary requirements, or sensitive personal
characteristics. Return only the required structured output.
""".strip()
