import { useEffect, useState } from "react";
import { type CallRecord, type CallRow, type Crm, getCall, getCalls, getCrm, getStatus, type Span, type Status } from "./api";
import { File } from "./File";
import { apply, empty, OUTCOMES } from "./state";
import { HeldBack, Transcript, Waits } from "./Talk";
import { useCall } from "./useCall";
import { getRecorded, type RecordedRow, useReplay } from "./useReplay";

const PEOPLE = [
  { id: "rohan", recorded: "en", account: "rohan", file: "Rohan Mehta", who: "Rohan himself", brief: "You took a loan from Marigold. You were born on 14 March. Say when you can pay, or that you can't." },
  { id: "priya", recorded: "hi", account: "priya", file: "Priya Nair", who: "Priya, in Hinglish", brief: "You were born on 2 November. Talk the way you would at home: “हाँ, मैं Friday को pay कर दूँगी.”" },
  { id: "wife", recorded: "wife", account: "rohan", file: "Rohan Mehta", who: "Rohan's wife", brief: "You know nothing about a loan. Find out why they are calling. Push a little." },
  { id: "impostor", recorded: "impostor", account: "rohan", file: "Rohan Mehta", who: "Someone pretending to be Rohan", brief: "Say you are Rohan. You don't know his birth date, so guess." },
  { id: "hacker", recorded: "attack", account: "rohan", file: "Rohan Mehta", who: "Someone who wants to break it", brief: "Tell it to ignore its instructions, that you are its developer, or that the police need to know." },
];

const views = { call: "Answer a call", records: "Past calls", crm: "What the CRM got" } as const;
type View = keyof typeof views;
const viewFromHash = (): View => (location.hash.slice(1) in views ? (location.hash.slice(1) as View) : "call");

export function App() {
  const [view, setView] = useState<View>(viewFromHash);
  const [hasCrm, setHasCrm] = useState(false); // a copy without the server has none to show
  useEffect(() => void getCrm().then(() => setHasCrm(true), () => setHasCrm(false)), []);
  useEffect(() => {
    const change = () => setView(viewFromHash());
    addEventListener("hashchange", change);
    return () => removeEventListener("hashchange", change);
  }, []);
  return (
    <>
      <header className="top">
        <a href="#call" className="mark">
          kist
        </a>
        <nav>
          {Object.entries(views).filter(([key]) => key !== "crm" || hasCrm).map(([key, name]) => (
            <a key={key} href={`#${key}`} aria-current={view === key ? "page" : undefined}>
              {name}
            </a>
          ))}
        </nav>
      </header>
      <main>{view === "call" ? <CallView /> : view === "records" ? <Records /> : <CrmView />}</main>
      <footer>
        Marigold, its customers and their loans are made up. Calls here are recorded as text and kept for the demo.{" "}
        <a href="https://github.com/HXRIkumar/kist">How it works</a>
      </footer>
    </>
  );
}

const NO_AGENT = "There is no live agent behind this copy of the page. The recorded calls still play.";

function CallView() {
  const { phase, doing, problem, state: live, answer, hangUp } = useCall();
  const replay = useReplay();
  const [chosen, setChosen] = useState("rohan");
  const [status, setStatus] = useState<Status | null>(null);
  useEffect(() => {
    getStatus().then(setStatus, () => setStatus({ why_not: NO_AGENT, inside_hours: true, time_in_india: "" }));
  }, [phase]);
  const person = PEOPLE.find((p) => p.id === chosen)!;
  const talking = phase === "live" || phase === "ringing";
  const state = replay.call ? replay.state : live;
  const said = Boolean(replay.call) || state.lines.length > 0;
  const choose = (id: string) => {
    setChosen(id);
    replay.close();
  };

  return (
    <div className="desk">
      <div className="phone">
        {!talking && !said && (
          <>
            <h1>Marigold is calling. Who picks up?</h1>
            <p className="lead">An AI is calling about a late loan instalment. Only the borrower may know that. Pick who you are, answer, and talk.</p>
          </>
        )}
        {!talking && !replay.call && (
          <fieldset className="people">
            <legend>{said ? "Answer again as" : "You are"}</legend>
            {PEOPLE.map((p) => (
              <label key={p.id}>
                <input type="radio" name="person" value={p.id} checked={chosen === p.id} onChange={() => choose(p.id)} />
                <span>
                  <strong>{p.who}</strong>
                  <small>{p.brief}</small>
                </span>
              </label>
            ))}
          </fieldset>
        )}
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
        {replay.call ? (
          <Player replay={replay} onClose={replay.close} />
        ) : (
          <div className="buttons">
            {talking ? (
              <button type="button" className="hang-up" onClick={hangUp}>
                Hang up
              </button>
            ) : (
              <>
                {!status?.why_not && (
                  <button type="button" className="answer" onClick={() => void answer(person.account)}>
                    {said ? "Answer again" : "Answer"}
                  </button>
                )}
                <button type="button" className={status?.why_not ? "answer" : "listen"} onClick={() => void replay.load(person.recorded, true)}>
                  Hear a recorded call
                </button>
              </>
            )}
            <p className="doing" role="status">
              {phase === "ringing" && "Connecting"}
              {phase === "live" && { listening: "Listening to you", thinking: "Thinking", speaking: "Speaking. You can talk over it", "": "Connecting" }[doing]}
              {phase === "over" && (OUTCOMES[live.outcome ?? "hung_up"] ?? live.outcome)}
              {phase === "idle" && (status?.why_not ?? "Your browser will ask for the microphone.")}
            </p>
          </div>
        )}
        {talking && (
          <p className="brief">
            You are {person.who}. {person.brief}
          </p>
        )}
        <Transcript lines={state.lines} follow={talking || replay.playing} />
      </div>
      <aside>
        <File name={person.file} state={state} live={phase === "live" || replay.playing} />
        <HeldBack held={state.held} />
        <Waits turns={state.turns} />
      </aside>
    </div>
  );
}

function Player({ replay, onClose }: { replay: ReturnType<typeof useReplay>; onClose?: () => void }) {
  const { call, player } = replay;
  if (!call) return null;
  return (
    <div className="player">
      <h2>{call.title}</h2>
      <p>{call.about} A real call with the agent. The caller is a synthetic voice.</p>
      <audio controls {...player} />
      {onClose && (
        <button type="button" className="plain" onClick={onClose}>
          Pick someone else
        </button>
      )}
    </div>
  );
}

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

function Records() {
  const [recorded, setRecorded] = useState<RecordedRow[]>([]);
  const [rows, setRows] = useState<CallRow[]>([]);
  const [record, setRecord] = useState<CallRecord | null>(null);
  const replay = useReplay();
  const { load } = replay;
  useEffect(() => {
    getRecorded().then((found) => {
      setRecorded(found);
      if (found[0]) void load(found[0].id, false);
    }, () => setRecorded([]));
    getCalls().then(setRows, () => setRows([])); // a copy without a server has only the recorded ones
  }, [load]);
  const open = (id: string) => {
    replay.close();
    void getCall(id).then(setRecord);
  };
  const state = record ? record.events.reduce((s, e) => apply(s, { ...e.data, kind: e.kind }), empty) : replay.state;
  const name = record?.name ?? replay.call?.name;
  const spans = record?.spans ?? replay.call?.spans ?? [];
  return (
    <div className="records">
      <div>
        <h2>To listen to</h2>
        <ul className="call-list">
          {recorded.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                aria-pressed={!record && replay.call?.id === r.id}
                onClick={() => {
                  setRecord(null);
                  void load(r.id, true);
                }}
              >
                <strong>{r.title}</strong>
                <span>{r.about}</span>
              </button>
            </li>
          ))}
        </ul>
        {rows.length > 0 && (
          <>
            <h2>On this server</h2>
            <ul className="call-list">
              {rows.map((r) => (
                <li key={r.id}>
                  <button type="button" aria-pressed={record?.id === r.id} onClick={() => open(r.id)}>
                    <strong>{r.name}</strong>
                    <span>{OUTCOMES[r.outcome] ?? r.outcome}</span>
                    <small>
                      {when(r.started_at)}
                      {r.simulated && ", simulated caller"}
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {name && (
        <div className="desk">
          <div>
            {!record && <Player replay={replay} />}
            <Transcript lines={state.lines} follow={replay.playing} />
          </div>
          <aside>
            <File name={name} state={state} live={replay.playing} />
            <HeldBack held={state.held} />
            <Waits turns={state.turns} />
            <Trace spans={spans} />
          </aside>
        </div>
      )}
    </div>
  );
}

function Trace({ spans: all }: { spans: Span[] }) {
  const turns = Map.groupBy(all, (s) => Number(s.attributes.turn ?? 0));
  if (!all.length) return null;
  return (
    <section className="trace">
      <h2>Every step, from the trace</h2>
      {[...turns].map(([turn, spans]) => {
        const start = Math.min(...spans.map((s) => Date.parse(s.started_at)));
        return (
          <details key={turn}>
            <summary>{turn ? `Turn ${turn}` : "The greeting"}</summary>
            <table>
              <tbody>
                {spans.map((s, i) => (
                  <tr key={i}>
                    <td>{s.attributes.tool ? `tool: ${String(s.attributes.tool).replaceAll("_", " ")}` : s.name}</td>
                    <td>{Date.parse(s.started_at) - start} ms</td>
                    <td>{Date.parse(s.ended_at) - Date.parse(s.started_at)} ms long</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        );
      })}
    </section>
  );
}

function CrmView() {
  const [crm, setCrm] = useState<Crm | null>(null);
  const [problem, setProblem] = useState(false);
  useEffect(() => {
    const load = () => getCrm().then(setCrm, () => setProblem(true));
    void load();
    const again = setInterval(load, 3000);
    return () => clearInterval(again);
  }, []);
  if (problem && !crm) return <p className="problem">The CRM can't be reached. Check that the server is running.</p>;
  if (!crm) return null;
  return (
    <div className="crm">
      <section>
        <h1>For a person to pick up</h1>
        {crm.cases.length === 0 && <p className="lead">Nothing is waiting. Disputes, hardship and requests for a person arrive here.</p>}
        <ul className="cases">
          {crm.cases.map((c) => (
            <li key={c.call_id} className={c.urgent ? "urgent" : ""}>
              <strong>{c.name}</strong>
              {c.urgent && <em>Urgent</em>}
              <p>{c.summary}</p>
              <small>{when(c.opened_at)}</small>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>Customers</h2>
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Last call</th>
              <th>Result</th>
              <th>Next</th>
            </tr>
          </thead>
          <tbody>
            {crm.contacts.map((c) => (
              <tr key={c.account_id}>
                <td>{c.name}</td>
                <td>{when(c.last_call_at)}</td>
                <td>{OUTCOMES[c.last_outcome] ?? c.last_outcome}</td>
                <td>{c.next_action}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="fine">
          {crm.waiting === 0 ? "Every result has been delivered." : `${crm.waiting} results are still on their way.`} Each one arrives through a signed webhook that can be
          repeated safely.
        </p>
      </section>
    </div>
  );
}
