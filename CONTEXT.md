# Job Intelligence

The job-intelligence context turns a person's professional evidence and explicit goals into a
versioned profile used to evaluate job opportunities.

## Language

**User**:
The owner of profile data, search preferences, schedules, job history, and notifications.
_Avoid_: Candidate when referring to ownership

**Profile Source**:
An immutable ingestion record containing provenance and structured professional facts derived from
one resume, website, or manual submission.
_Avoid_: Profile, document

**Profile Facts**:
Structured statements about a user's professional history, skills, education, and achievements
derived from one profile source.
_Avoid_: Preferences, desired role

**Candidate Profile**:
The normalized professional representation produced by deterministically merging the user's active
profile sources.
_Avoid_: Resume, search preferences

**Profile Version**:
An immutable historical snapshot of a candidate profile created when its merged professional facts
or contributing source provenance changes.
_Avoid_: Source version

**Search Preferences**:
The user's explicit constraints and goals for their next role, independent of their professional
history.
_Avoid_: Profile facts, inferred preferences

**Active Source**:
The latest usable profile source for a source slot: the current resume, current manual submission,
or latest successful fetch of a particular website URL.
_Avoid_: Latest profile version

**Source Slot**:
The identity of a replaceable input stream: the single resume slot, the single manual-facts slot, or
one independently tracked website URL.
_Avoid_: Profile version, upload

**Manual Facts**:
Professional evidence explicitly entered by the user and merged at higher precedence than resume
or website facts; it does not include next-role goals.
_Avoid_: Search preferences, overrides

**Search Query**:
A bounded expression of one role-and-location hypothesis used to ask job providers for listings.
_Avoid_: Search run, keywords

**Search Run**:
One execution of the user's job-intelligence workflow against a fixed candidate-profile version and
configuration version.
_Avoid_: Search query, schedule

**Search Provider Run**:
The outcome and timing of asking one provider to execute one search query within a search run.
_Avoid_: Search run, job observation

**Raw Job**:
A transient job listing translated from one provider response but not yet normalized into the
system's canonical representation.
_Avoid_: Job posting, provider payload

**Job Posting**:
The canonical normalized representation of one job opportunity, independent of how many searches
or providers discover it.
_Avoid_: Raw job, job result

**Job Observation**:
Immutable evidence that a particular search query and provider discovered a job posting at a point
in time, including the observed listing snapshot even if the canonical job later changes.
_Avoid_: Job posting, duplicate

**Duplicate Match**:
A determination that a newly discovered listing represents the same job posting as another listing
in the current run or history, including the evidence used to make that determination.
_Avoid_: Deleted job, ignored result

**Hard Filter**:
A deterministic eligibility rule derived from explicit search preferences and observable job data;
it decides whether a job may proceed to semantic evaluation.
_Avoid_: Match score, ranking signal

**Filter Rejection**:
An explainable decision that a job failed one or more hard filters, retaining every applicable
reason rather than a single summary reason.
_Avoid_: Low score, duplicate match

**Job Evaluation**:
A versioned, evidence-based assessment of one job posting against one candidate-profile version,
one set of search preferences, and one scoring policy.
_Avoid_: Job posting, filter rejection

**Match Score**:
The structured component scores, total, strengths, gaps, and recommendation produced by a job
evaluation.
_Avoid_: Hard filter, rank

**Selected Job**:
A job posting that passed hard filters, met the user's minimum match score, and remained within the
configured ranked-result limit for a search run.
_Avoid_: Accepted job, notification

**Notification Intent**:
A durable, idempotent instruction to notify one user through one channel, whose delivery status may
advance without creating a second intent.
_Avoid_: Notification result, email
