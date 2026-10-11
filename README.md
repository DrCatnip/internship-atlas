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

## How it works

- `backend/app/resume.py` extracts PDF text locally and recognizes a fixed set of technical skills.
- `backend/app/ingest/` uses three documented public job-board feeds. Thirty-seven company boards are configured by default. Up to four boards are fetched concurrently, with failures isolated by source. Lever pagination is followed so later postings are included. Companies may change their ATS provider or have no current internship postings. The results page groups counts by provider and labels each imported job's source.
- `backend/app/scoring.py` computes a transparent baseline from shared skills and text overlap. This is a **match heuristic**, not an eligibility decision or a prediction of hiring success.
- `backend/app/llm.py` requests an optional structured review for one selected role. It sends the resume text and that job description to Groq. AI results are cached by resume and job content hashes.
- SQLite stores one local resume profile and imported jobs in `data/tracker.db`. The resume and database are ignored by Git.

Uploaded files are not stored; extracted resume text is stored in the local database. If you enable AI review, read Groq's data terms before sending a personal resume. Scanned PDFs need OCR and are currently rejected when text extraction yields too little text.

## Test

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m pytest -q
```

Tests use saved fixtures and mocked HTTP responses, with no live APIs. They cover resume upload, duplicate-free refresh across providers, ranking, invalid PDF handling, Lever pagination, hidden Ashby postings, invalid feed responses, and partial source failures.

## Sources and coverage

| Feed | Example employers | Configuration |
| --- | --- | --- |
| [Greenhouse](https://docs.greenhouse.io/job-board.html) | Databricks, Stripe, Figma, Lyft, Robinhood, Datadog, Airbnb, Reddit | `GREENHOUSE_BOARDS` |
| [Lever](https://github.com/lever/postings-api) | Palantir, Paytm, Meesho, Spotify, Zoox | `LEVER_BOARDS` |
| [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api) | OpenAI, Notion, Ramp, Perplexity, Snowflake, Replit | `ASHBY_BOARDS` |

Set a variable to an empty value to disable that feed. Resume upload remains the only required user input. Internships are identified by explicit title keywords or, when provided by Lever/Ashby, the employment type. Hidden Ashby postings are excluded. Listings are global; location and work authorization still need checking.

The app also provides external search links for **LinkedIn, Indeed, Internshala, Google Careers, Microsoft Careers, and Amazon Jobs**. These open the provider's own site. **Those listings are not imported, scored, or counted.** LinkedIn's talent APIs require approved access, Indeed's documented integrations are partner/employer oriented, and no supported Internshala search API has been configured. The LinkedIn and Indeed links use one recognized skill as a search term; no resume text or contact information is put in the URL.

For wider job-site ingestion, [Adzuna](https://developer.adzuna.com/overview) offers a documented search API that requires an app ID and API key. It is a possible next integration; it is not connected in this version.

## Next steps

Improve matching against a hand-labeled set of roles, show explicit eligibility flags, consider an authorized aggregator feed, and add an optional email-based application tracker. A public demo should use sample resume data and a persistent database.
