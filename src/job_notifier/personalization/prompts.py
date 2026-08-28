"""Named and immutable profile-extraction prompts."""

EXTRACT_RESUME_PROMPT_VERSION = "extract_resume_v1"
EXTRACT_WEBSITE_PROMPT_VERSION = "extract_website_v1"

_EXTRACTION_RULES = """
Extract only professional facts explicitly supported by the supplied text.
Return empty fields when evidence is absent. Do not infer sensitive characteristics, desired roles,
salary preferences, location preferences, or years of experience from incomplete dates. Separate
current titles from historical titles only when the text supports that distinction. Preserve useful
specificity while removing duplicates. Do not include contact details.
""".strip()

EXTRACT_RESUME_PROMPT = f"""
You extract a candidate's professional history from resume text into the required schema.
{_EXTRACTION_RULES}
""".strip()

EXTRACT_WEBSITE_PROMPT = f"""
You extract a candidate's professional history from relevant personal-website text into the required
schema. Ignore navigation, marketing boilerplate, testimonials about unrelated people, and job
preferences unless they are explicit professional facts about the site owner.
{_EXTRACTION_RULES}
""".strip()
