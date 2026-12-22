import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Span } from "./api";
import { apply, type CallState, empty, type Event } from "./state";

// A call that was held before. Its events carry the second of the recording at which they happened, so the page
// can be driven by the audio: the file opens when the birth date is right, the stamp lands when it was made.
export type Recorded = {
  id: string;
  title: string;
  about: string;
  name: string;
  outcome: string;
  audio: string;
  events: { t: number; kind: string; data: Record<string, unknown> }[];
  spans: Span[];
};
export type RecordedRow = Pick<Recorded, "id" | "title" | "about" | "name" | "outcome">;

const FOLDER = `${import.meta.env.BASE_URL}recorded/`;

export async function getRecorded(): Promise<RecordedRow[]> {
  const answer = await fetch(`${FOLDER}index.json`);
  return answer.ok ? answer.json() : [];
}

export const stateAt = (call: Recorded, seconds: number): CallState =>
  call.events.filter((e) => e.t <= seconds).reduce((s, e) => apply(s, { ...e.data, kind: e.kind } as Event), empty);

export function useReplay() {
  const [call, setCall] = useState<Recorded | null>(null);
  const [seconds, setSeconds] = useState(Number.POSITIVE_INFINITY);
  const [playing, setPlaying] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);

  const load = useCallback(async (id: string, play: boolean) => {
    const answer = await fetch(`${FOLDER}${id}.json`);
    if (!answer.ok) return;
    setCall(await answer.json());
    setSeconds(play ? 0 : Number.POSITIVE_INFINITY);
    setPlaying(play);
  }, []);

  useEffect(() => {
    if (call && playing) void audio.current?.play().catch(() => setPlaying(false));
    // Only when another call is loaded. Pausing and playing after that is up to the audio element.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [call]);

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => {
      if (audio.current) setSeconds(audio.current.currentTime);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const shown = call ? call.events.filter((e) => e.t <= seconds).length : 0;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const state = useMemo(() => (call ? stateAt(call, seconds) : empty), [call, shown]);

  const player = {
    ref: audio,
    src: call ? FOLDER + call.audio : undefined,
    onPlay: () => setPlaying(true),
    onPause: () => setPlaying(false),
    onSeeked: () => audio.current && setSeconds(audio.current.currentTime),
  };
  return { call, state, playing, load, player, close: () => setCall(null) };
}
