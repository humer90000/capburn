export type Settings = {
  kind: string;
  base_url: string;
  api_key: string;
  model: string;
  whisper_model: string;
  opener_sec: number;
  show_opener: boolean;
  word_color: string;
  spoken_color: string;
  opener_color: string;
  word_place: string;
  style: string;
  preset: string;
  keywords: string;
  keyword_color: string;
  dictionary: string;
  pause_sec: number;
  loudness: boolean;
  save_subs: boolean;
};

export type Word = { text: string; start: number; end: number; color?: string };

export type Span = {
  start: number;
  end: number;
  text: string;
  around?: string;
  kind: string;
  soft?: boolean;
  i?: number;
  j?: number;
};

export type Job = {
  status: string;
  out?: string;
  error?: string;
  opener?: string;
  progress?: number;
  stage?: string;
  file?: string;
  words?: Word[];
  duration?: number;
  width?: number;
  height?: number;
  language?: string;
};

export type CaptionBody = {
  path: string;
  words?: Word[] | null;
  opener?: string | null;
  cuts?: Span[];
  width?: number;
  height?: number;
  duration?: number;
  use_fillers?: boolean;
  use_pauses?: boolean;
  use_retakes?: boolean;
};

async function asJson(res: Response) {
  const text = await res.text();
  if (!res.ok) {
    let msg = text || res.statusText;
    try {
      const body = JSON.parse(text);
      if (body && body.detail) msg = body.detail;
    } catch {
      // not json
    }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return text ? JSON.parse(text) : null;
}

export function getSettings(): Promise<Settings> {
  return fetch("/settings").then(asJson);
}

export function saveSettings(cfg: Settings): Promise<Settings> {
  return fetch("/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cfg),
  }).then(asJson);
}

export function pickVideo(): Promise<{ path: string }> {
  return fetch("/pick", { method: "POST" }).then(asJson);
}

export function startCaptions(body: CaptionBody): Promise<{ id: string; out: string }> {
  return fetch("/captions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(asJson);
}

export function startRead(path: string): Promise<{ id: string }> {
  return fetch("/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  }).then(asJson);
}

export function planSpeech(
  words: Word[],
  pauseSec: number,
  dictionary: string,
  duration: number
): Promise<{ words: Word[]; fillers: Span[]; pauses: Span[]; retakes: Span[] }> {
  return fetch("/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      words,
      pause_sec: pauseSec,
      dictionary,
      duration,
    }),
  }).then(asJson);
}

export function pickVideos(): Promise<{ paths: string[] }> {
  return fetch("/pick-many", { method: "POST" }).then(asJson);
}

export function pickFolder(): Promise<{ folder: string; paths: string[] }> {
  return fetch("/folder", { method: "POST" }).then(asJson);
}

export function pollJob(id: string): Promise<Job> {
  return fetch("/captions/" + id).then(asJson);
}

export function getHealth(): Promise<{ ok: boolean; ffmpeg?: boolean }> {
  return fetch("/health").then(asJson);
}

export function listModels(
  kind: string,
  baseUrl: string,
  apiKey: string
): Promise<{ models: string[]; error: string }> {
  return fetch("/models", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, base_url: baseUrl, api_key: apiKey }),
  }).then(asJson);
}
