"use client";
import { useRef, useState } from "react";
import type { Model } from "@/lib/api";
export function AudioPlayer({ url, transcripts, start }: { url: string; transcripts: Model<"AudioTranscript">[]; start?: number | null }) {
  const player = useRef<HTMLAudioElement>(null);
  const [position, setPosition] = useState(0);
  return <section><audio controls src={url} ref={player} onTimeUpdate={() => setPosition(player.current?.currentTime ?? 0)} onLoadedMetadata={() => { if (player.current && start != null) player.current.currentTime = start; }}/>{transcripts.map(transcript => <div key={transcript.document_id}><p className="subtle">{transcript.model_id} · langue {transcript.language} · transcription issue du backend</p><ol className="transcript-segments">{transcript.segments.map((segment, index) => <li key={index}><button aria-current={position >= segment.start && position < segment.end ? "true" : undefined} onClick={() => { if (player.current) { player.current.currentTime = segment.start; void player.current.play().catch(() => undefined); } }}><span>{segment.start.toFixed(1)}–{segment.end.toFixed(1)} s</span>{segment.text}</button></li>)}</ol></div>)}</section>;
}
