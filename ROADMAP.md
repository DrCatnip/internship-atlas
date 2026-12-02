# Internship Atlas roadmap

## Product boundaries

The resume remains the only required profile input. Job discovery and initial ranking happen automatically. Location, study stage, account connections, and other preferences are optional; missing information stays unknown. AI runs are explicit, and a usable no-AI path remains available. Applying and sending messages stay under the user's control.

This document is a plan, not a claim that the features below are complete. Milestones are ordered by dependency rather than calendar estimates.

## Current baseline

Already implemented:

- Resume upload, local extraction, a local ranking baseline, and duplicate prevention.
- Public Greenhouse, Lever, and Ashby ingestion for 37 configured employer boards. The last verified refresh returned 205 internships; counts change over time.
- External search links for LinkedIn, Indeed, Internshala, Google, Microsoft, and Amazon. These listings are not imported or counted.
- Optional Groq reviews with JSON validation and reuse of the current job/resume result.
- A bounded research agent with validated tools, inspected-job selection, grounded resume excerpts, caching, and an activity log.
- Conservative doctoral/graduation flags, uncertainty disclosure, and a privacy note before starting AI research.
- A private GitHub repository and 28 passing backend tests at the current milestone, plus a passing frontend build and synthetic live-agent test.

Partly implemented: review reliability, eligibility, and privacy controls. Missing: a human evaluation result, strict review schema with one validation retry, isolated demo mode, comprehensive hard filters, and stale-role archiving. The current review cache does not preserve every historical resume/job version.

## Milestone 1 — Establish an evaluation baseline

**Implementation status:** the snapshot, labeling, metrics, export, and README-report workflow is implemented, with 36 backend tests passing and a successful frontend build. Human ranking and a measured result remain pending. The original 28-test count above describes the pre-evaluation baseline.

**Why first:** freeze a baseline before changing ranking behavior so later improvements can be measured.

Deliverables:

- Freeze 20 real role descriptions, their IDs/content hashes, resume version, eligibility signals, app ordering, score origin, and evaluation date.
- Include a range of scores and requirements; document how the sample was selected. Keep the dataset stable while comparing systems.
- Provide a local evaluation view or export. Hide model scores during human ranking to reduce anchoring.
- The user ranks all 20 roles. Collect a separate suitable/unsuitable/uncertain judgment where useful.
- Compare the frozen app ranking with the human order. Keep a local-only baseline separate when the app ordering mixes local and AI scores.
- Compare the agent's shortlist with the human top five. A five-role shortlist does not establish a complete 20-role ranking.

Metrics:

| Metric | Definition | What it measures |
| --- | --- | --- |
| Pairwise agreement | Role pairs ordered the same way by the app and the human / comparable pairs | Ordering consistency; 20 unique ranks produce 190 pairs |
| Spearman rank correlation | Correlation of the two complete rank orders | Overall ranking similarity |
| Top-five overlap | Shared roles in the app/agent top five and human top five / 5 | Shortlist usefulness |
| Suitable roles in top five | Human-labeled suitable roles / 5; show uncertain labels separately | Practical relevance |

**Done when:** all 20 roles have genuine human labels, a reproducible script/report calculates the metrics, and the README includes the measured result and sampling limitation.

Example claim template, to fill only after labeling: “On 20 manually ranked internships for one resume, the app achieved **X% pairwise agreement across 190 comparisons**, with **Y/5 top-five overlap**.” This is a small personal evaluation, not a general accuracy benchmark. Synthetic demo results must never be presented as real-resume validation.

**Human input required:** ranking the roles. Building the evaluation workflow can proceed before those labels exist; the result remains pending until then.

## Milestone 2 — Make reviews reproducible and trustworthy

**Implementation status:** strict Pydantic validation, provider JSON-schema formatting, one validation retry, auth/quota-specific errors, and versioned historical review cache entries are implemented. Integration tests cover reuse and resume invalidation.

Deliverables:

- Define a strict response schema: integer score from 0–100, bounded explanation, and typed eligibility flags. Validate with Pydantic and use provider-supported JSON-schema output.
- Retry once for malformed JSON or schema-invalid responses. Stop with a clear error after the second invalid response. Authentication failures and exhausted quota do not trigger repeated retries.
- Persist validated reviews by job content hash, resume version, model, and rubric/schema version. Preserve historical versions so switching back can reuse the result.
- Invalidate a review when job requirements, resume content, model, or rubric changes. Record whether a returned review was cached.
- Retain the local ranking during model failures and keep fallback results visibly labeled.

**Done when:** tests cover invalid types, out-of-range scores, invalid JSON, exactly one validation retry, cache reuse across resume switches, and invalidation on changed inputs. Only validated results enter the cache.

Dependency: keep the Milestone 1 snapshot so this change can be compared with the baseline.

## Milestone 3 — Add demo mode and explicit privacy controls

Deliverables:

- A sample resume and roughly 20 fictional jobs, clearly labeled as demonstration data.
- A separate demo database. Demo startup, refresh, and reset cannot read or overwrite the personal resume, jobs, contacts, or research history.
- The demo works without credentials or live job-board calls. AI is disabled by default in a public demo; sample recommendations remain useful locally.
- An explicit no-AI setting enforced by backend review and agent paths, even when a model key is configured. Local matching and browsing remain available.
- Disclose which resume/job fields go to Groq, when transmission happens, and what is stored locally. Explain that disabling AI prevents new requests; an already submitted request cannot be recalled.
- Document how to run personal, demo, and no-AI modes. Keep keys and personal artifacts excluded from Git.

**Done when:** isolated-mode tests prove personal data is preserved, demo refresh works offline, and no-AI mode makes zero model requests. A new visitor can try sample results without uploading a resume.

## Milestone 4 — Separate eligibility from match score

Deliverables:

- Expand evidence-backed checks for final-year/penultimate-year requirements, enrollment, degree alternatives, graduation windows, location, and work authorization.
- Show the job requirement and the resume evidence used for each check. Classify checks as supported, mismatch, or unknown; preserve preferences versus mandatory requirements.
- Keep unknown location preference or authorization unknown. A resume address does not establish work preference, and a timezone does not establish eligibility.
- Offer optional location and study-stage preferences without making them required onboarding fields.
- Add explicit hard filters, such as hiding confirmed mismatches. Excluding unknown cases requires a deliberate user choice.
- Apply the same filters to displayed roles and agent selections. A high skill score cannot override a chosen eligibility filter.
- Include filter preferences and rule versions in relevant cache keys and evaluation reports.

**Done when:** tests cover final-year restrictions, date ranges, alternative degrees, “preferred/not required” wording, unknown candidate information, and consistent filter enforcement by the agent and UI. Evaluate false exclusions as well as ranking quality.

Dependency: compare the new behavior against Milestone 1 labels. Request optional clarification only when the resume cannot establish a fact.

## Milestone 5 — Handle stale postings safely

**Implementation status:** complete. Refresh tracks complete board results, archives only absent postings older than `ARCHIVE_GRACE_DAYS` (default 14), skips failed/partial/unconfigured boards, and restores reappearing rows without deleting review data.

- `POST /jobs/refresh?force_archive=true` bypasses only the small-snapshot guard; failed, partial, and unconfigured boards remain ineligible for archiving.

Deliverables:

- Update `last_seen` for each posting returned by a successful source refresh.
- After a complete successful source snapshot, archive postings absent for a configurable grace period, initially 14 days since last seen.
- Failed requests, incomplete pagination, malformed responses, and disabled boards cannot trigger disappearance-based archiving.
- Restore a posting automatically if it reappears. Keep stable source IDs and preserve notes/application references when archiving.
- Show archived roles separately and explain why they left the active list.

**Done when:** fixed-time tests cover disappearance, grace-period boundaries, source outages, incomplete snapshots, repeated refreshes, and reappearance. Archiving a posting never implies an application was rejected.

## Milestone 6 — Package the portfolio release

Deliverables:

- README with architecture, setup, privacy/data flow, evaluation method, and measured results.
- A two-minute video showing the sample resume, job results, eligibility flags, agent actions, and a grounded shortlist.
- A public sample-data demo with persistent storage where needed and no personal resume or unrestricted personal model key exposed through public endpoints.
- Reproducible checks and documented limitations, including global source coverage and incomplete eligibility information.

**Done when:** a visitor can understand and try the project without credentials or personal data, and every performance claim links to an actual evaluation.

## Medium expansions — after the core release

| Feature | Scope | Dependency / completion criterion |
| --- | --- | --- |
| Application pipeline | Status timeline and table/kanban; optional email connection detects confirmations, interviews, and rejections with supporting evidence | Personal account connection is optional. Ambiguous events need review; opening a job link does not mean applied. Preserve the original preference for automatic tracking. |
| Outreach drafting | Editable cold email, connection note under 300 characters, and cover paragraph, grounded in CV facts | Verified profile evidence, strict output validation, unsupported-claim flags, human review before sending |
| Follow-up reminders | Create reminders at +7/+14 days from confirmed application time; prepare editable drafts | Idempotent scheduling, timezone handling, and cancellation after replies or terminal statuses; no automatic sending |
| Skill-gap view | Aggregate missing skills across the top 50 filtered matches | Explain the denominator; separate required/preferred skills and reduce duplicate-posting bias |
| Resume versions | Save variants such as ML/backend and compare role scores | Version-aware caches and comparable scoring; private storage and deletion controls |
| Additional sources | Evaluate Workable and one authorized aggregator such as Adzuna | Verify documented access, credentials, quotas, and data-use requirements first; retain source attribution and deduplication |

Lever and Ashby are already connected; adding them again is not a future milestone.

## Major expansions — build on measured use

| Feature | Scope | Dependency / completion criterion |
| --- | --- | --- |
| Two-stage ranking | Local embeddings shortlist candidates before detailed LLM review; adjustable top-N/threshold | Compare against the evaluated baseline. Measure retained relevant roles, model requests/tokens, and latency. Avoid a fixed percentage that always selects poor matches. |
| Resume tailoring | Suggest per-role bullet changes with evidence links and an approval diff | Resume versions and trustworthy grounding; no invented projects, metrics, responsibilities, or achievements |
| Daily digest | Scheduled top new matches and due reminders by email/Telegram | Explicit opt-in, delivery credentials, persistent scheduler/database state, deduplication, timezone settings, and request budgets. GitHub-hosted runners cannot rely on an ephemeral local SQLite file. |
| Contacts and connections | Company-linked contacts/alumni and a “who do I know here?” view | User-provided or authorized connected data with provenance; unknown relationships stay unknown |
| Multi-user mode | Accounts, isolated resume/research/application data, and user-level quotas | Authentication, authorization tests, per-user cache boundaries, deletion controls, and cost limits before accepting friends' personal data |
| Analytics | Response rates by source, resume version, and outreach tone | Reliable application/event history, explicit denominators, and enough observations. Label small samples and avoid causal claims about tone or resume effectiveness. |

## Recommended sequence

1. Build the evaluation workflow and collect the 20 human rankings.
2. Harden reviews and caching; add isolated demo/no-AI modes.
3. Add eligibility filters and stale-role handling; rerun the evaluation.
4. Publish the sample-data portfolio release.
5. Add application tracking, outreach, and follow-ups as one connected workflow.
6. Add resume variants, skill-gap analysis, and measured two-stage ranking.
7. Add delivery automation and analytics; consider multi-user mode last.

The next step is to rank the 20 roles in the implemented evaluation workflow. Human labels are needed before publishing an agreement rate. Milestone 2 is the next implementation task after the baseline is recorded.
