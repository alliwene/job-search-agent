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
