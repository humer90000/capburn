import { DragEvent, FormEvent, ReactNode, useEffect, useRef, useState } from "react";
import {
  CaptionBody,
  Settings,
  Span,
  Word,
  getHealth,
  getSettings,
  listModels,
  pickFolder,
  pickVideo,
  pickVideos,
  planSpeech,
  pollJob,
  saveSettings,
  startCaptions,
  startRead,
} from "./api";

const LOCAL: Record<string, string> = {
  ollama: "http://127.0.0.1:11434/v1",
  lmstudio: "http://127.0.0.1:1234/v1",
};

const SIZES = ["tiny", "base", "small", "medium", "large"];

const empty: Settings = {
  kind: "none",
  base_url: "",
  api_key: "",
  model: "",
  whisper_model: "small",
  opener_sec: 2,
  show_opener: true,
  word_color: "#ffffff",
  spoken_color: "#ffffff",
  opener_color: "#ffe500",
  word_place: "middle",
  style: "pop",
  preset: "original",
  keywords: "",
  keyword_color: "#7dff6b",
  dictionary: "",
  pause_sec: 0.6,
  loudness: false,
  save_subs: false,
};

type Item = {
  path: string;
  progress: number;
  stage: string;
  status: string;
  words?: Word[];
  opener?: string;
  duration?: number;
  width?: number;
  height?: number;
};

function fileName(path: string) {
  const parts = path.split(/[/\\]/);
  return parts[parts.length - 1] || path;
}

function fillAddress(prev: Settings, kind: string): Settings {
  const known = Object.values(LOCAL);
  const blank = !prev.base_url.trim() || known.includes(prev.base_url.trim());
  let base = prev.base_url;
  if (kind === "ollama" || kind === "lmstudio") {
    if (blank) base = LOCAL[kind];
  } else if (kind === "cloud" && blank) {
    base = "";
  }
  return { ...prev, kind, base_url: base };
}

function englishOnly(cfg: Settings) {
  if (!cfg.kind || cfg.kind === "none") return true;
  if (!cfg.model.trim()) return true;
  if (cfg.kind === "cloud" && (!cfg.api_key.trim() || cfg.api_key === "")) return true;
  return false;
}

function spanId(span: Span) {
  return span.kind + ":" + span.start.toFixed(2) + ":" + span.end.toFixed(2);
}

function sameWords(a: Word[], b: Word[]) {
  if (a.length !== b.length) return false;
  return a.every(
    (w, i) => w.text === b[i].text && w.start === b[i].start && w.end === b[i].end
  );
}

function spokenLines(words: Word[]) {
  const lines: string[] = [];
  let cur: string[] = [];
  for (const w of words) {
    const text = (w.text || "").trim();
    if (!text) continue;
    cur.push(text);
    if (/[.!?]$/.test(text)) {
      lines.push(cur.join(" "));
      cur = [];
    }
  }
  if (cur.length) lines.push(cur.join(" "));
  return lines;
}

function clock(seconds: number) {
  const s = Math.max(0, seconds || 0);
  const m = Math.floor(s / 60);
  return m + ":" + (s - m * 60).toFixed(1).padStart(4, "0");
}

const LOOKS: { id: string; name: string; blurb: string; moves: boolean }[] = [
  { id: "bounce", name: "Bounce", moves: true, blurb: "The word jumps in, bigger, then settles." },
  { id: "slam", name: "Slam", moves: true, blurb: "The word starts large and lands at size." },
  { id: "rise", name: "Rise", moves: true, blurb: "A short line grows up and fades in." },
  { id: "fade", name: "Fade", moves: true, blurb: "The line fades in, then fades out." },
  { id: "shake", name: "Shake", moves: true, blurb: "The word tilts side to side, then straightens." },
  { id: "glow", name: "Glow", moves: true, blurb: "The outline flares, then settles." },
  { id: "beat", name: "Beat", moves: true, blurb: "The word pulses once while it is spoken." },
  { id: "pop", name: "Pop", moves: false, blurb: "A few words at once. The one being read changes colour, then goes back." },
  { id: "line", name: "Line", moves: false, blurb: "A longer line. The one being read changes colour, then goes back." },
  { id: "karaoke", name: "Karaoke", moves: false, blurb: "The line stays dim until each word is read." },
  { id: "word", name: "One word", moves: false, blurb: "One word at a time, in the read colour. A word you colour yourself keeps that colour." },
];

function ColorField({
  label,
  value,
  disabled,
  onCommit,
  onPreview,
}: {
  label: string;
  value: string;
  disabled?: boolean;
  onCommit: (hex: string) => void;
  onPreview: (hex: string | null) => void;
}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const dirty = draft.toLowerCase() !== (value || "").toLowerCase();
  const shown = /^#[0-9a-fA-F]{6}$/.test(draft) ? draft : "#ffffff";
  return (
    <label>
      {label}
      <div className="color-line">
        <input
          type="color"
          value={shown}
          disabled={disabled}
          aria-label={label}
          onChange={(e) => {
            setDraft(e.target.value);
            onPreview(e.target.value);
          }}
        />
        {dirty ? (
          <>
            <button
              type="button"
              className="yes"
              disabled={!!disabled}
              onClick={() => {
                onCommit(draft);
                onPreview(null);
              }}
            >
              OK
            </button>
            <button
              type="button"
              disabled={!!disabled}
              onClick={() => {
                setDraft(value);
                onPreview(null);
              }}
            >
              Cancel
            </button>
          </>
        ) : null}
      </div>
    </label>
  );
}

function Ask({
  tip,
  className,
  children,
}: {
  tip: string;
  className?: string;
  children: ReactNode;
}) {
  const Tag = className && className.split(" ").includes("check") ? "label" : "div";
  return (
    <Tag className={className ? "ask " + className : "ask"}>
      {children}
      <span className="bubble">{tip}</span>
    </Tag>
  );
}

function fetchNote(stage: string) {
  const hit = /^Downloading the ([a-z]+) speech model/.exec(stage || "");
  if (!hit) return "";
  const size = hit[1];
  const weight: Record<string, string> = {
    tiny: "about 75 MB",
    base: "about 150 MB",
    small: "about 500 MB",
    medium: "about 1.5 GB",
    large: "about 3 GB",
  };
  const how = weight[size] ? ", " + weight[size] : "";
  return (
    "Downloading the " +
    size +
    " speech model" +
    how +
    ". It is saved on this computer and used again next time. Please wait until the download finishes."
  );
}

function Meter({
  name,
  stage,
  progress,
  running,
  slim,
}: {
  name: string;
  stage: string;
  progress: number;
  running: boolean;
  slim?: boolean;
}) {
  const pct = Math.max(0, Math.min(100, progress || 0));
  const slide = running && pct < 2;
  const note = fetchNote(stage);
  return (
    <div className="meter-block">
      <div className="meter-top">
        <span className="meter-name">{name}</span>
        <span className="meter-pct">{Math.round(pct)}%</span>
      </div>
      {slim && !note ? null : (
        <div className={note ? "meter-stage wait" : "meter-stage"}>{note || stage || "Waiting"}</div>
      )}
      <div className={running ? (slim ? "meter slim running" : "meter running") : slim ? "meter slim" : "meter"}>
        <span className={slide ? "slide" : ""} style={slide ? undefined : { width: pct + "%" }} />
      </div>
    </div>
  );
}

export function App() {
  const [cfg, setCfg] = useState<Settings>(empty);
  const [files, setFiles] = useState<Item[]>([]);
  const [selected, setSelected] = useState(0);
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [dialog, setDialog] = useState<{ title: string; name: string; detail: string } | null>(null);
  const [lineOpen, setLineOpen] = useState(false);
  const [editAt, setEditAt] = useState<number | null>(null);
  const [pick, setPick] = useState<number | null>(null);
  const [wordPreview, setWordPreview] = useState<string | null>(null);
  const [preview, setPreview] = useState<{
    word_color?: string;
    spoken_color?: string;
    opener_color?: string;
  }>({});
  const previewRef = useRef(preview);
  previewRef.current = preview;
  const [names, setNames] = useState<string[]>([]);
  const [modelNote, setModelNote] = useState("");
  const [over, setOver] = useState(false);
  const [fillers, setFillers] = useState<Span[]>([]);
  const [pauses, setPauses] = useState<Span[]>([]);
  const [retakes, setRetakes] = useState<Span[]>([]);
  const [cutIds, setCutIds] = useState<Set<string>>(new Set());
  const [cutFillers, setCutFillers] = useState(false);
  const [cutPauses, setCutPauses] = useState(false);
  const [cutRetakes, setCutRetakes] = useState(false);
  const skipClick = useRef(false);
  const filesRef = useRef(files);
  const cfgRef = useRef(cfg);
  const cutRef = useRef(cutIds);
  const planStamp = useRef(0);
  const seenSpans = useRef<Record<string, Set<string>>>({});
  filesRef.current = files;
  cfgRef.current = cfg;
  cutRef.current = cutIds;

  const file = files[selected];
  const shown = files[busy ? active : selected] || file;

  useEffect(() => {
    function onFile(ev: Event) {
      const path = (ev as CustomEvent<string>).detail;
      if (path) replaceAll([path]);
    }
    window.addEventListener("capburn-file", onFile);
    return () => window.removeEventListener("capburn-file", onFile);
  }, []);

  useEffect(() => {
    getSettings()
      .then((savedCfg) => {
        setCfg(fillAddress({ ...empty, ...savedCfg }, savedCfg.kind));
        return getHealth();
      })
      .then((h) => {
        if (h && h.ffmpeg === false) {
          setDialog({
            title: "ffmpeg is missing",
            name: "",
            detail: "Captions need ffmpeg on this computer.",
          });
        }
      })
      .catch(() =>
        setDialog({
          title: "Could not start",
          name: "",
          detail: "The captions program is not running.",
        })
      );
  }, []);

  useEffect(() => {
    const words = file?.words;
    if (!words || !words.length) {
      setFillers([]);
      setPauses([]);
      setRetakes([]);
      return;
    }
    const id = ++planStamp.current;
    const handle = window.setTimeout(() => {
      planSpeech(words, cfg.pause_sec, cfg.dictionary, file?.duration || 0)
        .then((res) => {
          if (id !== planStamp.current) return;
          const nextFillers = res.fillers || [];
          const nextPauses = res.pauses || [];
          const nextRetakes = res.retakes || [];
          setFillers(nextFillers);
          setPauses(nextPauses);
          setRetakes(nextRetakes);
          const live = new Set([...nextFillers, ...nextPauses, ...nextRetakes].map(spanId));
          const path = file?.path || "";
          const seen = seenSpans.current[path] || new Set<string>();
          setCutIds((prev) => {
            const next = new Set([...prev].filter((item) => live.has(item)));
            for (const span of nextFillers) {
              const id = spanId(span);
              if (!seen.has(id) && cutFillers && !span.soft) next.add(id);
            }
            for (const span of nextPauses) {
              const id = spanId(span);
              if (!seen.has(id) && cutPauses) next.add(id);
            }
            for (const span of nextRetakes) {
              const id = spanId(span);
              if (!seen.has(id) && cutRetakes) next.add(id);
            }
            return next;
          });
          seenSpans.current[path] = live;
          if (res.words && !sameWords(words, res.words)) {
            setFiles((prev) =>
              prev.map((row, i) => (i === selected ? { ...row, words: res.words } : row))
            );
          }
        })
        .catch(() => {
          if (id === planStamp.current) setModelNote("");
        });
    }, 400);
    return () => window.clearTimeout(handle);
  }, [file?.words, file?.duration, file?.path, cfg.dictionary, cfg.pause_sec, selected, cutFillers, cutPauses, cutRetakes]);

  function patch<K extends keyof Settings>(key: K, value: Settings[K]) {
    setCfg((prev) => ({ ...prev, [key]: value }));
  }

  function peek(): Settings {
    const live = previewRef.current;
    return {
      ...cfgRef.current,
      ...(live.word_color ? { word_color: live.word_color } : {}),
      ...(live.spoken_color ? { spoken_color: live.spoken_color } : {}),
      ...(live.opener_color ? { opener_color: live.opener_color } : {}),
    };
  }

  function previewColor(key: "word_color" | "spoken_color" | "opener_color", hex: string | null) {
    setPreview((prev) => {
      const next = { ...prev };
      if (!hex) delete next[key];
      else next[key] = hex;
      return next;
    });
  }

  async function persist() {
    const next = await saveSettings(peek());
    setPreview({});
    setCfg(next);
    return next;
  }

  function colourNow(key: "word_color" | "spoken_color" | "opener_color") {
    return preview[key] || cfg[key] || "#ffffff";
  }

  function replaceAll(paths: string[]) {
    const clean = paths.map((p) => p.trim()).filter(Boolean);
    if (!clean.length) return;
    setFiles(
      clean.map((path) => ({
        path,
        progress: 0,
        stage: "Waiting",
        status: "idle",
      }))
    );
    setSelected(0);
    setActive(0);
    setCutIds(new Set());
  }

  function addPaths(paths: string[]) {
    const clean = paths.map((p) => p.trim()).filter(Boolean);
    if (!clean.length) return;
    setFiles((prev) => {
      const have = new Set(prev.map((row) => row.path));
      const extra = clean
        .filter((path) => !have.has(path))
        .map((path) => ({ path, progress: 0, stage: "Waiting", status: "idle" }));
      return extra.length ? [...prev, ...extra] : prev;
    });
  }

  function paint(index: number, fields: Partial<Item>) {
    const next = filesRef.current.map((row, i) => (i === index ? { ...row, ...fields } : row));
    filesRef.current = next;
    setFiles(next);
  }

  function askModels(next: Settings) {
    if (next.kind === "none") {
      setNames([]);
      setModelNote("");
      return;
    }
    if (next.kind === "cloud" && (!next.base_url.trim() || !next.api_key.trim())) {
      setNames([]);
      setModelNote("");
      return;
    }
    setModelNote("looking up models…");
    listModels(next.kind, next.base_url, next.api_key)
      .then((res) => {
        setNames(res.models || []);
        setModelNote(res.error || (res.models && res.models.length ? "" : "no models listed there"));
      })
      .catch(() => {
        setNames([]);
        setModelNote("could not reach that address");
      });
  }

  function choose(kind: string) {
    setNames([]);
    setModelNote("");
    setCfg((prev) => fillAddress(prev, kind));
  }

  useEffect(() => {
    if (cfg.kind !== "ollama" && cfg.kind !== "lmstudio") return;
    if (!cfg.base_url.trim()) return;
    const t = setTimeout(() => askModels(cfg), 400);
    return () => clearTimeout(t);
  }, [cfg.kind, cfg.base_url]);

  async function onSave(e: FormEvent) {
    e.preventDefault();
    try {
      await persist();
      setSaved(true);
      window.setTimeout(() => setSaved(false), 1200);
    } catch (err) {
      setDialog({
        title: "Could not save",
        name: "",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  }

  async function onPick() {
    try {
      const picked = await pickVideo();
      if (picked.path) replaceAll([picked.path]);
    } catch (err) {
      setDialog({
        title: "Could not open a video",
        name: "",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  }

  async function onAddVideos() {
    try {
      const picked = await pickVideos();
      if (picked.paths && picked.paths.length) addPaths(picked.paths);
    } catch (err) {
      setDialog({
        title: "Could not add videos",
        name: "",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  }

  async function onAddFolder() {
    try {
      const picked = await pickFolder();
      if (picked.paths && picked.paths.length) addPaths(picked.paths);
      else if (picked.folder)
        setDialog({
          title: "No videos in that folder",
          name: "",
          detail: "Looked for mp4, mov, mkv, webm, m4v, and avi.",
        });
    } catch (err) {
      setDialog({
        title: "Could not open the folder",
        name: "",
        detail: err instanceof Error ? err.message : String(err),
      });
    }
  }

  function onZoneClick() {
    if (skipClick.current) {
      skipClick.current = false;
      return;
    }
    onPick();
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    skipClick.current = true;
    setOver(false);
    const dropped = Array.from(e.dataTransfer.files || []) as (File & { path?: string })[];
    const paths = dropped.map((item) => item.path).filter((p): p is string => !!p);
    if (paths.length > 1) replaceAll(paths);
    else if (paths.length === 1) replaceAll(paths);
  }

  function toggleSpan(span: Span) {
    const id = spanId(span);
    setCutIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function markList(list: Span[], on: boolean, hardOnly: boolean) {
    setCutIds((prev) => {
      const next = new Set(prev);
      for (const span of list) {
        if (hardOnly && span.soft) continue;
        const id = spanId(span);
        if (on) next.add(id);
        else next.delete(id);
      }
      return next;
    });
  }

  async function waitJob(id: string, index: number) {
    for (;;) {
      const job = await pollJob(id);
      paint(index, {
        progress: job.progress || 0,
        stage: job.stage || "",
        status: job.status,
      });
      if (job.status === "done" || job.status === "error") return job;
      await new Promise((r) => setTimeout(r, 400));
    }
  }

  async function readIndex(index: number) {
    const item = filesRef.current[index];
    if (!item) throw new Error("no video");
    paint(index, { progress: 0, stage: "Starting", status: "running" });
    const job = await startRead(item.path);
    const done = await waitJob(job.id, index);
    if (done.status === "error") throw new Error(done.error || "Could not read speech");
    paint(index, {
      words: done.words || [],
      opener: done.opener || "",
      duration: done.duration || 0,
      width: done.width || 0,
      height: done.height || 0,
      progress: 100,
      stage: "Done",
      status: "done",
    });
    return done;
  }

  function cutsFor(index: number, edited: boolean): Span[] {
    if (!edited || index !== selected) return [];
    const all = [...fillers, ...pauses, ...retakes];
    return all.filter((span) => cutRef.current.has(spanId(span)));
  }

  async function burnIndex(index: number, edited: boolean) {
    const item = filesRef.current[index];
    if (!item) throw new Error("no video");
    const body: CaptionBody = {
      path: item.path,
      width: item.width || 0,
      height: item.height || 0,
      duration: item.duration || 0,
    };
    if (item.words && item.words.length) {
      body.words = item.words;
      body.opener = item.opener ?? "";
    }
    if (edited) {
      body.cuts = cutsFor(index, true);
      body.use_fillers = false;
      body.use_pauses = false;
      body.use_retakes = false;
    } else {
      body.use_fillers = cutFillers;
      body.use_pauses = cutPauses;
      body.use_retakes = cutRetakes;
    }
    paint(index, { progress: 0, stage: "Starting", status: "running" });
    const job = await startCaptions(body);
    const done = await waitJob(job.id, index);
    if (done.status === "error") throw new Error(done.error || "Could not add captions");
    paint(index, { progress: 100, stage: "Done", status: "done" });
    return done;
  }

  async function onRead() {
    if (!file) return;
    setBusy(true);
    setActive(selected);
    try {
      await persist();
      await readIndex(selected);
    } catch (err) {
      setDialog({
        title: "Could not read speech",
        name: file ? fileName(file.path) : "",
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setBusy(false);
    }
  }

  async function onRun() {
    if (!file) return;
    setBusy(true);
    setActive(selected);
    try {
      await persist();
      const hadWords = !!filesRef.current[selected]?.words?.length;
      if (!hadWords) await readIndex(selected);
      const done = await burnIndex(selected, hadWords);
      const where = done.out || "";
      setDialog({
        title: "Ready",
        name: fileName(where),
        detail: "Saved next to the video you opened.",
      });
    } catch (err) {
      setDialog({
        title: "Could not add captions",
        name: file ? fileName(file.path) : "",
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setBusy(false);
    }
  }

  async function onRunQueue() {
    if (!files.length) return;
    setBusy(true);
    const ready: string[] = [];
    try {
      await persist();
      for (let i = 0; i < filesRef.current.length; i++) {
        setActive(i);
        const edited = i === selected && !!filesRef.current[i]?.words?.length;
        if (!filesRef.current[i]?.words?.length) await readIndex(i);
        const done = await burnIndex(i, edited);
        if (done.out) ready.push(fileName(done.out));
      }
      setDialog({
        title: "Ready",
        name: ready.length === 1 ? ready[0] : ready.length + " videos",
        detail: "Saved next to each video you opened.",
      });
    } catch (err) {
      setDialog({
        title: "Queue stopped",
        name: ready.length ? ready.length + " finished" : "",
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setBusy(false);
    }
  }

  function editWord(index: number, text: string) {
    const current = file?.words || [];
    const words = current.map((w, i) => (i === index ? { ...w, text } : w));
    paint(selected, { words });
  }

  function setWordColor(index: number, hex: string | null) {
    const current = filesRef.current[selected]?.words || [];
    const words = current.map((w, i) => {
      if (i !== index) return w;
      if (!hex) {
        const next = { ...w };
        delete next.color;
        return next;
      }
      return { ...w, color: hex };
    });
    paint(selected, { words });
  }

  const lines = spokenLines(file?.words || []);
  const runningName = shown ? fileName(shown.path) : "";

  return (
    <main>
      <header className="head">
        <h1>capburn</h1>
        <p className="hint">
          {englishOnly(cfg) ? "Speech is read as English." : "The language follows the recording."}
        </p>
      </header>

      <div className="stage">
        <button
          type="button"
          className={over ? "drop over" : "drop"}
          disabled={busy}
          title={file ? file.path : "Drop a video here, or click and choose one."}
          onClick={onZoneClick}
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={onDrop}
        >
          <span className="name">{file ? fileName(file.path) : "Drop a video here"}</span>
          <span className="sub">{file ? "Drop another to replace it" : "or click to open one"}</span>
        </button>

        <div className="trio">
          <label>
            Style
            <select value={LOOKS.some((look) => look.id === cfg.style) ? cfg.style : "pop"} onChange={(e) => patch("style", e.target.value)}>
              <optgroup label="Moves">
                {LOOKS.filter((look) => look.moves).map((look) => (
                  <option key={look.id} value={look.id}>
                    {look.name}
                  </option>
                ))}
              </optgroup>
              <optgroup label="Highlight">
                {LOOKS.filter((look) => !look.moves).map((look) => (
                  <option key={look.id} value={look.id}>
                    {look.name}
                  </option>
                ))}
              </optgroup>
            </select>
          </label>
          <label>
            Preset
            <select
              value={cfg.preset || "original"}
              onChange={(e) => {
                const preset = e.target.value;
                setCfg((prev) => {
                  const next = { ...prev, preset };
                  if (preset === "youtube" || preset === "tiktok" || preset === "reels" || preset === "shorts") {
                    next.word_place = "bottom";
                  }
                  return next;
                });
              }}
            >
              <option value="original">Original frame</option>
              <option value="tiktok">TikTok</option>
              <option value="reels">Reels</option>
              <option value="shorts">Shorts</option>
              <option value="youtube">YouTube</option>
            </select>
          </label>
          <label title="Where the words sit in the frame.">
            Place
            <select value={cfg.word_place} onChange={(e) => patch("word_place", e.target.value)}>
              <option value="top-left">top left</option>
              <option value="top">top</option>
              <option value="top-right">top right</option>
              <option value="left">left</option>
              <option value="middle">middle</option>
              <option value="right">right</option>
              <option value="bottom-left">bottom left</option>
              <option value="bottom">bottom</option>
              <option value="bottom-right">bottom right</option>
            </select>
          </label>
        </div>

        <div className="colours">
          <ColorField
            label="Words"
            value={cfg.word_color}
            onCommit={(hex) => patch("word_color", hex)}
            onPreview={(hex) => previewColor("word_color", hex)}
          />
          <ColorField
            label="While read"
            value={cfg.spoken_color || "#ffffff"}
            onCommit={(hex) => patch("spoken_color", hex)}
            onPreview={(hex) => previewColor("spoken_color", hex)}
          />
          <ColorField
            label="Top line"
            value={cfg.opener_color}
            onCommit={(hex) => patch("opener_color", hex)}
            onPreview={(hex) => previewColor("opener_color", hex)}
          />
        </div>
        <p className="sample-line">
          <span style={{ color: colourNow("word_color") }}>Power</span>
          <span style={{ color: colourNow("spoken_color") }}>is</span>
          <span style={{ color: colourNow("word_color") }}>out</span>
          <span style={{ color: colourNow("opener_color") }}>Top line</span>
        </p>
        <p className="aside">
          Words sit in the first colour, turn the middle colour while they are read, then go back. The top line uses the last colour.
        </p>

        <div className="toprow">
          <label className="check" title="The line at the top of the picture. It does not change the words.">
            <input
              type="checkbox"
              checked={cfg.show_opener}
              onChange={(e) => patch("show_opener", e.target.checked)}
            />
            Top line
          </label>
          <input
            type="number"
            min={0}
            step={0.1}
            title="How many seconds the top line stays up."
            aria-label="Top line seconds"
            value={cfg.opener_sec}
            onChange={(e) => {
              const n = Number(e.target.value);
              patch("opener_sec", Number.isFinite(n) && n >= 0 ? n : 0);
            }}
          />
          <input
            className="opener"
            value={file?.opener || ""}
            placeholder={file?.words?.length ? "Type the top line" : "Read the video first"}
            disabled={!file?.words?.length}
            title="This is the line at the top. Type in it."
            onChange={(e) => paint(selected, { opener: e.target.value })}
          />
          <button
            type="button"
            className="quiet"
            disabled={!file?.words?.length}
            onClick={() => setLineOpen((open) => !open)}
          >
            {lineOpen ? "Close" : "Pick"}
          </button>
        </div>
        {lineOpen && file?.words?.length ? (
          <div className="line-list">
            {lines.length ? (
              lines.map((line) => (
                <button
                  type="button"
                  key={line}
                  title={line}
                  onClick={() => {
                    paint(selected, { opener: line });
                    setLineOpen(false);
                  }}
                >
                  {line}
                </button>
              ))
            ) : (
              <p className="aside">No full line yet. Type one in the box.</p>
            )}
          </div>
        ) : null}

        <div className="script" aria-label="Words">
          {file?.words && file.words.length ? (
            file.words.map((w, i) => {
              const marked = fillers.some(
                (span) => span.kind !== "pause" && i >= (span.i ?? -1) && i <= (span.j ?? -1)
              );
              const mid = ((w.start || 0) + (w.end || 0)) / 2;
              const cut = [...fillers, ...pauses, ...retakes].some(
                (span) => cutIds.has(spanId(span)) && mid >= span.start && mid <= span.end
              );
              const fill =
                pick === i && wordPreview ? wordPreview : w.color || colourNow("word_color");
              if (editAt === i) {
                return (
                  <input
                    key={file.path + ":" + i}
                    className="word-edit"
                    autoFocus
                    value={w.text}
                    onChange={(e) => editWord(i, e.target.value)}
                    onBlur={() => setEditAt(null)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") setEditAt(null);
                    }}
                  />
                );
              }
              const cls = ["w", marked ? "mark" : "", cut ? "cut" : "", pick === i ? "on" : ""]
                .filter(Boolean)
                .join(" ");
              return (
                <button
                  type="button"
                  key={file.path + ":" + i}
                  className={cls}
                  title={clock(w.start) + (w.color ? " · own colour" : "")}
                  style={{ color: fill }}
                  onClick={() => {
                    setPick(i);
                    setWordPreview(null);
                  }}
                  onDoubleClick={() => setEditAt(i)}
                >
                  {w.text}
                </button>
              );
            })
          ) : (
            <p className="empty">Read the video. The words land here, and you can fix them before they are burned in.</p>
          )}
        </div>
        {pick != null && file?.words && file.words[pick] ? (
          <div className="this-word">
            <ColorField
              label={"This word, " + file.words[pick].text}
              value={file.words[pick].color || colourNow("word_color")}
              onCommit={(hex) => {
                setWordColor(pick, hex);
                setWordPreview(null);
              }}
              onPreview={setWordPreview}
            />
            <button type="button" className="quiet" onClick={() => setWordColor(pick, null)}>
              Same as the other words
            </button>
          </div>
        ) : file?.words?.length ? (
          <p className="aside">Click one word to give it a colour of its own. Double-click to fix the spelling. Other copies of that word stay as they are.</p>
        ) : null}
      </div>

      <div className="dock">
        {shown ? (
          <Meter
            name={runningName}
            stage={shown.stage}
            progress={shown.progress}
            running={busy && shown.status === "running"}
          />
        ) : null}
        <div className="actions">
          <button type="button" disabled={busy || !file} title="Fill the words. The video is not changed yet." onClick={onRead}>
            Read speech
          </button>
          <button type="button" className="go" disabled={busy || !file} title="Burn the captions onto a new file next to the video." onClick={onRun}>
            {busy ? "Working…" : "Add captions"}
          </button>
        </div>
      </div>

        <details className="more">
        <summary title="Fillers, pauses, repeated takes, names, loudness, subtitle files, and a queue.">More options</summary>
        <Ask className="check" tip="Cuts um and uh when the box stays ticked. like and you know are listed, not cut, until you tick them.">
          <input
            type="checkbox"
            checked={cutFillers}
            onChange={(e) => {
              setCutFillers(e.target.checked);
              markList(fillers, e.target.checked, true);
            }}
          />
          Cut um / uh
        </Ask>
        <p className="aside">like and you know stay until you tick them.</p>
        <div className="spans">
          {fillers.map((span) => (
            <label key={spanId(span)}>
              <input
                type="checkbox"
                checked={cutIds.has(spanId(span))}
                onChange={() => toggleSpan(span)}
              />
              <span className="when">{clock(span.start)}</span>
              <span>
                {span.text}
                {span.soft ? " · check" : ""}
                <span className="around"> {span.around}</span>
              </span>
            </label>
          ))}
        </div>
        <Ask tip="Gaps at least this long can be cut. Nothing is removed until Cut those pauses is on.">
          Cut pauses longer than {Number(cfg.pause_sec || 0.6).toFixed(1)} s
          <input
            type="range"
            min={0.3}
            max={2}
            step={0.1}
            value={cfg.pause_sec || 0.6}
            onChange={(e) => patch("pause_sec", Number(e.target.value))}
          />
        </Ask>
        <Ask className="check" tip="Removes the pauses that stay ticked.">
          <input
            type="checkbox"
            checked={cutPauses}
            onChange={(e) => {
              setCutPauses(e.target.checked);
              markList(pauses, e.target.checked, false);
            }}
          />
          Cut those pauses
        </Ask>
        <div className="spans">
          {pauses.map((span) => (
            <label key={spanId(span)}>
              <input
                type="checkbox"
                checked={cutIds.has(spanId(span))}
                onChange={() => toggleSpan(span)}
              />
              <span className="when">{clock(span.start)}</span>
              <span>
                {(span.end - span.start).toFixed(1)} s<span className="around"> {span.around}</span>
              </span>
            </label>
          ))}
        </div>
        <Ask className="check" tip="Marks a line you said twice. The earlier take is not deleted unless the box stays ticked.">
          <input
            type="checkbox"
            checked={cutRetakes}
            onChange={(e) => {
              setCutRetakes(e.target.checked);
              markList(retakes, e.target.checked, false);
            }}
          />
          Mark repeated takes
        </Ask>
        <p className="aside">Nothing is cut until you leave the box ticked.</p>
        <div className="spans">
          {retakes.map((span) => (
            <label key={spanId(span)}>
              <input
                type="checkbox"
                checked={cutIds.has(spanId(span))}
                onChange={() => toggleSpan(span)}
              />
              <span className="when">{clock(span.start)}</span>
              <span>{span.text}</span>
            </label>
          ))}
        </div>
        <Ask tip="One pair a line. Left is what was heard, right is what should be written. An empty right side drops the word.">
          Dictionary, one heard=shown pair a line
          <textarea
            value={cfg.dictionary}
            placeholder={"NBC=N.B.C."}
            onChange={(e) => patch("dictionary", e.target.value)}
          />
        </Ask>
        <Ask className="check" tip="Makes quiet and loud parts closer. The picture is encoded again.">
          <input
            type="checkbox"
            checked={!!cfg.loudness}
            onChange={(e) => patch("loudness", e.target.checked)}
          />
          Even out the loudness
        </Ask>
        <Ask className="check" tip="Writes srt, vtt and ass next to the finished video.">
          <input
            type="checkbox"
            checked={!!cfg.save_subs}
            onChange={(e) => patch("save_subs", e.target.checked)}
          />
          Also save srt, vtt, and ass
        </Ask>
        <div className="queue">
          <div className="actions">
            <button type="button" disabled={busy} title="Add more videos to the list." onClick={onAddVideos}>
              Add videos
            </button>
            <button type="button" disabled={busy} title="Add every video in one folder." onClick={onAddFolder}>
              Add a folder
            </button>
            {files.length > 1 ? (
              <button type="button" disabled={busy} title="Read and burn each video in the list." onClick={onRunQueue}>
                Run the queue
              </button>
            ) : null}
          </div>
          {files.map((row, i) => (
            <div
              key={row.path}
              className={i === selected ? "qrow on" : "qrow"}
              onClick={() => setSelected(i)}
            >
              <Meter
                slim
                name={fileName(row.path)}
                stage={row.stage}
                progress={row.progress}
                running={busy && active === i && row.status === "running"}
              />
            </div>
          ))}
        </div>
      <form onSubmit={onSave}>
        <label title="With a model connected, it writes the top line. With none, a spoken sentence is used and you can still edit it.">
          Top line model
          <select value={cfg.kind} onChange={(e) => choose(e.target.value)}>
            <option value="none">No model</option>
            <option value="ollama">Ollama on this computer</option>
            <option value="lmstudio">LM Studio on this computer</option>
            <option value="cloud">A web service</option>
          </select>
        </label>
        {cfg.kind === "none" ? (
          <p className="aside">
            Words still show when they are spoken. The top line is the first sentence that asks
            something or has a number. You can rewrite it after the video is read.
          </p>
        ) : null}
        {cfg.kind !== "none" ? (
          <label title="Where that program is listening. Change it only if yours is on another port.">
            model address
            <input
              value={cfg.base_url}
              onChange={(e) => patch("base_url", e.target.value)}
              onBlur={(e) => askModels({ ...cfg, base_url: e.target.value })}
              placeholder={cfg.kind === "cloud" ? "https://api.example.com/v1" : ""}
            />
          </label>
        ) : null}
        {cfg.kind === "ollama" ? (
          <p className="aside">Ollama listens here. Change it only if yours is on another port.</p>
        ) : null}
        {cfg.kind === "lmstudio" ? (
          <p className="aside">Start the local server in LM Studio. This is the address it prints.</p>
        ) : null}
        {cfg.kind === "cloud" ? (
          <p className="aside">The chat address from that service. It usually ends with /v1.</p>
        ) : null}
        {cfg.kind === "cloud" ? (
          <label title="The key from that service. It stays on this computer.">
            key
            <input
              type="password"
              value={cfg.api_key === "set" ? "" : cfg.api_key}
              onChange={(e) => patch("api_key", e.target.value)}
              onBlur={() => askModels({ ...cfg, api_key: cfg.api_key })}
              placeholder={cfg.api_key === "set" ? "already saved, leave blank to keep it" : "paste the key"}
            />
          </label>
        ) : null}
        {cfg.kind !== "none" ? (
          <label title="Which model writes the top line. The words themselves still come from the recording.">
            model
            {names.length > 0 ? (
              <select value={cfg.model} onChange={(e) => patch("model", e.target.value)}>
                <option value="">choose one</option>
                {(cfg.model && !names.includes(cfg.model) ? [cfg.model, ...names] : names).map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={cfg.model}
                onChange={(e) => patch("model", e.target.value)}
                placeholder={cfg.kind === "cloud" ? "the model id they gave you" : "for example qwen2.5:0.5b"}
              />
            )}
          </label>
        ) : null}
        {cfg.kind !== "none" && modelNote ? <p className="aside">{modelNote}</p> : null}
        <label title="Smaller is faster. Larger hears more of a noisy recording. small is already on this computer.">
          Whisper size
          <select
            value={SIZES.includes(cfg.whisper_model) ? cfg.whisper_model : "small"}
            onChange={(e) => patch("whisper_model", e.target.value)}
          >
            <option value="tiny">tiny — fastest</option>
            <option value="base">base</option>
            <option value="small">small</option>
            <option value="medium">medium</option>
            <option value="large">large — most accurate</option>
          </select>
        </label>
        <button type="submit">{saved ? "Saved" : "Save"}</button>
      </form>
      </details>
      {dialog ? (
        <div className="shade" onClick={() => setDialog(null)}>
          <div className="popup" role="dialog" onClick={(e) => e.stopPropagation()}>
            <h2>{dialog.title}</h2>
            {dialog.name ? <p className="name">{dialog.name}</p> : null}
            {dialog.detail ? <p>{dialog.detail}</p> : null}
            <button type="button" onClick={() => setDialog(null)}>
              OK
            </button>
          </div>
        </div>
      ) : null}
    </main>
  );
}
