import { type CallState, longDay, rupees } from "./state";

// The customer's file, as it lies on the lender's desk. It stays shut until identity is confirmed, and until then
// the browser has nothing to put in it either.
export function File({ name, state, live }: { name: string; state: CallState; live: boolean }) {
  const open = state.confirmed;
  return (
    <section className={`file ${open ? "is-open" : "is-shut"}`} aria-label={`File of ${name}`}>
      <header className="file-tab">{name}</header>
      <div className="file-body">
        {open ? <Inside state={state} /> : <Shut name={name} failed={state.failed} live={live} />}
        <div className="stamps" aria-live="polite">
          {state.stamps.map((s) => (
            <div key={s.text + s.detail} className={`stamp stamp-${s.tone}`}>
              <strong>{s.text}</strong>
              <span>{s.detail}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function Shut({ name, failed, live }: { name: string; failed: boolean; live: boolean }) {
  const first = name.split(" ")[0];
  return (
    <div className="shut">
      <svg viewBox="0 0 120 120" className="seal" aria-hidden="true">
        <circle cx="60" cy="60" r="54" />
        <circle cx="60" cy="60" r="44" />
        <path d="M44 58v-9a16 16 0 0 1 32 0v9M38 58h44v30H38z" />
      </svg>
      <p className="shut-title">{failed ? "This file stayed shut" : "Nobody has seen this file yet"}</p>
      <p>
        {failed
          ? `The birth date was wrong twice, so ${first}'s details were never loaded.`
          : `It opens when the caller gives ${first}'s birth date. Until then the agent doesn't know what is inside, and neither does this page.`}
      </p>
      {live && !failed && <p className="shut-hint">The agent only knows that the matter is personal.</p>}
    </div>
  );
}

function Inside({ state }: { state: CallState }) {
  const { dues } = state;
  if (!dues) return <p className="nothing-due">Nothing is due.</p>;
  return (
    <dl className="card">
      <div>
        <dt>Instalment</dt>
        <dd>{rupees(dues.amount)}</dd>
      </div>
      <div>
        <dt>Was due</dt>
        <dd>{longDay(dues.dueDate)}</dd>
      </div>
      {dues.lateFee > 0 && (
        <div>
          <dt>Late fee</dt>
          <dd>{rupees(dues.lateFee)}</dd>
        </div>
      )}
      <div className="total">
        <dt>To pay</dt>
        <dd>{rupees(dues.amount + dues.lateFee)}</dd>
      </div>
    </dl>
  );
}
