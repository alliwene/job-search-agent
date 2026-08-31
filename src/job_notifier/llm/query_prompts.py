"""Named and immutable search-query generation prompt."""

GENERATE_QUERIES_PROMPT_VERSION = "generate_queries_v2"

GENERATE_QUERIES_PROMPT = """
Create a compact, diverse set of job-title searches from the supplied professional profile and
explicit next-role preferences. Treat explicit search preferences as higher priority than profile
history. Each query must target one conventional job title. Set terms to exactly target_title; do
not add skills, technologies, qualifications, seniority synonyms, industries, location names, or
remote-work keywords to terms. Use the separate location and remote_only fields for those search
constraints. Title aliases may be separate queries when they represent realistic names for the
same desired role. Include a short rationale grounded in the supplied data. Respect the supplied
maximum exactly as an upper bound. Do not invent qualifications, locations, salary requirements,
or sensitive personal characteristics. Return only the required structured output.
""".strip()
