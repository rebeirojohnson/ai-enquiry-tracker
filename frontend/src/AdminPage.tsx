import { useEffect, useState, type FormEvent } from 'react';

const statuses = { pending: 'Pending', ready: 'Ready', failed: 'Failed' };
const intents = { pricing: 'Pricing', booking: 'Booking', complaint: 'Complaint', other: 'Other' };
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

type Enquiry = {
  id: number;
  name: string;
  email: string | null;
  phone: string | null;
  message: string;
  created_at: string;
  ai_status: keyof typeof statuses;
  intent: keyof typeof intents | null;
  draft: string | null;
  verified_draft: string | null;
  replied: boolean;
};
type Inbox = { enquiries: Enquiry[]; page: number; pages: number; canEditReply: boolean };
type ReplyUpdate = { replied: boolean } | { verified_draft: string };

function whatsappNumber(phone: string) {
  const compact = phone.trim().replace(/[\s().-]/g, '');
  return /^\+[1-9]\d{6,14}$/.test(compact) ? compact.slice(1) : null;
}

function ReplyActions({ enquiry, canEdit, saving, onUpdate }: {
  enquiry: Enquiry;
  canEdit: boolean;
  saving: boolean;
  onUpdate: (update: ReplyUpdate) => Promise<boolean>;
}) {
  const { id, email, phone, draft, verified_draft, replied } = enquiry;
  const [editedPhone, setEditedPhone] = useState<string>();
  const [editedDraft, setEditedDraft] = useState<string>();
  const reply = editedDraft ?? verified_draft ?? draft ?? '';
  const verified = Boolean(verified_draft && reply.trim() === verified_draft);
  const number = phone ? whatsappNumber(editedPhone ?? phone) : null;
  const at = email?.lastIndexOf('@') ?? -1;
  const emailLink = verified && email && at > 0
    ? `mailto:${encodeURIComponent(email.slice(0, at))}@${encodeURIComponent(email.slice(at + 1))}`
      + `?subject=${encodeURIComponent('Re: Your enquiry')}&body=${encodeURIComponent(reply.trim().replace(/\r\n|\r|\n/g, '\r\n'))}`
    : null;

  return (
    <div className="admin-reply">
      {canEdit ? (
        <div className="admin-reply-draft">
          <label htmlFor={`reply-draft-${id}`}>Reply draft</label>
          <textarea id={`reply-draft-${id}`} value={reply} maxLength={2000} rows={4} disabled={saving}
            onChange={(event) => setEditedDraft(event.target.value)} />
          <div className="admin-reply-actions">
            <button type="button" disabled={saving || !reply.trim() || verified} onClick={async () => {
              if (await onUpdate({ verified_draft: reply.trim() })) setEditedDraft(undefined);
            }}>Verify draft</button>
            <span className="hint">{verified ? 'Draft verified.' : 'Review and verify this text to unlock reply actions.'}</span>
          </div>
        </div>
      ) : verified_draft ? (
        <dl className="admin-reply-draft"><dt>Verified reply</dt><dd>{verified_draft}</dd></dl>
      ) : (
        <p className="hint">Reply actions are available after an authorized staff member verifies a draft.</p>
      )}
      {verified && phone && !whatsappNumber(phone) && (
        <div className="admin-reply-phone">
          <label htmlFor={`whatsapp-phone-${id}`}>WhatsApp number with country code</label>
          <input id={`whatsapp-phone-${id}`} type="tel" autoComplete="off" maxLength={30}
            value={editedPhone ?? phone} onChange={(event) => setEditedPhone(event.target.value)}
            aria-describedby={`whatsapp-hint-${id}`} />
          <p id={`whatsapp-hint-${id}`} className="hint">Use international format, starting with +. This does not change the saved number.</p>
        </div>
      )}
      <div className="admin-reply-actions">
        {emailLink && <a href={emailLink}>Reply by email</a>}
        {verified && number && (
          <a href={`https://wa.me/${number}?text=${encodeURIComponent(reply.trim())}`}
            target="_blank" rel="noopener noreferrer">Reply on WhatsApp (new tab)</a>
        )}
      </div>
      {verified && (emailLink || number) && <p className="hint">Send your reply in your email app or WhatsApp, then mark it as replied here.</p>}
      <label className="admin-replied-check">
        <input type="checkbox" checked={replied} disabled={!canEdit || saving}
          onChange={(event) => { void onUpdate({ replied: event.target.checked }); }} />
        Mark as replied
      </label>
    </div>
  );
}

async function changeSession(action: 'login' | 'logout', credentials?: { username: string; password: string }) {
  const csrf = await fetch('/api/csrf/', { cache: 'no-store' });
  if (!csrf.ok) throw new Error('Could not run the security check. Try again.');
  const { csrfToken } = await csrf.json();
  const response = await fetch(`/api/admin/${action}/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    body: credentials && JSON.stringify(credentials),
  });
  if (response.status === 401) throw new Error('Incorrect credentials or no staff inbox access.');
  if (response.status === 429) throw new Error('Too many sign-in attempts. Wait a minute, then try again.');
  if (!response.ok) throw new Error(action === 'login' ? 'Could not sign in. Try again.' : 'Could not sign out. Try again.');
}

export function AdminPage() {
  const [screen, setScreen] = useState<'loading' | 'sign-in' | 'inbox' | 'unavailable'>('loading');
  const [inbox, setInbox] = useState<Inbox | null>(null);
  const [status, setStatus] = useState('');
  const [intent, setIntent] = useState('');
  const [repliedFilter, setRepliedFilter] = useState('');
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState('');
  const [savingReply, setSavingReply] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let poll: number | undefined;
    const query = new URLSearchParams({ status, intent, replied: repliedFilter, page: String(page) });
    function scheduleRefresh() {
      poll = window.setTimeout(() => {
        if (document.hidden) scheduleRefresh();
        else void loadInbox(true);
      }, 5000);
    }
    async function loadInbox(background = false) {
      try {
        const response = await fetch(`/api/admin/enquiries/?${query}`, { cache: 'no-store', signal: controller.signal });
        if (response.status === 401 || response.status === 403) {
          if (controller.signal.aborted) return;
          setInbox(null);
          setScreen('sign-in');
          if (response.status === 403) setNotice('This account does not have staff inbox access.');
          return;
        }
        if (!response.ok) throw new Error('Inbox request failed');
        const data: Inbox = await response.json();
        if (controller.signal.aborted) return;
        setInbox(data);
        setScreen('inbox');
        scheduleRefresh();
      } catch {
        if (controller.signal.aborted) return;
        if (background) {
          scheduleRefresh();
          return;
        }
        setInbox(null);
        setScreen('unavailable');
        setNotice('Could not load the inbox. Try again.');
      }
    }
    void loadInbox();
    return () => {
      controller.abort();
      window.clearTimeout(poll);
    };
  }, [status, intent, repliedFilter, page, refresh]);

  async function updateReply(id: number, update: ReplyUpdate) {
    if (savingReply || !inbox?.canEditReply) return false;
    setSavingReply(true);
    setNotice('');
    try {
      const csrf = await fetch('/api/csrf/', { cache: 'no-store' });
      if (!csrf.ok) throw new Error();
      const { csrfToken } = await csrf.json();
      const response = await fetch(`/api/admin/enquiries/${id}/reply/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify(update),
      });
      if (!response.ok) throw new Error();
      const saved: ReplyUpdate = await response.json();
      setInbox((current) => current && ({
        ...current, enquiries: current.enquiries.map((row) => row.id === id ? { ...row, ...saved } : row),
      }));
      setRefresh((value) => value + 1);
      return true;
    } catch {
      setNotice('Could not save the reply update. Try again.');
      return false;
    } finally {
      setSavingReply(false);
    }
  }

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const form = new FormData(event.currentTarget);
    setPending(true);
    setNotice('');
    try {
      await changeSession('login', { username: String(form.get('username')), password: String(form.get('password')) });
      setScreen('loading');
      setRefresh((value) => value + 1);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not sign in. Try again.');
    } finally {
      setPending(false);
    }
  }

  async function signOut() {
    if (pending) return;
    setPending(true);
    setNotice('');
    try {
      await changeSession('logout');
      setInbox(null);
      setScreen('sign-in');
      setStatus('');
      setIntent('');
      setRepliedFilter('');
      setPage(1);
      setRefresh((value) => value + 1);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not sign out. Try again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="admin-page">
      <header className="admin-header">
        <div>
          <p className="eyebrow"><span aria-hidden="true" /> Enquiry tracker</p>
          <h1>Staff inbox.</h1>
        </div>
        {screen === 'inbox' && <button onClick={signOut} disabled={pending || savingReply || !inbox}>Sign out</button>}
      </header>
      <div role="alert" className={notice ? 'feedback error' : undefined}>{notice}</div>
      {screen === 'loading' && <p role="status">Loading inbox...</p>}
      {screen === 'unavailable' && <button onClick={() => {
        setNotice('');
        setScreen('loading');
        setRefresh((value) => value + 1);
      }}>Retry</button>}
      {screen === 'sign-in' && (
        <form className="form admin-login" method="post" onSubmit={signIn} aria-busy={pending}>
          <fieldset disabled={pending}>
            <legend>Sign in to review enquiries</legend>
            <label htmlFor="username">Username</label>
            <input id="username" name="username" autoComplete="username" maxLength={150} required />
            <label htmlFor="password">Password</label>
            <input id="password" name="password" type="password" autoComplete="current-password" required />
            <button type="submit">{pending ? 'Signing in...' : 'Sign in'}</button>
          </fieldset>
        </form>
      )}
      {screen === 'inbox' && (
        <section aria-label="Enquiries">
          <fieldset className="admin-filters" disabled={pending || savingReply}>
            <div>
              <label htmlFor="ai-status">AI status</label>
              <select id="ai-status" value={status} onChange={(event) => {
                setInbox(null);
                setStatus(event.target.value);
                setPage(1);
              }}>
                <option value="">All statuses</option>
                {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="replied-filter">Reply status</label>
              <select id="replied-filter" value={repliedFilter} onChange={(event) => {
                setInbox(null);
                setRepliedFilter(event.target.value);
                setPage(1);
              }}>
                <option value="">All reply statuses</option>
                <option value="false">Not replied</option>
                <option value="true">Replied</option>
              </select>
            </div>
            <div>
              <label htmlFor="intent">Intent</label>
              <select id="intent" value={intent} onChange={(event) => {
                setInbox(null);
                setIntent(event.target.value);
                setPage(1);
              }}>
                <option value="">All intents</option>
                {Object.entries(intents).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
          </fieldset>
          {!inbox && <p role="status">Loading enquiries...</p>}
          {inbox?.enquiries.length === 0 && <p role="status">No enquiries match these filters.</p>}
          {inbox && inbox.enquiries.map((row) => (
            <details className="admin-enquiry" key={row.id}>
              <summary>
                <strong>{row.name}</strong>
                {' '}<time dateTime={row.created_at}>{dateFormat.format(new Date(row.created_at))}</time>
                {' '}{statuses[row.ai_status]}{row.intent && ` / ${intents[row.intent]}`} / {row.replied ? 'Replied' : 'Not replied'}
                <span className="admin-preview">{row.message.length > 80 ? `${row.message.slice(0, 77)}...` : row.message}</span>
              </summary>
              <div className="admin-enquiry-body">
                <dl>
                  <dt>Email</dt><dd>{row.email ?? 'Not available'}</dd>
                  <dt>Phone</dt><dd>{row.phone ?? 'Not available'}</dd>
                  <dt>Message</dt><dd>{row.message}</dd>
                  <dt>Suggested reply</dt><dd>{row.draft ?? (row.ai_status === 'pending' ? 'Waiting for a draft...' : 'Not available')}</dd>
                </dl>
                <ReplyActions enquiry={row} canEdit={inbox.canEditReply} saving={pending || savingReply}
                  onUpdate={(update) => updateReply(row.id, update)} />
              </div>
            </details>
          ))}
          {inbox && inbox.pages > 1 && (
            <nav className="admin-pagination" aria-label="Enquiry pages">
              <button disabled={pending || savingReply || inbox.page <= 1} onClick={() => { setInbox(null); setPage(inbox.page - 1); }}>Previous</button>
              <span>Page {inbox.page} of {inbox.pages}</span>
              <button disabled={pending || savingReply || inbox.page >= inbox.pages} onClick={() => { setInbox(null); setPage(inbox.page + 1); }}>Next</button>
            </nav>
          )}
        </section>
      )}
    </main>
  );
}
