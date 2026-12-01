# Internship Atlas build plan

The only required user input is a resume. Job collection and initial ranking happen automatically.

See [ROADMAP.md](ROADMAP.md) for the prioritized milestones, dependencies, and completion criteria. The evaluation workflow is implemented; its agreement rate remains pending 20 genuine human rankings.

- [x] First milestone: resume upload, automatic Greenhouse discovery, deduplication, and ranked results
- [x] Add Lever and Ashby sources with independent failure handling
- [x] Expand major-employer coverage and add clearly labeled external job-site searches
- [ ] Add an authorized aggregator API for broader job-site ingestion
- [x] Build a frozen 20-role evaluation workflow, blind labeling view, metrics, and reproducible export
- [ ] Collect 20 genuine human rankings and publish the measured README result
- [ ] Tune ranking against the human evaluation
- [x] Add grounded profile extraction and conservative eligibility flags
- [x] Add a bounded tool-calling research agent, shortlist, cache, and activity log
- [x] Harden AI review responses with strict schemas, bounded retries, and versioned cache entries
- [ ] Add isolated demo/no-AI mode
- [ ] Evaluate the agent's shortlist quality against the local ranking baseline
- [ ] Add optional email-based application status detection and reminders
- [ ] Deploy a sample-data demo with persistent storage and document measured results

AI review is optional and uses Groq when a key is configured. Keep API keys and personal resumes out of Git.
