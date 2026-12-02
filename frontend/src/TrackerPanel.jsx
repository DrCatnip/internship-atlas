import React, { useEffect, useState } from 'react';
import './tracker.css';

const STATUSES = [
  'saved',
  'shortlisted',
  'drafted',
  'applied',
  'followed_up',
  'interview',
  'offer',
  'rejected',
  'withdrawn',
];

const STATUS_LABELS = {
  saved: 'Saved',
  shortlisted: 'Shortlisted',
  drafted: 'Drafted',
  applied: 'Applied',
  followed_up: 'Followed up',
  interview: 'Interview',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
};

function formatDate(value) {
  if (!value) return '—';
  return new Date(`${value}T00:00:00`).toLocaleDateString();
}

function FollowUpSection({ title, items, loading, busyId, onAction }) {
  return <section className="tracker-reminder-section">
    <h2>{title}</h2>
    {!loading && items.length === 0 && <p className="tracker-empty">Nothing here.</p>}
    {items.map(item => <article className="tracker-follow-up" key={item.id}>
      <div>
        <strong>{item.company}</strong>
        <span>{item.title}</span>
        <time dateTime={item.due_on}>Due {formatDate(item.due_on)}</time>
      </div>
      <div className="tracker-follow-up-actions">
        <button disabled={busyId === item.id} onClick={() => onAction(item.id, 'done')}>Done</button>
        <button disabled={busyId === item.id} onClick={() => onAction(item.id, 'skip')}>Skip</button>
        <button disabled={busyId === item.id} onClick={() => onAction(item.id, 'snooze')}>Snooze 3 days</button>
      </div>
    </article>)}
  </section>;
}

function fieldsForDraft(draft) {
  let edited = null;
  if (draft.edited_text) {
    try { edited = JSON.parse(draft.edited_text); } catch { edited = null; }
  }
  return {
    email_subject: edited?.email_subject ?? draft.email_subject ?? '',
    email_body: edited?.email_body ?? draft.email_body ?? '',
    linkedin_note: edited?.linkedin_note ?? draft.linkedin_note ?? '',
    cover_paragraph: edited?.cover_paragraph ?? draft.cover_paragraph ?? '',
  };
}

function ApplicationDetail({ applicationId, request, disabledTitle, dueFollowUpIds, onClose, onChanged }) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notes, setNotes] = useState('');
  const [appliedOn, setAppliedOn] = useState('');
  const [savingField, setSavingField] = useState('');
  const [newContact, setNewContact] = useState({ name: '', role: '', email: '', linkedin_url: '' });
  const [contactEdits, setContactEdits] = useState({});
  const [savingContact, setSavingContact] = useState('');
  const [customFollowUp, setCustomFollowUp] = useState({ due_on: '', kind: 'custom' });
  const [draftTone, setDraftTone] = useState('concise');
  const [draftContactId, setDraftContactId] = useState('');
  const [generatingDraft, setGeneratingDraft] = useState(false);
  const [draftEdits, setDraftEdits] = useState({});
  const [dirtyDrafts, setDirtyDrafts] = useState({});
  const [savingDraft, setSavingDraft] = useState('');
  const [followUpDrafts, setFollowUpDrafts] = useState({});
  const [generatingFollowUp, setGeneratingFollowUp] = useState('');
  const [copyMessage, setCopyMessage] = useState('');

  async function loadDetail() {
    setLoading(true);
    setError('');
    try {
      const next = await request(`/applications/${applicationId}`);
      setDetail(next);
      setNotes(next.notes || '');
      setAppliedOn(next.applied_on || '');
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { loadDetail(); }, [applicationId]);

  async function saveApplicationField(field, value) {
    const savedValue = field === 'notes' ? detail?.notes || '' : detail?.applied_on || null;
    const nextValue = field === 'notes' ? value : value || null;
    if (savedValue === nextValue) return;
    setSavingField(field);
    setError('');
    try {
      const updated = await request(`/applications/${applicationId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ [field]: nextValue }),
      });
      setDetail(updated);
      setNotes(updated.notes || '');
      setAppliedOn(updated.applied_on || '');
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSavingField('');
    }
  }

  async function addContact(event) {
    event.preventDefault();
    setSavingContact('new');
    setError('');
    try {
      await request(`/applications/${applicationId}/contacts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newContact),
      });
      setNewContact({ name: '', role: '', email: '', linkedin_url: '' });
      await loadDetail();
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSavingContact('');
    }
  }

  function editContact(contact, field, value) {
    setContactEdits(current => ({
      ...current,
      [contact.id]: {
        ...(current[contact.id] || {
          name: contact.name,
          role: contact.role || '',
          email: contact.email || '',
          linkedin_url: contact.linkedin_url || '',
        }),
        [field]: value,
      },
    }));
  }

  async function saveContact(contact) {
    const changes = contactEdits[contact.id];
    if (!changes) return;
    setSavingContact(String(contact.id));
    setError('');
    try {
      await request(`/contacts/${contact.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(changes),
      });
      setContactEdits(current => {
        const next = { ...current };
        delete next[contact.id];
        return next;
      });
      await loadDetail();
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSavingContact('');
    }
  }

  async function deleteContact(contactId) {
    setSavingContact(String(contactId));
    setError('');
    try {
      await request(`/contacts/${contactId}`, { method: 'DELETE' });
      setContactEdits(current => {
        const next = { ...current };
        delete next[contactId];
        return next;
      });
      if (draftContactId === String(contactId)) setDraftContactId('');
      await loadDetail();
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSavingContact('');
    }
  }

  async function addFollowUp(event) {
    event.preventDefault();
    setError('');
    try {
      await request(`/applications/${applicationId}/followups`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(customFollowUp),
      });
      setCustomFollowUp({ due_on: '', kind: 'custom' });
      await loadDetail();
      await onChanged();
    } catch (e) {
      setError(e.message);
    }
  }

  async function generateDraft() {
    setGeneratingDraft(true);
    setError('');
    try {
      await request(`/applications/${applicationId}/drafts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          tone: draftTone,
          ...(draftContactId && { contact_id: Number(draftContactId) }),
        }),
      });
      await loadDetail();
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setGeneratingDraft(false);
    }
  }

  function draftValues(draft) {
    return draftEdits[draft.id] || fieldsForDraft(draft);
  }

  function editDraft(draft, field, value) {
    setDraftEdits(current => ({
      ...current,
      [draft.id]: {
        ...(current[draft.id] || fieldsForDraft(draft)),
        [field]: value,
      },
    }));
    setDirtyDrafts(current => ({ ...current, [draft.id]: true }));
  }

  async function saveDraft(draft) {
    const editedText = JSON.stringify(draftValues(draft));
    setSavingDraft(String(draft.id));
    setError('');
    try {
      await request(`/drafts/${draft.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ edited_text: editedText }),
      });
      setDetail(current => ({
        ...current,
        outreach_drafts: current.outreach_drafts.map(item =>
          item.id === draft.id ? { ...item, edited_text: editedText } : item,
        ),
      }));
      setDirtyDrafts(current => ({ ...current, [draft.id]: false }));
    } catch (e) {
      setError(e.message);
    } finally {
      setSavingDraft('');
    }
  }

  async function copyDraftField(label, value) {
    setCopyMessage('');
    try {
      await navigator.clipboard.writeText(value);
      setCopyMessage(`${label} copied.`);
    } catch {
      setError('Clipboard access is unavailable. Select and copy the text manually.');
    }
  }

  async function generateFollowUp(followUp) {
    setGeneratingFollowUp(String(followUp.id));
    setError('');
    try {
      const generated = await request(`/followups/${followUp.id}/draft`, { method: 'POST' });
      setFollowUpDrafts(current => ({ ...current, [followUp.id]: generated }));
      await loadDetail();
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setGeneratingFollowUp('');
    }
  }

  if (loading && !detail) {
    return <section className="tracker-detail" role="status"><span className="spinner"/> Loading application…</section>;
  }
  if (!detail) {
    return <section className="tracker-detail">
      <button className="tracker-detail-close" onClick={onClose}>Close</button>
      {error && <p className="tracker-detail-error" role="alert">{error}</p>}
      <button onClick={loadDetail}>Retry</button>
    </section>;
  }

  return <section className="tracker-detail" aria-label={`Application details for ${detail.title}`}>
    <header className="tracker-detail-heading">
      <div>
        <div className="section-kicker">APPLICATION DETAILS</div>
        <h2>{detail.title}</h2>
        <p>{detail.company}</p>
      </div>
      <button className="tracker-detail-close" onClick={onClose}>Close</button>
    </header>
    {error && <p className="tracker-detail-error" role="alert">{error}</p>}
    <div className="tracker-detail-fields">
      <label>Applied date
        <input
          type="date"
          value={appliedOn}
          disabled={savingField === 'applied_on'}
          onChange={event => setAppliedOn(event.target.value)}
          onBlur={() => saveApplicationField('applied_on', appliedOn)}
        />
      </label>
      <label className="tracker-notes-field">Notes
        <textarea
          maxLength={10000}
          value={notes}
          disabled={savingField === 'notes'}
          onChange={event => setNotes(event.target.value)}
          onBlur={() => saveApplicationField('notes', notes)}
          rows={3}
        />
        <small>{savingField === 'notes' ? 'Saving…' : 'Saved when you leave this field.'}</small>
      </label>
    </div>

    <section className="tracker-detail-section">
      <h3>Status history</h3>
      {detail.events.length
        ? <ol className="tracker-events">{detail.events.map(event => <li key={event.id}>
          <strong>{event.from_status ? STATUS_LABELS[event.from_status] || event.from_status : 'Created'}</strong>
          <span>→ {STATUS_LABELS[event.to_status] || event.to_status}</span>
          <time dateTime={event.timestamp}>{new Date(event.timestamp).toLocaleString()}</time>
          {event.note && <p>{event.note}</p>}
        </li>)}</ol>
        : <p className="tracker-detail-empty">No status changes yet.</p>}
    </section>

    <section className="tracker-detail-section">
      <h3>Contacts</h3>
      {detail.contacts.map(contact => {
        const values = contactEdits[contact.id] || {
          name: contact.name,
          role: contact.role || '',
          email: contact.email || '',
          linkedin_url: contact.linkedin_url || '',
        };
        return <form className="tracker-contact" key={contact.id} onSubmit={event => { event.preventDefault(); saveContact(contact); }}>
          {[
            ['name', 'Name'],
            ['role', 'Role'],
            ['email', 'Email'],
            ['linkedin_url', 'LinkedIn URL'],
          ].map(([field, label]) => <label key={field}>{label}
            <input
              type={field === 'email' ? 'email' : field === 'linkedin_url' ? 'url' : 'text'}
              maxLength={field === 'email' ? 254 : field === 'linkedin_url' ? 500 : 150}
              required={field === 'name'}
              value={values[field]}
              onChange={event => editContact(contact, field, event.target.value)}
            />
          </label>)}
          <div className="tracker-contact-actions">
            <button type="submit" disabled={!contactEdits[contact.id] || savingContact === String(contact.id)}>Save contact</button>
            <button type="button" disabled={savingContact === String(contact.id)} onClick={() => deleteContact(contact.id)}>Delete</button>
          </div>
        </form>;
      })}
      {detail.contacts.length === 0 && <p className="tracker-detail-empty">No contacts added.</p>}
      <form className="tracker-contact tracker-contact-new" onSubmit={addContact}>
        {[
          ['name', 'Name'],
          ['role', 'Role'],
          ['email', 'Email'],
          ['linkedin_url', 'LinkedIn URL'],
        ].map(([field, label]) => <label key={field}>{label}
          <input
            type={field === 'email' ? 'email' : field === 'linkedin_url' ? 'url' : 'text'}
            maxLength={field === 'email' ? 254 : field === 'linkedin_url' ? 500 : 150}
            required={field === 'name'}
            value={newContact[field]}
            onChange={event => setNewContact(current => ({ ...current, [field]: event.target.value }))}
          />
        </label>)}
        <button type="submit" disabled={savingContact === 'new'}>{savingContact === 'new' ? 'Adding…' : 'Add contact'}</button>
      </form>
    </section>

    <section className="tracker-detail-section">
      <h3>Follow-ups</h3>
      {detail.follow_ups.map(followUp => {
        const generated = followUpDrafts[followUp.id];
        const canDraft = followUp.status === 'pending' && dueFollowUpIds.has(followUp.id);
        return <article className="tracker-detail-follow-up" key={followUp.id}>
          <div>
            <strong>{followUp.kind}</strong>
            <span>{formatDate(followUp.due_on)} · {followUp.status}</span>
          </div>
          {followUp.draft_text && <p className="tracker-follow-up-draft">{followUp.draft_text}</p>}
          {generated?.grounded === false && <div className="tracker-draft-warning" role="alert">
            <strong>These statements could not be verified against your resume. Check them before using.</strong>
            {generated.failing_claims?.length > 0 && <ul>{generated.failing_claims.map((claim, index) => <li key={index}>{claim}</li>)}</ul>}
          </div>}
          {canDraft && <button
            className="tracker-draft-button"
            title={disabledTitle || undefined}
            disabled={!!disabledTitle || generatingFollowUp === String(followUp.id)}
            onClick={() => generateFollowUp(followUp)}
          >{generatingFollowUp === String(followUp.id) ? 'Drafting…' : 'Draft follow-up'}</button>}
        </article>;
      })}
      {detail.follow_ups.length === 0 && <p className="tracker-detail-empty">No follow-ups scheduled.</p>}
      <form className="tracker-custom-follow-up" onSubmit={addFollowUp}>
        <label>Due date<input required type="date" value={customFollowUp.due_on} onChange={event => setCustomFollowUp(current => ({ ...current, due_on: event.target.value }))}/></label>
        <label>Kind<input maxLength={80} value={customFollowUp.kind} onChange={event => setCustomFollowUp(current => ({ ...current, kind: event.target.value }))}/></label>
        <button type="submit">Add custom follow-up</button>
      </form>
    </section>

    <section className="tracker-detail-section tracker-drafts-section">
      <div className="tracker-draft-controls">
        <div>
          <h3>Outreach drafts</h3>
          <p>Drafts only. Copy and send them yourself.</p>
        </div>
        <label>Tone
          <select value={draftTone} onChange={event => setDraftTone(event.target.value)}>
            <option value="concise">Concise</option>
            <option value="friendly">Friendly</option>
            <option value="formal">Formal</option>
          </select>
        </label>
        <label>Contact (optional)
          <select value={draftContactId} onChange={event => setDraftContactId(event.target.value)}>
            <option value="">No specific contact</option>
            {detail.contacts.map(contact => <option value={contact.id} key={contact.id}>{contact.name}</option>)}
          </select>
        </label>
        <button
          className="tracker-draft-button"
          title={disabledTitle || undefined}
          disabled={!!disabledTitle || generatingDraft}
          onClick={generateDraft}
        >{generatingDraft ? 'Generating…' : 'Generate draft'}</button>
      </div>
      {copyMessage && <p className="tracker-copy-message" role="status">{copyMessage}</p>}
      {detail.outreach_drafts.map(draft => {
        const values = draftValues(draft);
        const failingClaims = draft.failing_claims || draft.payload?.failing_claims || [];
        return <article className="tracker-outreach-draft" key={draft.id}>
          <div className="tracker-draft-meta">{draft.tone.charAt(0).toUpperCase() + draft.tone.slice(1)} tone · {formatDate(draft.created_on)}</div>
          {draft.grounded === false && <div className="tracker-draft-warning" role="alert">
            <strong>These statements could not be verified against your resume. Check them before using.</strong>
            {failingClaims.length > 0 && <ul>{failingClaims.map((claim, index) => <li key={index}>{claim}</li>)}</ul>}
          </div>}
          {[
            ['email_subject', 'Email subject'],
            ['email_body', 'Email body'],
            ['linkedin_note', 'LinkedIn note'],
            ['cover_paragraph', 'Cover paragraph'],
          ].map(([field, label]) => <div className="tracker-draft-field" key={field}>
            <label htmlFor={`draft-${draft.id}-${field}`}>{label}</label>
            <textarea
              id={`draft-${draft.id}-${field}`}
              maxLength={field === 'linkedin_note' ? 300 : undefined}
              rows={field === 'email_subject' ? 2 : 4}
              value={values[field]}
              onChange={event => editDraft(draft, field, event.target.value)}
            />
            <span>
              {field === 'linkedin_note' && <small>{values.linkedin_note.length}/300 characters</small>}
              <button type="button" onClick={() => copyDraftField(label, values[field])}>Copy</button>
            </span>
          </div>)}
          <button
            type="button"
            className="tracker-draft-button"
            disabled={!dirtyDrafts[draft.id] || savingDraft === String(draft.id)}
            onClick={() => saveDraft(draft)}
          >{savingDraft === String(draft.id) ? 'Saving…' : 'Save edits'}</button>
        </article>;
      })}
      {detail.outreach_drafts.length === 0 && <p className="tracker-detail-empty">No outreach drafts yet.</p>}
    </section>
  </section>;
}

export default function TrackerPanel({ request, onApplicationsChange, demo = false, aiEnabled = true }) {
  const [applications, setApplications] = useState([]);
  const [due, setDue] = useState([]);
  const [overdue, setOverdue] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [savingManual, setSavingManual] = useState(false);
  const [error, setError] = useState('');
  const [manual, setManual] = useState({ company: '', title: '', url: '' });
  const [selectedApplicationId, setSelectedApplicationId] = useState(null);
  const disabledTitle = demo ? 'Disabled in demo mode' : !aiEnabled ? 'Disabled by NO_AI' : '';
  const dueFollowUpIds = new Set([...due, ...overdue].map(followUp => followUp.id));

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [applicationData, dueData, overdueData] = await Promise.all([
        request('/applications'),
        request('/followups/due'),
        request('/followups/overdue'),
      ]);
      const nextApplications = applicationData.applications || [];
      setApplications(nextApplications);
      setDue(dueData.followups || []);
      setOverdue(overdueData.followups || []);
      onApplicationsChange(nextApplications);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  async function updateFollowUp(id, action) {
    setBusyId(id);
    setError('');
    try {
      const path = action === 'snooze'
        ? `/followups/${id}/snooze`
        : `/followups/${id}/${action}`;
      await request(path, {
        method: 'POST',
        ...(action === 'snooze' && {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ days: 3 }),
        }),
      });
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusyId(null);
    }
  }

  async function updateStatus(application, status) {
    setBusyId(application.id);
    setError('');
    try {
      await request(`/applications/${application.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      });
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusyId(null);
    }
  }

  async function addManual(event) {
    event.preventDefault();
    setSavingManual(true);
    setError('');
    try {
      await request('/applications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(manual),
      });
      setManual({ company: '', title: '', url: '' });
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setSavingManual(false);
    }
  }

  return <section className="tracker-panel" aria-label="Application tracker">
    <header className="tracker-heading">
      <div>
        <div className="section-kicker">APPLICATION TRACKER</div>
        <h1>Keep each opportunity moving.</h1>
        <p>Track applications and follow-ups in one place.</p>
      </div>
    </header>

    {error && <div className="tracker-error" role="alert">
      <span>{error}</span>
      <button onClick={load} disabled={loading}>Retry</button>
    </div>}
    {loading && <p className="tracker-loading" role="status"><span className="spinner"/> Loading your tracker…</p>}

    <div className="tracker-reminders">
      <FollowUpSection
        title="Due today"
        items={due}
        loading={loading}
        busyId={busyId}
        onAction={updateFollowUp}
      />
      <FollowUpSection
        title="Overdue"
        items={overdue}
        loading={loading}
        busyId={busyId}
        onAction={updateFollowUp}
      />
    </div>

    <section className="tracker-applications">
      <div className="tracker-section-heading">
        <div>
          <div className="section-kicker">YOUR PIPELINE</div>
          <h2>Applications</h2>
        </div>
        <span>{applications.length} roles</span>
      </div>
      {!loading && applications.length === 0 && <p className="tracker-empty">No applications yet. Track a role from Jobs or add one manually.</p>}
      {!loading && applications.length > 0 && <div className="tracker-board">
        {STATUSES.map(status => {
          const group = applications.filter(application => application.status === status);
          return <section className="tracker-column" key={status}>
            <h3>{STATUS_LABELS[status]} <span>{group.length}</span></h3>
            {group.length === 0
              ? <p className="tracker-column-empty">No roles</p>
              : group.map(application => <article className="tracker-application" key={application.id}>
                <button
                  type="button"
                  className="tracker-application-open"
                  onClick={() => setSelectedApplicationId(application.id)}
                >
                  <span className="tracker-company">{application.company}</span>
                  <strong>{application.title}</strong>
                  <span>Applied <time dateTime={application.applied_on || undefined}>{formatDate(application.applied_on)}</time></span>
                  <span>Next follow-up <time dateTime={application.next_follow_up_on || undefined}>{formatDate(application.next_follow_up_on)}</time></span>
                </button>
                <label>
                  Status
                  <select
                    aria-label={`Status for ${application.title} at ${application.company}`}
                    value={application.status}
                    disabled={busyId === application.id}
                    onChange={event => updateStatus(application, event.target.value)}
                  >
                    {STATUSES.map(option => <option value={option} key={option}>{STATUS_LABELS[option]}</option>)}
                  </select>
                </label>
              </article>)}
          </section>;
        })}
      </div>}
    </section>

    {selectedApplicationId && <ApplicationDetail
      key={selectedApplicationId}
      applicationId={selectedApplicationId}
      request={request}
      disabledTitle={disabledTitle}
      dueFollowUpIds={dueFollowUpIds}
      onClose={() => setSelectedApplicationId(null)}
      onChanged={load}
    />}

    <form className="tracker-manual" onSubmit={addManual}>
      <div>
        <div className="section-kicker">ADD A ROLE</div>
        <h2>Add manually</h2>
      </div>
      <label>Company<input required maxLength={200} value={manual.company} onChange={event => setManual(current => ({ ...current, company: event.target.value }))}/></label>
      <label>Title<input required maxLength={300} value={manual.title} onChange={event => setManual(current => ({ ...current, title: event.target.value }))}/></label>
      <label>Posting URL<input required type="url" maxLength={2048} value={manual.url} onChange={event => setManual(current => ({ ...current, url: event.target.value }))}/></label>
      <button type="submit" disabled={savingManual}>{savingManual ? 'Adding…' : 'Add to tracker'}</button>
    </form>
  </section>;
}
