# Internship Atlas build plan

The only required user input is a resume. Job collection and initial ranking happen automatically.

- [x] First milestone: resume upload, automatic Greenhouse discovery, deduplication, and ranked results
- [x] Add Lever and Ashby sources with independent failure handling
- [x] Expand major-employer coverage and add clearly labeled external job-site searches
- [ ] Add an authorized aggregator API for broader job-site ingestion
- [ ] Measure ranking quality against 20 hand-labeled roles and tune the baseline
- [ ] Add clear eligibility checks and confidence indicators
- [ ] Add optional email-based application status detection and reminders
- [ ] Deploy a sample-data demo with persistent storage and document measured results

AI review is optional and uses Groq when a key is configured. Keep API keys and personal resumes out of Git.
