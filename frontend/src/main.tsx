import { useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { AdminPage } from './AdminPage';
import './style.css';

const fields = [
  { name: 'name', label: 'Full name', type: 'text', autocomplete: 'name', maxLength: 100 },
  { name: 'email', label: 'Email address', type: 'email', autocomplete: 'email', maxLength: 254 },
  { name: 'phone', label: 'Phone number', type: 'tel', autocomplete: 'tel', maxLength: 30 },
  { name: 'message', label: 'Your message', maxLength: 4000 },
] as const;
type Field = (typeof fields)[number]['name'];
type Errors = Partial<Record<Field, string[]>>;

function EnquiryForm() {
  const [pending, setPending] = useState(false);
  const [received, setReceived] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [notice, setNotice] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const form = event.currentTarget;
    const payload = Object.fromEntries(fields.map(({ name }) => {
      const value = new FormData(form).get(name);
      return [name, typeof value === 'string' ? value.trim() : ''];
    }));

    setErrors({});
    setNotice('');
    setReceived(false);
    setPending(true);
    try {
      const csrf = await fetch('/api/csrf/', { cache: 'no-store' });
      if (!csrf.ok) throw new Error('CSRF request failed');
      const { csrfToken } = await csrf.json();
      const response = await fetch('/api/enquiries/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify(payload),
      });
      if (response.status === 201) {
        form.reset();
        setReceived(true);
      } else if (response.status === 400) {
        const result = await response.json();
        setErrors(result.errors ?? {});
        setNotice(result.errors ? 'Check the highlighted fields below.' : 'Could not submit the form. Please try again.');
      } else if (response.status === 429) {
        setNotice('Too many submissions. Wait a minute, then try again.');
      } else if (response.status === 503) {
        setNotice('We could not save your enquiry. Please try again.');
      } else if (response.status === 403) {
        setNotice('The form security check failed. Please try again.');
      } else {
        throw new Error('Unexpected submission response');
      }
    } catch {
      setNotice('We could not confirm receipt. Check your connection before trying again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="page">
      <header className="intro">
        <p className="eyebrow"><span aria-hidden="true" /> Enquiry desk</p>
        <h1>Send an enquiry.</h1>
        <p>Ask about pricing, make a booking enquiry, or tell us what else we can help with.</p>
      </header>
      <form className="form" onSubmit={submit} aria-busy={pending}>
        <div role="status" className={received ? 'feedback success' : undefined}>
          {received && 'Thank you. We received your enquiry.'}
        </div>
        <div role="alert" className={notice ? 'feedback error' : undefined}>{notice}</div>
        <fieldset disabled={pending}>
          <legend>Tell us how to reach you</legend>
          <p id="contact-hint" className="hint">Enter an email address, a phone number, or both.</p>
          <div className="fields">
            {fields.map((field) => {
              const { name, label, maxLength } = field;
              const fieldErrors = errors[name];
              const contact = name === 'email' || name === 'phone';
              const describedBy = [contact && 'contact-hint', fieldErrors && `${name}-error`].filter(Boolean).join(' ');
              const attrs = { id: name, name, maxLength, required: !contact,
                'aria-invalid': fieldErrors ? true : undefined,
                'aria-describedby': describedBy || undefined };
              return (
                <div key={name} className={contact ? 'contact field' : 'field'}>
                  <label htmlFor={name}>{label}</label>
                  {'type' in field
                    ? <input {...attrs} type={field.type} autoComplete={field.autocomplete} />
                    : <textarea {...attrs} rows={5} />}
                  {fieldErrors && <p className="field-error" id={`${name}-error`}>{fieldErrors.join(' ')}</p>}
                </div>
              );
            })}
          </div>
          <p className="privacy" id="privacy-note">
            We send your message to an AI provider to categorize it and suggest a reply for staff review.
            Please leave sensitive information out of the message.
          </p>
          <button type="submit" aria-describedby="privacy-note">{pending ? 'Sending...' : 'Send enquiry'}</button>
        </fieldset>
      </form>
    </main>
  );
}

const isAdmin = /^\/admin\/?$/.test(window.location.pathname);
if (isAdmin) document.title = 'Staff inbox | Enquiry tracker';
createRoot(document.getElementById('root')!).render(isAdmin ? <AdminPage /> : <EnquiryForm />);
