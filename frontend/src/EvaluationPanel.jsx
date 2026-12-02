import React, { useEffect, useState } from 'react';
import './evaluation.css';

export default function EvaluationPanel({ api, request, demo = false }) {
  const [evaluation, setEvaluation] = useState(null);
  const [labels, setLabels] = useState({});
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');

  function load(data) { setEvaluation(data); setLabels(data.labels || {}); setDirty(false); }

  useEffect(() => {
    let alive = true;
    request('/evaluations/latest').then(data => { if (alive) load(data); }).catch(e => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!dirty) return;
    const warn = event => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  async function create() {
    setBusy(true); setError('');
    try { load(await request('/evaluations', { method: 'POST' })); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  async function save(complete = false) {
    setBusy(true); setError('');
    try {
      const payload = Object.entries(labels).map(([job_id, value]) => ({ job_id: Number(job_id), rank: value.rank ?? null, relevance: value.relevance || null, notes: value.notes || '' }));
      const saved = await request(`/evaluations/${evaluation.id}/labels`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ labels: payload }) });
      load(complete ? await request(`/evaluations/${evaluation.id}/complete`, { method: 'POST' }) : saved);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function edit(id, field, value) {
    setLabels(current => ({ ...current, [id]: { ...current[id], [field]: value } })); setDirty(true);
  }

  const roles = evaluation?.roles || [];
  const assigned = Object.values(labels).map(label => label.rank).filter(rank => rank != null);
  const complete = evaluation?.status === 'completed';
  const aiReference = evaluation?.label_origin === 'ai';
  const metrics = evaluation?.metrics;
  return <section className="evaluation-panel" aria-label="Ranking evaluation">
    <div className="evaluation-title"><div><div className="section-kicker">MEASURE WHAT MATTERS</div><h1>How useful are your matches?</h1><p>{aiReference ? "Compare an AI-generated reference ranking with the app and its local baseline." : "Rank 20 frozen roles yourself, then compare your order with the app and its local baseline."}</p></div></div>
    {error && <p className="evaluation-error" role="alert">{error}</p>}
    {aiReference && <p className="evaluation-instructions"><strong>AI-generated reference ranking</strong><br/>These ranks and notes were supplied by AI. The comparison measures agreement with AI judgment; human validation is still pending.</p>}
    {!evaluation && !error && <p role="status">Loading your evaluation…</p>}
    {evaluation?.status === 'not_started' && <div className="evaluation-intro"><h2>Start a 20-role evaluation</h2><p>The sample includes the top recommendations and roles from across the score range. Descriptions and rankings are frozen, so later refreshes cannot change this comparison.</p><p>Your labeling view hides app scores and computed flags. No AI calls are made. You can save progress and return later.</p><button className="evaluation-primary" disabled={busy} onClick={create}>Freeze 20 roles</button></div>}
    {evaluation?.id && <>
      <div className="evaluation-meta"><span>Evaluation #{evaluation.id} · Resume {evaluation.resume_version}</span><span>{complete ? 'Completed · labels locked' : `${assigned.length}/${evaluation.sample_size} ranked · ${dirty ? 'unsaved changes' : 'saved'}`}</span></div>
      {evaluation.resume_changed && <p className="evaluation-error">Your resume has changed. This comparison still uses the original frozen resume version.</p>}
      {!complete && <>
        <div className="evaluation-instructions"><strong>Rank 1 is your best fit; rank 20 is your least suitable.</strong><p>Read each posting and use each rank exactly once. Relevance labels and notes are optional. Clear a rank before giving that number to another role.</p><p>Finishing reveals the app order and locks your labels. The sample is deliberately pooled, so its results describe these 20 roles only.</p></div>
        <div className="evaluation-toolbar"><button className="evaluation-secondary" disabled={busy || !dirty} onClick={() => save(false)}>Save progress</button><button className="evaluation-primary" disabled={busy || assigned.length !== evaluation.sample_size || new Set(assigned).size !== assigned.length} onClick={() => save(true)}>Finish and compare</button><span role="status">{busy ? 'Saving…' : dirty ? 'Save before leaving this page.' : 'Progress is saved locally.'}</span></div>
        <div className="evaluation-roles">{roles.map((role, index) => <article className="evaluation-role" key={role.id}><div className="evaluation-role-heading"><div><small>SAMPLE {String(index + 1).padStart(2, '0')} · {role.company}</small><h2>{role.title}</h2><p>{role.location} · {role.source}</p></div><label>Your rank<select aria-label={`Your rank for ${role.title} at ${role.company}`} disabled={busy} value={labels[role.id]?.rank ?? ''} onChange={event => edit(role.id, 'rank', event.target.value ? Number(event.target.value) : null)}><option value="">Unranked</option>{Array.from({ length: evaluation.sample_size }, (_, i) => i + 1).map(rank => <option key={rank} value={rank} disabled={assigned.includes(rank) && labels[role.id]?.rank !== rank}>{rank}</option>)}</select></label></div><details><summary>Read frozen job description</summary><p className="frozen-description">{role.description || 'No description was supplied by the source.'}</p>{demo ? <span className="fictional-posting">Fictional posting</span> : <a href={role.url} target="_blank" rel="noreferrer">Open source posting ↗</a>}</details><div className="evaluation-labels"><label>Would you apply?<select disabled={busy} value={labels[role.id]?.relevance || ''} onChange={event => edit(role.id, 'relevance', event.target.value || null)}><option value="">Not assessed</option><option value="suitable">Suitable</option><option value="unsuitable">Unsuitable</option><option value="uncertain">Uncertain</option></select></label><label>Notes (optional)<input disabled={busy} maxLength={500} value={labels[role.id]?.notes || ''} onChange={event => edit(role.id, 'notes', event.target.value)}/></label></div></article>)}</div>
        <div className="evaluation-toolbar"><button className="evaluation-secondary" disabled={busy || !dirty} onClick={() => save(false)}>Save progress</button><button className="evaluation-primary" disabled={busy || assigned.length !== evaluation.sample_size || new Set(assigned).size !== assigned.length} onClick={() => save(true)}>Finish and compare</button></div>
      </>}
      {complete && metrics && <>
        <div className="evaluation-metrics"><div><span>App pairwise agreement</span><strong>{(metrics.app.pairwise_agreement * 100).toFixed(2)}%</strong><small>{metrics.app.agreeing_pairs}/{metrics.app.comparable_pairs} pairs</small></div><div><span>App Spearman correlation</span><strong>{metrics.app.spearman_rho.toFixed(3)}</strong><small>−1 reversed · +1 identical</small></div><div><span>App top-five overlap</span><strong>{metrics.app.top_five_overlap.shared}/{metrics.app.top_five_overlap.denominator}</strong><small>Compared with reference top five</small></div><div><span>Local baseline agreement</span><strong>{(metrics.local.pairwise_agreement * 100).toFixed(2)}%</strong><small>No AI scores or eligibility ordering</small></div></div>
        <p className="evaluation-limitation">This is one personal evaluation on a selected sample, not a general accuracy benchmark. Top recommendations are deliberately included. Relevance labels: {metrics.app.top_five_judgments.suitable} suitable, {metrics.app.top_five_judgments.unsuitable} unsuitable, {metrics.app.top_five_judgments.uncertain} uncertain, {metrics.app.top_five_judgments.unlabeled} unassessed in the app’s top five.</p>
        <p className="evaluation-limitation">{metrics.agent ? `Existing agent shortlist: ${metrics.agent.top_five_overlap.shared}/${metrics.agent.top_five_overlap.denominator} overlap with the reference top five. ${metrics.agent.note}` : 'Agent comparison unavailable: no matching completed agent shortlist existed when this sample was frozen. No new AI requests were made.'}</p>
        <div className="evaluation-toolbar"><a className="evaluation-primary" href={`${api}/evaluations/${evaluation.id}/report`}>Download report</a><a className="evaluation-secondary" href={`${api}/evaluations/${evaluation.id}/export`}>Download reproducible JSON</a><button className="text-button" disabled={busy} onClick={create}>{aiReference ? 'Start a human evaluation' : 'Start another evaluation'}</button></div>
        <div className="comparison-scroll"><table className="comparison-table"><thead><tr><th>{aiReference ? 'AI reference rank' : 'Your rank'}</th><th>Role</th><th>App rank</th><th>Local rank</th><th>App score</th><th>Reference notes</th></tr></thead><tbody>{[...roles].sort((a, b) => labels[a.id].rank - labels[b.id].rank).map(role => <tr key={role.id}><td>{labels[role.id].rank}</td><td>{role.title}<small>{role.company}</small></td><td>{role.app_rank}</td><td>{role.local_rank}</td><td>{role.app_score ?? '—'} <small>{role.score_source}</small></td><td>{labels[role.id].notes || '?'}</td></tr>)}</tbody></table></div>
      </>}
    </>}
  </section>;
}
