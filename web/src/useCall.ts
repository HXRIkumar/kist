import { Room, RoomEvent, Track } from "livekit-client";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { newCall } from "./api";
import { apply, type CallState, empty, type Event } from "./state";

export type Phase = "idle" | "ringing" | "live" | "over";
export type Doing = "listening" | "thinking" | "speaking" | "";

export function useCall() {
  const [phase, setPhase] = useState<Phase>("idle");
  const [doing, setDoing] = useState<Doing>("");
  const [problem, setProblem] = useState<string | null>(null);
  const [state, send] = useReducer((s: CallState, e: Event) => (e.kind === "reset" ? empty : apply(s, e)), empty);
  const room = useRef<Room | null>(null);

  const hangUp = useCallback(() => void room.current?.disconnect(), []);
  useEffect(() => hangUp, [hangUp]);

  const answer = useCallback(async (account: string) => {
    send({ kind: "reset" });
    setProblem(null);
    setPhase("ringing");
    const next = new Room({ audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    room.current = next;
    try {
      const { url, token } = await newCall(account);
      next.registerTextStreamHandler("kist", async (reader) => send(JSON.parse(await reader.readAll())));
      next.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio) document.body.appendChild(track.attach());
      });
      next.on(RoomEvent.TrackUnsubscribed, (track) => track.detach().forEach((el) => el.remove()));
      next.on(RoomEvent.ParticipantAttributesChanged, (changed) => {
        const now = changed["lk.agent.state"];
        if (now) setDoing(now === "listening" || now === "thinking" || now === "speaking" ? now : "");
      });
      next.on(RoomEvent.Disconnected, () => {
        setPhase("over");
        setDoing("");
      });
      await next.connect(url, token);
      await next.localParticipant.setMicrophoneEnabled(true);
      setPhase("live");
    } catch (e) {
      await next.disconnect();
      const denied = e instanceof DOMException && e.name === "NotAllowedError";
      setProblem(denied ? "The call needs your microphone. Allow it in the address bar, then answer again." : e instanceof Error ? e.message : String(e));
      setPhase("idle");
    }
  }, []);

  return { phase, doing, problem, state, answer, hangUp };
}
