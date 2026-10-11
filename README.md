# Internship Atlas

A resume-first internship finder. Upload a PDF or TXT resume; the app fetches internships from public Greenhouse boards, removes duplicates, and ranks roles against the resume. You can request an optional AI review of a role through Groq's free tier.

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
- `backend/app/ingest/greenhouse.py` uses Greenhouse's public board API. Eleven company boards are configured by default, including Databricks, Figma, Stripe, Pinterest, and Roblox. Up to four boards are fetched concurrently, with failures isolated by source. Change `GREENHOUSE_BOARDS` in `.env` to customize coverage. Companies may change their ATS provider or have no current internship postings. The results page shows source counts.
- `backend/app/scoring.py` computes a transparent baseline from shared skills and text overlap. This is a **match heuristic**, not an eligibility decision or a prediction of hiring success.
- `backend/app/llm.py` requests an optional structured review for one selected role. It sends the resume text and that job description to Groq. AI results are cached by resume and job content hashes.
- SQLite stores one local resume profile and imported jobs in `data/tracker.db`. The resume and database are ignored by Git.

Uploaded files are not stored; extracted resume text is stored in the local database. If you enable AI review, read Groq's data terms before sending a personal resume. Scanned PDFs need OCR and are currently rejected when text extraction yields too little text.

## Test

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m pytest -q
```

Tests use a fake Greenhouse response. They cover resume upload, duplicate-free refresh, ranking, and invalid PDF handling.

## Next steps

Add more ATS sources, improve matching against a hand-labeled set of roles, show explicit eligibility flags, and add an optional email-based application tracker. A public demo should use sample resume data and a persistent database.
