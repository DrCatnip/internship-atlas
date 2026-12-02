import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import './coverage.css';
import ResearchPanel from './ResearchPanel';
import EvaluationPanel from './EvaluationPanel';
import TrackerPanel from './TrackerPanel';

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';

async function request(path, options) {
  const response = await fetch(`${API}${path}`, options);
  let data;
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

function EligibilityNote({ value }) {
  if (!value) return null;
  const issues = value.issues.filter(issue => issue.status !== 'supported');
  return <details className="eligibility-note"><summary>{value.status === 'potential_mismatch' ? 'Potential eligibility mismatch' : 'Eligibility needs confirmation'}</summary><ul>{issues.map((issue, index) => <li key={index}>{issue.reason}{issue.kind !== 'location' && <blockquote>{issue.requirement}</blockquote>}</li>)}</ul></details>;
}

function App() {
  const [config, setConfig] = useState(null);
  const [profile, setProfile] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [archivedJobs, setArchivedJobs] = useState([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [filter, setFilter] = useState('all');
  const [coverage, setCoverage] = useState([]);
  const [searchLinks, setSearchLinks] = useState([]);
  const [research, setResearch] = useState(null);
  const [researchError, setResearchError] = useState('');
  const [applications, setApplications] = useState([]);
  const [applicationsLoading, setApplicationsLoading] = useState(true);
  const [applicationsError, setApplicationsError] = useState('');
  const [trackingJobId, setTrackingJobId] = useState(null);
  const [view, setView] = useState('discover');

  async function beginResearch(force = false) {
    setResearchError('');
    try { setResearch(await request(`/research?force=${force}`, { method: 'POST' })); }
    catch (e) { setResearchError(e.message); }
  }

  useEffect(() => {
    const configRequest = request('/config')
      .then((mode) => ({
        demo: mode.demo === true,
        ai_enabled: typeof mode.ai_enabled === 'boolean' ? mode.ai_enabled : true,
      }))
      .catch(() => ({ demo: false, ai_enabled: true }));
    Promise.all([configRequest, request('/profile'), request('/jobs'), request('/research/latest'), request('/jobs/archived')])
      .then(async ([mode, p, j, r, archived]) => {
        setConfig(mode);
        setResearch(r);
        setProfile(p); setJobs(j.jobs); setArchivedJobs(archived.jobs || []); setCoverage(j.coverage || []); setSearchLinks(j.external_searches || []);
        if (p.uploaded && !mode.demo) {
          setBusy('Finding internships');
          try {
            const result = await request('/jobs/refresh', { method: 'POST' });
            const [listing, archivedListing] = await Promise.all([request('/jobs'), request('/jobs/archived')]);
            setJobs(listing.jobs); setArchivedJobs(archivedListing.jobs || []); setSearchLinks(listing.external_searches || []); setCoverage(result.sources || []);
            setNotice(`${result.fetched} internships found · ${result.new} added · ${result.archived} archived · ${result.restored} restored${result.errors.length ? ` · ${result.errors.length} boards unavailable` : ''}`);
          } catch (e) { setError(e.message); }
          finally { setBusy(''); }
        }
      })
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    let alive = true;
    request('/applications')
      .then(data => {
        if (alive) setApplications(data.applications || []);
      })
      .catch(e => {
        if (alive) setApplicationsError(e.message);
      })
      .finally(() => {
        if (alive) setApplicationsLoading(false);
      });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!research?.id || !['queued', 'running'].includes(research.status)) return;
    let alive = true;
    let polling = false;
    const timer = setInterval(async () => {
      if (polling) return;
      polling = true;
      try {
        const next = await request(`/research/${research.id}`);
        if (!alive) return;
        if (next.status === 'completed') {
          const listing = await request('/jobs');
          if (alive) setJobs(listing.jobs);
        }
        if (alive) setResearch(next);
      } catch (e) { if (alive) setResearchError(e.message); }
      finally { polling = false; }
    }, 2000);
    return () => { alive = false; clearInterval(timer); };
  }, [research?.id, research?.status]);

  async function refresh() {
    setBusy('Finding internships'); setError(''); setNotice('');
    try {
      const result = await request('/jobs/refresh', { method: 'POST' });
      const [listing, archivedListing] = await Promise.all([request('/jobs'), request('/jobs/archived')]);
      setJobs(listing.jobs);
      setArchivedJobs(archivedListing.jobs || []);
      setCoverage(result.sources || []);
      setSearchLinks(listing.external_searches || []);
      setNotice(`Checked ${result.boards.length} boards · ${result.new} new internships found · ${result.archived} archived · ${result.restored} restored${result.errors.length ? ` · ${result.errors.length} boards unavailable` : ''}`);
    } catch (e) { setError(e.message); }
    finally { setBusy(''); }
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy('Reading your resume'); setError(''); setNotice('');
    try {
      const form = new FormData(); form.append('file', file);
      const p = await request('/resume', { method: 'POST', body: form });
      setProfile(p);
      setResearch(null); setResearchError('');
      setBusy('Finding internships');
      const result = await request('/jobs/refresh', { method: 'POST' });
      const [listing, archivedListing] = await Promise.all([request('/jobs'), request('/jobs/archived')]);
      setJobs(listing.jobs);
      setArchivedJobs(archivedListing.jobs || []);
      setCoverage(result.sources || []);
      setSearchLinks(listing.external_searches || []);
      setNotice(`Resume added · ${result.new} new internships found · ${result.archived} archived · ${result.restored} restored`);
    } catch (e) { setError(e.message); }
    finally { setBusy(''); event.target.value = ''; }
  }

  async function analyze(id) {
    setBusy(`Analyzing job ${id}`); setError('');
    try {
      const updated = await request(`/jobs/${id}/analyze`, { method: 'POST' });
      setJobs((current) => [...current.map((job) => job.id === id ? updated : job)].sort((a, b) => Number(a.eligibility?.status === 'potential_mismatch') - Number(b.eligibility?.status === 'potential_mismatch') || (b.score || 0) - (a.score || 0)));
    } catch (e) { setError(e.message); }
    finally { setBusy(''); }
  }

  async function trackRole(job) {
    setTrackingJobId(job.id);
    setApplicationsError('');
    try {
      const application = await request('/applications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_id: job.id }),
      });
      setApplications(current => [
        application,
        ...current.filter(item => item.id !== application.id && item.job_id !== application.job_id),
      ]);
    } catch (e) {
      setApplicationsError(e.message);
    } finally {
      setTrackingJobId(null);
    }
  }

  const visible = jobs.filter((job) => filter === 'all' || (filter === 'strong' && job.score >= 60));
  const applicationsByJobId = new Map(
    applications.filter(application => application.job_id != null).map(application => [application.job_id, application]),
  );
  return <div className="shell">
    <header className="topbar"><div className="brand"><span className="brand-mark">✳</span> Internship Atlas</div><nav className="view-tabs" aria-label="App views"><button className={view === 'discover' ? 'active' : ''} onClick={() => setView('discover')}>Jobs</button><button className={view === 'tracker' ? 'active' : ''} onClick={() => setView('tracker')}>Tracker</button><button className={view === 'evaluate' ? 'active' : ''} disabled={!profile?.uploaded} onClick={() => setView('evaluate')}>Evaluate ranking</button></nav></header>
    <main>
      {config?.demo && <div className="mode-banner" role="status">Demo mode: fictional data, no AI or network calls.</div>}
      {config && !config.demo && !config.ai_enabled && <div className="mode-note">Local ranking only.</div>}
      <div hidden={view !== 'discover'}>
      <section className="hero"><div className="eyebrow">{config?.demo ? 'FICTIONAL DEMO DATA' : 'PERSONAL INTERNSHIP DISCOVERY'}</div><h1>Find the roles that<br/><em>fit your story.</em></h1><p>One resume. Fresh internships. Clear reasons for every match.</p></section>
      <section className="upload-panel" aria-label="Resume profile"><div><div className="section-kicker">01 / YOUR PROFILE</div><h2>{profile?.uploaded ? 'Your resume is ready' : 'Start with your resume'}</h2><p>{profile?.uploaded ? `${profile.filename} · ${profile.skills?.length || 0} recognized skills` : 'Upload a text based PDF or TXT resume. We’ll find and rank internships automatically.'}</p></div><label className={`upload-button ${busy || config === null || config?.demo ? 'disabled' : ''}`} title={config?.demo ? 'Disabled in demo mode' : undefined} aria-disabled={!!config?.demo || config === null}>{config?.demo ? 'Upload disabled' : profile?.uploaded ? 'Replace resume' : 'Choose resume'}<input type="file" accept=".pdf,.txt,application/pdf,text/plain" onChange={upload} disabled={!!busy || config === null || !!config?.demo}/><span aria-hidden="true">↗</span></label></section>
      </div>
      {profile?.uploaded && <div hidden={view !== 'evaluate'}><EvaluationPanel key={profile.resume_version} api={API} request={request} demo={!!config?.demo}/></div>}
      {view === 'tracker' && <TrackerPanel
        request={request}
        demo={!!config?.demo}
        aiEnabled={config?.ai_enabled !== false}
        onApplicationsChange={next => {
          setApplications(next);
          setApplicationsError('');
          setApplicationsLoading(false);
        }}
      />}
      {profile?.uploaded && view === 'discover' && <><section className="results-heading"><div><div className="section-kicker">02 / DISCOVER</div><h2>Internships for you <sup>{jobs.length}</sup></h2><p>Scores are a starting point. Read the posting before you apply.</p></div><button className="text-button" title={config?.demo ? 'Disabled in demo mode' : undefined} disabled={!!busy || config === null || !!config?.demo} onClick={refresh}>Refresh jobs <span aria-hidden="true">↻</span></button></section>
      <ResearchPanel research={research} error={researchError} onRetry={() => beginResearch(true)} disabled={!!busy || jobs.length === 0} aiEnabled={config?.ai_enabled !== false} demo={!!config?.demo}/>
      {coverage.length > 0 && <section className="coverage" aria-label="Company coverage"><strong>Searching {coverage.length} company boards across {new Set(coverage.map(source => source.source)).size} feeds</strong><p>Imported internships from company career pages. A company with zero internships may have openings later.</p>{['Greenhouse', 'Lever', 'Ashby'].map(provider => <section className="provider" key={provider}><h3>{provider}</h3><div>{coverage.filter(source => source.source === provider).map(source => <span key={source.key}>{source.company} <b>{source.status === 'unavailable' ? 'unavailable' : source.count}</b></span>)}</div></section>)}</section>}
      {searchLinks.length > 0 && <section className="external-search" aria-label="Additional internship searches"><strong>Explore major job sites and employers</strong><p>These links open searches on other sites. Their listings are not imported or included in the result count.</p><div>{searchLinks.map(link => <a key={link.name} href={link.url} target="_blank" rel="noreferrer"><small>{link.kind}</small>{link.name} ↗</a>)}</div></section>}
      {jobs.length > 0 && <div className="filters"><button className={filter === 'all' ? 'active' : ''} onClick={() => setFilter('all')}>All roles ({jobs.length})</button><button className={filter === 'strong' ? 'active' : ''} onClick={() => setFilter('strong')}>60+ matches ({jobs.filter(job => job.score >= 60).length})</button></div>}
      {applicationsError && <p className="tracker-inline-error" role="alert">Tracker status unavailable: {applicationsError}</p>}
      <div className="job-list">{visible.map((job, index) => {
        const tracked = applicationsByJobId.get(job.id);
        return <article className="job" key={job.id}><div className="job-rank">{String(index + 1).padStart(2, '0')}</div><div className="job-main"><div className="job-company">{job.company} <span>·</span> {job.location}</div><h3>{job.title}</h3><div className="tags"><span className="source-tag">{job.source}</span>{job.matched_skills.slice(0, 4).map((skill) => <span key={skill}>{skill}</span>)}</div><EligibilityNote value={job.eligibility}/>{job.reason && <p className="reason">{job.reason}</p>}{job.missing_skills.length > 0 && <p className="gaps">Skills to explore: {job.missing_skills.slice(0, 4).join(', ')}</p>}<div className="actions">{config?.demo ? <span className="fictional-posting">Fictional posting</span> : <a href={job.url} target="_blank" rel="noreferrer">View posting ↗</a>}{applicationsLoading ? <span className="track-role-status">Loading tracker…</span> : tracked ? <span className="track-role-status">Tracked · {tracked.status.split('_').map(part => part.charAt(0).toUpperCase() + part.slice(1)).join(' ')}</span> : applicationsError ? <span className="track-role-status" title={applicationsError}>Tracker unavailable</span> : <button className="track-role-button" disabled={trackingJobId === job.id} onClick={() => trackRole(job)}>{trackingJobId === job.id ? 'Adding…' : 'Track this role'}</button>}<button title={config?.demo ? 'Disabled in demo mode' : !config?.ai_enabled ? 'Disabled by NO_AI' : undefined} disabled={!!busy || !!config?.demo || !config?.ai_enabled} onClick={() => analyze(job.id)}>{config?.demo || !config?.ai_enabled ? 'AI review disabled' : job.score_source === 'AI' ? 'Refresh AI review' : 'Get AI review'}</button></div></div><div className="score"><strong>{job.score ?? '—'}</strong><span>/ 100</span><small>{job.score_source} match</small></div></article>;
      })}</div>
      {jobs.length === 0 && !busy && <div className="empty">No internships found yet. Try “Refresh jobs” to check the configured boards.</div>}</>}
      {profile?.uploaded && view === 'discover' && <details className="archived-roles"><summary><span>Archived roles</span><span className="archived-count">{archivedJobs.length}</span></summary><p className="archived-note">No longer listed on the company's job board. Archiving does not mean an application was rejected.</p>{archivedJobs.length > 0 ? <div className="archived-list">{archivedJobs.map(job => <article className="archived-role" key={job.id}><div><div className="job-company">{job.company} <span>·</span> {job.source}</div>{config?.demo ? <span className="fictional-posting">Fictional posting</span> : <a href={job.url} target="_blank" rel="noreferrer">{job.title}</a>}</div><time dateTime={job.last_seen}>Last seen {new Date(job.last_seen).toLocaleDateString()}</time></article>)}</div> : <p className="archived-empty">No archived roles.</p>}</details>}
      {busy && <div className="message" role="status"><span className="spinner"/> {busy}…</div>}
      {notice && <div className="message success" role="status">{notice}</div>}
      {error && <div className="message error" role="alert">{error}</div>}
    </main><footer><span>INTERNSHIP ATLAS</span><span>Built for thoughtful career moves.</span></footer>
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);

