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
};
type Inbox = { enquiries: Enquiry[]; page: number; pages: number };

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
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    let poll: number | undefined;
    const query = new URLSearchParams({ status, intent, page: String(page) });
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
  }, [status, intent, page, refresh]);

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
        {screen === 'inbox' && <button onClick={signOut} disabled={pending || !inbox}>Sign out</button>}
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
          <fieldset className="admin-filters" disabled={pending}>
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
                {' '}{statuses[row.ai_status]}{row.intent && ` / ${intents[row.intent]}`}
                <span className="admin-preview">{row.message.length > 80 ? `${row.message.slice(0, 77)}...` : row.message}</span>
              </summary>
              <div className="admin-enquiry-body">
                <dl>
                  <dt>Email</dt><dd>{row.email ?? 'Not available'}</dd>
                  <dt>Phone</dt><dd>{row.phone ?? 'Not available'}</dd>
                  <dt>Message</dt><dd>{row.message}</dd>
                  <dt>Suggested reply</dt><dd>{row.draft ?? (row.ai_status === 'pending' ? 'Waiting for a draft...' : 'Not available')}</dd>
                </dl>
              </div>
            </details>
          ))}
          {inbox && inbox.pages > 1 && (
            <nav className="admin-pagination" aria-label="Enquiry pages">
              <button disabled={pending || inbox.page <= 1} onClick={() => { setInbox(null); setPage(inbox.page - 1); }}>Previous</button>
              <span>Page {inbox.page} of {inbox.pages}</span>
              <button disabled={pending || inbox.page >= inbox.pages} onClick={() => { setInbox(null); setPage(inbox.page + 1); }}>Next</button>
            </nav>
          )}
        </section>
      )}
    </main>
  );
}
