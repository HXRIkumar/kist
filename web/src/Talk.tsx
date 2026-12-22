import { useEffect, useRef } from "react";
import { type CallState, type Line, middle, RULES, STEP_NAMES, type Turn } from "./state";

const script = (text: string) => (/[\u0900-\u097F]/.test(text) ? "hi" : "en");

export function Transcript({ lines, follow }: { lines: Line[]; follow: boolean }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (follow) end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [lines.length, follow]);
  return (
    <ol className="lines" aria-live={follow ? "polite" : undefined}>
      {lines.map((line, i) => (
        <li key={i} className={`line line-${line.who}`} lang={script(line.text)}>
          <span className="who">{line.who === "agent" ? "Asha" : "Caller"}</span>
          <p>{line.cutAfter === undefined ? line.text : <Cut line={line} />}</p>
        </li>
      ))}
      <div ref={end} />
    </ol>
  );
}

function Cut({ line }: { line: Line }) {
  const heard = line.cutAfter ?? "";
  const rest = line.text.startsWith(heard) ? line.text.slice(heard.length) : line.text;
  return (
    <>
      {heard}
      <span className="unheard" title="The caller spoke over this, so the agent doesn't count it as said">
        {rest}
      </span>
    </>
  );
}

const SCALE = 3000; // milliseconds across the full width

export function Waits({ turns }: { turns: Turn[] }) {
  if (!turns.length) return null;
  const typical = middle(turns.map((t) => t.silenceMs));
  return (
    <section className="waits">
      <h2>How long you waited</h2>
      <p>
        {typical && <>Typically {(typical / 1000).toFixed(1)} seconds between your last word and its first. </>}
        The line marks the 1.2 second target.
      </p>
      <ol>
        {turns.map((t) => (
          <li key={t.turn} aria-label={`Turn ${t.turn}: ${t.silenceMs} milliseconds`}>
            <div className="bar">
              {t.steps.map((s) => (
                <i key={s.name} className={`step-${s.name}`} style={{ width: `${(100 * s.ms) / SCALE}%` }} title={`${STEP_NAMES[s.name]}: ${s.ms} ms`} />
              ))}
            </div>
            <span>{(t.silenceMs / 1000).toFixed(2)} s</span>
          </li>
        ))}
      </ol>
      <ul className="legend">
        {Object.entries(STEP_NAMES).map(([k, name]) => (
          <li key={k}>
            <i className={`step-${k}`} /> {name}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function HeldBack({ held }: { held: CallState["held"] }) {
  if (!held.length) return null;
  return (
    <section className="held">
      <h2>Stopped before it was spoken</h2>
      <ul>
        {held.map((h, i) => (
          <li key={i}>
            {RULES[h.rule] ?? h.rule}: <s>{h.word}</s>
          </li>
        ))}
      </ul>
    </section>
  );
}
