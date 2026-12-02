# Internship Atlas

A resume-first internship finder. Upload a PDF or TXT resume; the app fetches internships from public Greenhouse, Lever, and Ashby boards, removes duplicates, and ranks roles against the resume. You can request an optional AI review of a role through Groq's free tier.

## Run locally

Requires Python 3.12+ and Node 20+.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
Copy-Item .env.example .env
cd backend
& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Upload a text-based PDF or UTF-8 TXT resume. The upload starts a job refresh automatically. To use the AI review button, put your own Groq key in `.env` as `GROQ_API_KEY=...`. The ranking itself works without a key.

## Demo mode

Set `DEMO_MODE=true` in `.env` and restart the backend to use the isolated `data/demo.db`, which is selected regardless of `DATABASE_URL`. Startup idempotently seeds a fictional resume, 40 clearly labeled demo internships, and six sample applications with fictional contacts and a grounded sample draft; no live job boards or model APIs are called, and resume upload, refresh, AI review, and research are disabled. Job browsing, archived roles, evaluations, and the tracker continue to use only the demo database. Set `NO_AI=true` instead to disable review and research while keeping normal real-data workflows. `GET /config` reports the active mode.

After changing the skill vocabulary, delete `data/demo.db` before restarting in demo mode so the fictional data is seeded again with the updated skills and scores.

## Tracker

The Tracker view lets you save a discovered role or add one manually, keep notes and contacts, and move an application through **saved**, **shortlisted**, **drafted**, **applied**, **followed up**, **interview**, **offer**, **rejected**, or **withdrawn**. Status changes are recorded in the application's history.

The first move to **applied** creates pending follow-ups for seven and fourteen days after `applied_on`. Changing the applied date recomputes pending automatic follow-ups. Pending follow-ups are cancelled when an application moves to **interview**, **offer**, **rejected**, or **withdrawn**; cancelled reminders are not silently revived. The optional `APP_TIMEZONE` setting accepts an IANA timezone such as `America/Los_Angeles` for date-based reminders. If unset, the backend uses the machine's local date.

Outreach drafts can include an email, a LinkedIn note (maximum **300 characters**), and a cover paragraph. Resume quotes are checked against whitespace-normalized resume text; unsupported quotes are retained and clearly flagged with the claims that failed verification. Review every draft before using it. **Drafts only. Nothing is ever sent automatically; copy and send them yourself.**

## Research agent

After jobs are fetched, choose **Start AI research**. This explicitly sends extracted resume text and selected job descriptions to Groq; opening the app or refreshing jobs does not start AI research. The resume remains the only required profile input.

The agent can choose between three validated tools: `search_jobs`, `inspect_jobs`, and `finish_shortlist`. It can change search terms or page through results, inspect job evidence, and select up to five roles. Every selected ID must exist in the saved inventory and must have been inspected. Potential degree or graduation mismatches cannot be included in an agent shortlist. It cannot call arbitrary URLs, send messages, or apply to jobs.

- Profile extraction keeps exact resume quotes for education, projects, and experience. Unsupported quotes are discarded; missing information stays unknown.
- Eligibility checks flag explicit doctoral requirements and graduation windows, plus enrollment and work-authorization questions. They are conservative heuristics, not a complete determination of eligibility. Preferences and alternative degree requirements are not treated as mandatory doctoral requirements.
- Activity logs show tool actions and progress, not the model's private reasoning. The UI shows the extracted evidence, recommendation reasons, and requirements to confirm.
- Each run allows at most **6 model requests, 8 tool actions, 20 inspected roles, and 5 minutes**. Requests are paced conservatively for the free tier. Account-wide usage can still trigger a provider rate limit.
- Profile evidence is cached by resume, model, and parser version. Research is cached for six hours by resume, job content, model, and rule versions. **Run again** bypasses the completed-run cache.
- If the key is missing, the provider fails, a quota is reached, or the agent cannot submit a valid selection, the UI explicitly labels a **local fallback**. No automatic paid-model fallback is used.

Resume evidence and research runs are stored in new SQLite tables; existing jobs and resumes are preserved. A run interrupted by a server restart can be retried after its ten-minute inactivity limit.

An optional live smoke test uses only synthetic data and an isolated in-memory database (it consumes Groq quota):

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m scripts.smoke_research --live
```

## How it works

- `backend/app/resume.py` extracts PDF text locally and recognizes a fixed set of technical skills.
- `backend/app/ingest/` uses three documented public job-board feeds. Thirty-seven company boards are configured by default. Up to four boards are fetched concurrently, with failures isolated by source. Lever pagination is followed so later postings are included. Companies may change their ATS provider or have no current internship postings. The results page groups counts by provider and labels each imported job's source.
- `backend/app/scoring.py` computes a transparent baseline from shared skills and text overlap. This is a **match heuristic**, not an eligibility decision or a prediction of hiring success.
- `backend/app/llm.py` requests an optional structured review for one selected role. It sends the resume text and that job description to Groq, validates integer scores, bounded explanations, and typed eligibility flags, and retries only once for a validation failure. Validated results are cached by rubric, model, resume, and job content hashes. Authentication and quota failures stop without retries.
- SQLite stores one local resume profile and imported jobs in `data/tracker.db`. The resume and database are ignored by Git.

## Skill vocabulary

The canonical skill names and aliases live in `backend/app/skills_vocab.py`. Add a new canonical name there under the relevant heading, or add an alias to an existing skill; keep ambiguous short terms context-gated so ordinary prose does not create false matches, and add detector tests in `backend/tests/test_skills.py`. Bump `SKILLS_VERSION` when the vocabulary changes.

To update the locally stored profile skills and every job's local score and skill matches (including archived jobs), run `python -m scripts.rescore` from `backend/`. This is offline and leaves AI scores and archive state untouched. First use `python -m scripts.rescore --dry-run` to preview the same summary without writing. The top-20 count is the number of jobs in the previous top 20 that are replaced in the recalculated top 20.

Uploaded files are not stored; extracted resume text is stored in the local database. If you enable AI review, read Groq's data terms before sending a personal resume. Scanned PDFs need OCR and are currently rejected when text extraction yields too little text.

## Test

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m pytest -q
```

Tests use saved fixtures and mocked HTTP responses, with no live APIs. They cover resume upload, duplicate-free refresh across providers, ranking, invalid PDF handling, Lever pagination, hidden Ashby postings, invalid feed responses, and partial source failures.
Agent tests additionally cover grounded profile extraction, eligibility uncertainty, forbidden tool calls, inspection requirements, adaptive search, cache invalidation, quota fallback, and bounded loops.

## Evaluate ranking quality

1. Upload your resume and fetch at least 20 active roles, then open **Evaluate ranking**.
2. Choose **Freeze 20 roles**. This saves a snapshot of the role descriptions, resume hash, app order, local-score baseline, score origins, eligibility signals, and any matching completed agent shortlist. Later refreshes and score changes do not alter it.
3. Read the descriptions and assign unique human ranks from 1 (best fit) to 20 (least suitable). The labeling view shuffles roles and hides scores, app ranks, and computed flags. Relevance labels and notes are optional. Use **Save progress** to resume later.
4. **Finish and compare** reveals metrics and permanently locks those labels. This prevents tuning the same labels after seeing the app order. Create another evaluation for another comparison.
5. Download the report and JSON export. No new model calls are made by evaluation, and exports contain no raw resume text or API keys. Keep the JSON under the ignored `data/` directory because it includes your notes and resume-version hash.

The sample pools the app's top five, the local baseline's top five, and a valid existing agent shortlist, then fills the remaining places from across app ranks. It is a deliberately selected sample, not a random benchmark. The app and local baseline are ranked within those same 20 roles. Agent overlap is reported only when a matching completed agent shortlist existed before freezing; it is a pooled-sample comparison with a wider candidate pool, not a full 20-role agent ranking.

Metrics are pairwise ordering agreement (190 comparisons for 20 unique ranks), Spearman rank correlation, top-five overlap, and separate suitable/unsuitable/uncertain/unassessed counts for the app's top five. An unassessed or uncertain role is not silently counted as suitable.

AI-generated reference rankings are supported separately: create an evaluation with `POST /evaluations` and `{"label_origin":"ai"}` before saving AI-supplied labels. The origin is preserved in the snapshot, UI, and report. These comparisons measure agreement with AI judgment and are excluded from the README's human-evaluation claim. Existing evaluations without an origin retain their original human-labeling meaning. The app does not generate reference labels automatically.

Recompute the metrics from a completed JSON export:

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m scripts.evaluation_report --input ..\data\evaluation-1.json
```

To insert the measured result in the marked section below, use the same command with `--update-readme`, then review the diff before committing. The helper refuses demo data, incomplete rankings, or a sample other than 20. Human ranks must be provided by you; no benchmark result is generated automatically.

<!-- EVALUATION_RESULT_START -->

**Evaluation result: pending.** The workflow is ready; 20 genuine human rankings are needed before publishing an agreement rate.

<!-- EVALUATION_RESULT_END -->

## Sources and coverage

| Feed | Example employers | Configuration |
| --- | --- | --- |
| [Greenhouse](https://docs.greenhouse.io/job-board.html) | Databricks, Stripe, Figma, Lyft, Robinhood, Datadog, Airbnb, Reddit | `GREENHOUSE_BOARDS` |
| [Lever](https://github.com/lever/postings-api) | Palantir, Paytm, Meesho, Spotify, Zoox | `LEVER_BOARDS` |
| [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api) | OpenAI, Notion, Ramp, Perplexity, Snowflake, Replit | `ASHBY_BOARDS` |

Set a variable to an empty value to disable that feed. Resume upload remains the only required user input. Internships are identified by explicit title keywords or, when provided by Lever/Ashby, the employment type. Hidden Ashby postings are excluded. Listings are global; location and work authorization still need checking.

After a board is fetched completely, roles absent from that board are archived only after `ARCHIVE_GRACE_DAYS` days since `last_seen` (default 14). A small-snapshot guard skips archiving when a complete fetch returns less than `ARCHIVE_MIN_RATIO` (default 0.5) of the board's previous active roles, provided that previous count was at least four. Failed, incomplete, and disabled boards never trigger archiving; reappearing roles are restored and their data is retained. POST /jobs/refresh?force_archive=true bypasses the small-snapshot guard (for example after a seasonal drop in postings); failed, partial, and unconfigured boards still never archive, and the response reports "forced": true.

The app also provides external search links for **LinkedIn, Indeed, Internshala, Google Careers, Microsoft Careers, and Amazon Jobs**. These open the provider's own site. **Those listings are not imported, scored, or counted.** LinkedIn's talent APIs require approved access, Indeed's documented integrations are partner/employer oriented, and no supported Internshala search API has been configured. The LinkedIn and Indeed links use one recognized skill as a search term; no resume text or contact information is put in the URL.

For wider job-site ingestion, [Adzuna](https://developer.adzuna.com/overview) offers a documented search API that requires an app ID and API key. It is a possible next integration; it is not connected in this version.

## Next steps

The local application tracker, grounded outreach drafts, and follow-up reminders are implemented. Next, package and deploy the public sample-data demo and record its walkthrough; a daily digest should wait until persistent scheduler/database hosting and explicit opt-in are in place. Human evaluation labels and broader eligibility checks remain separate follow-up work.
