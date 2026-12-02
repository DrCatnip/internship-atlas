import React from 'react';
import './research.css';

export default function ResearchPanel({ research, error, onRetry, disabled, aiEnabled = true, demo = false }) {
  const active = ['queued', 'running'].includes(research?.status);
  const result = research?.result || {};
  const label = active ? 'Researching your matches' : research?.mode === 'agent' ? 'Agent shortlist ready' : research?.mode === 'local_fallback' ? 'Local recommendations' : 'Your research shortlist';
  return <section className="research-panel" aria-label="Internship research agent">
    <div className="research-heading"><div><div className="section-kicker">YOUR RESEARCH ASSISTANT</div><h2>{label}</h2></div><button className="text-button" title={demo ? 'Disabled in demo mode' : !aiEnabled ? 'Disabled by NO_AI' : undefined} disabled={demo || !aiEnabled || active || disabled} onClick={onRetry}>{aiEnabled && !demo ? `${research?.id ? 'Run again' : 'Start AI research'} ↗` : 'AI research disabled'}</button></div>
    <p className="research-description">The agent inspects saved postings and checks requirements against your resume. Unknown eligibility stays visible.</p>
    <p className="research-description">{aiEnabled ? 'Starting AI research sends your extracted resume text and selected job descriptions to Groq. Local matching works without starting it.' : 'AI research is disabled in this mode. Local matching and saved research remain available.'}</p>
    {active && <p className="research-progress" role="status"><span className="spinner"/> {research.trace?.at(-1)?.message || 'Preparing your research…'}</p>}
    {error && <p className="research-warning" role="alert">{error}</p>}
    {research?.stale && <p className="research-warning">The resume or job inventory changed. Run research again to update this shortlist.</p>}
    {result.message && <p className="research-description">{result.message}</p>}
    {result.available !== undefined && <p className="research-description">{result.shortlist?.length || 0} shortlisted from {result.available} saved roles · {result.reviewed} inspected by the agent · {result.potential_mismatches} potential eligibility mismatches flagged.</p>}
    {research?.mode === 'local_fallback' && <p className="research-warning">These are local recommendations. The activity log explains why the agent could not finish.</p>}
    {result.profile && <details className="profile-evidence"><summary>Resume evidence and missing information</summary><div className="evidence-grid">{['education', 'projects', 'experience'].map(section => <div key={section}><h3>{section}</h3>{result.profile[section]?.length ? <ul>{result.profile[section].map((quote, index) => <li key={index}>{quote}</li>)}</ul> : <p>No evidence extracted.</p>}</div>)}</div><p className="research-description">Degree: {result.profile.degrees?.join(', ') || 'Unknown'} · Graduation: {result.profile.graduation_year || 'Unknown'}</p><p className="research-description">Still unknown: {result.profile.unknowns?.join(', ')}.</p></details>}
    {result.shortlist?.length > 0 && <div className="shortlist">{result.shortlist.map((job, index) => <article key={job.id}><div className="shortlist-top"><span>{String(index + 1).padStart(2, '0')} / {job.company}</span><span>{job.score ?? '—'} local match</span></div><h3>{demo ? <span className="fictional-posting">Fictional posting</span> : <a href={job.url} target="_blank" rel="noreferrer">{job.title} ↗</a>}</h3><p>{job.location}</p><p>{job.reason}</p><details><summary>Requirements to confirm ({job.eligibility.issues.filter(issue => issue.status !== 'supported').length})</summary><ul>{job.eligibility.issues.map((issue, i) => <li key={i}><strong>{issue.kind}: </strong>{issue.reason}{issue.kind !== 'location' && <blockquote>{issue.requirement}</blockquote>}</li>)}</ul></details></article>)}</div>}
    {research?.status === 'completed' && result.shortlist?.length === 0 && <p className="research-warning">No suitable shortlist was found in the saved roles. Check the activity log or refresh the job feeds.</p>}
    {research?.trace?.length > 0 && <details className="activity-log" open={active || undefined}><summary>Research activity · {research.model_calls} model requests · {research.tool_calls} tool actions</summary><ol>{research.trace.map((event, index) => <li key={index}>{event.message}</li>)}</ol></details>}
    {!research?.id && !error && <p className="research-description">Start research when you are ready. No additional profile fields are required.</p>}
  </section>;
}
