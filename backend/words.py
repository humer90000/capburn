import difflib
import re


def join_words(words):
    parts = []
    for w in words:
        t = (w.get("text") or "").strip()
        if t:
            parts.append(t)
    return " ".join(parts)


def sentences(text):
    text = (text or "").strip()
    if not text:
        return []
    chunks = re.split(r"(?<=[.!?])\s+", text)
    return [c.strip() for c in chunks if c.strip()]


def pick_opener(words):
    # first pass took the first 8 words, a long line looked cut off
    # opener = " ".join(join_words(words).split()[:8])
    lines = sentences(join_words(words))
    if not lines:
        return ""
    for line in lines:
        if "?" in line or any(ch.isdigit() for ch in line):
            return line
    return lines[0]


def keep_if_spoken(suggestion, transcript):
    if not suggestion or not transcript:
        return ""
    line = suggestion.strip().strip('"').strip("«»")
    # the model likes to add a period the speech did not have
    # line = line.rstrip(".")
    if not line:
        return ""
    if line.lower() in transcript.lower():
        return line
    return ""


# one-word hesitations. "like" and "you know" are only sometimes junk, so they stay soft.
HARD_FILLERS = {
    "um",
    "uh",
    "uhh",
    "umm",
    "erm",
    "er",
    "ah",
    "hmm",
    "hm",
    "mmm",
}
SOFT_PHRASES = (
    ("like",),
    ("you", "know"),
    ("i", "mean"),
    ("sort", "of"),
    ("kind", "of"),
)
RESTARTS = (
    "let me start",
    "start again",
    "start over",
    "try again",
    "try that again",
    "scratch that",
    "i'll start",
    "let me try",
    "wait wait",
    "sorry sorry",
    "hold on",
    "one more time",
)


def _stored_colour(raw):
    s = str(raw or "").strip().lower()
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3 and all(c in "0123456789abcdef" for c in s):
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6 or any(c not in "0123456789abcdef" for c in s):
        return ""
    return "#" + s


def as_words(words):
    out = []
    for w in words or []:
        if not isinstance(w, dict):
            continue
        text = str(w.get("text") or "").strip()
        if not text:
            continue
        try:
            start = float(w.get("start") or 0)
        except (TypeError, ValueError):
            start = 0.0
        try:
            end = float(w.get("end") or 0)
        except (TypeError, ValueError):
            end = start
        if end < start:
            end = start
        if start < 0:
            start = 0.0
        item = {"text": text, "start": start, "end": end}
        colour = _stored_colour(w.get("color") or w.get("colour"))
        if colour:
            item["color"] = colour
        out.append(item)
    return out


def bare(text):
    return re.sub(r"[^a-z0-9']+", "", (text or "").lower())


def parse_dictionary(text):
    pairs = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        src, dst = line.split("=", 1)
        src = " ".join(src.split())
        dst = " ".join(dst.split())
        if src:
            pairs.append((src, dst))
    pairs.sort(key=lambda pair: -len(pair[0].split()))
    return pairs


def dictionary_prompt(text):
    bits = []
    for src, dst in parse_dictionary(text):
        bits.append(dst or src)
    hint = ", ".join(bits)
    return hint[:800] if hint else None


def apply_dictionary(words, text):
    pairs = parse_dictionary(text)
    words = as_words(words)
    if not pairs:
        return words
    out = []
    i = 0
    while i < len(words):
        matched = None
        for src, dst in pairs:
            parts = src.split()
            n = len(parts)
            if i + n > len(words):
                continue
            got = [bare(words[i + k]["text"]) for k in range(n)]
            want = [bare(p) for p in parts]
            if got == want and all(want):
                matched = (n, dst)
                break
        if not matched:
            out.append(dict(words[i]))
            i += 1
            continue
        n, dst = matched
        if dst:
            start = words[i]["start"]
            end = words[i + n - 1]["end"]
            bits = dst.split()
            span = max(end - start, 0.01)
            step = span / len(bits)
            for b, bit in enumerate(bits):
                row = {
                    "text": bit,
                    "start": start + b * step,
                    "end": start + (b + 1) * step,
                }
                if b == 0 and words[i].get("color"):
                    row["color"] = words[i]["color"]
                out.append(row)
        i += n
    return out


def _span(words, i, j, kind, soft):
    chunk = words[i : j + 1]
    a = max(0, i - 3)
    b = min(len(words), j + 4)
    return {
        "start": chunk[0]["start"],
        "end": chunk[-1]["end"],
        "text": " ".join(w["text"] for w in chunk),
        "around": " ".join(w["text"] for w in words[a:b]),
        "kind": kind,
        "soft": soft,
        "i": i,
        "j": j,
    }


def filler_spans(words):
    words = as_words(words)
    phrases = [((token,), False) for token in HARD_FILLERS]
    phrases.extend((phrase, True) for phrase in SOFT_PHRASES)
    phrases.sort(key=lambda item: -len(item[0]))
    found = []
    i = 0
    n = len(words)
    while i < n:
        hit = None
        soft = False
        for phrase, is_soft in phrases:
            L = len(phrase)
            if i + L > n:
                continue
            got = tuple(bare(words[i + k]["text"]) for k in range(L))
            if got == phrase and all(got):
                hit = L
                soft = is_soft
                break
        if hit:
            found.append(_span(words, i, i + hit - 1, "filler", soft))
            i += hit
            continue
        token = bare(words[i]["text"])
        if (
            token
            and token not in HARD_FILLERS
            and i + 1 < n
            and token == bare(words[i + 1]["text"])
        ):
            found.append(_span(words, i, i, "filler", True))
        i += 1
    return found


def pause_spans(words, gap=0.6, duration=0):
    words = as_words(words)
    try:
        gap = float(gap)
    except (TypeError, ValueError):
        gap = 0.6
    if gap < 0.2:
        gap = 0.2
    try:
        duration = float(duration or 0)
    except (TypeError, ValueError):
        duration = 0
    found = []
    if words and words[0]["start"] >= gap:
        found.append(
            {
                "start": 0.0,
                "end": words[0]["start"],
                "text": "pause",
                "around": words[0]["text"],
                "kind": "pause",
                "soft": False,
                "i": 0,
                "j": 0,
            }
        )
    for a, b in zip(words, words[1:]):
        hole = b["start"] - a["end"]
        if hole >= gap:
            found.append(
                {
                    "start": a["end"],
                    "end": b["start"],
                    "text": "pause",
                    "around": a["text"] + " … " + b["text"],
                    "kind": "pause",
                    "soft": False,
                    "i": 0,
                    "j": 0,
                }
            )
    if words and duration and duration - words[-1]["end"] >= gap:
        found.append(
            {
                "start": words[-1]["end"],
                "end": duration,
                "text": "pause",
                "around": words[-1]["text"],
                "kind": "pause",
                "soft": False,
                "i": 0,
                "j": 0,
            }
        )
    return found


def _groups(words):
    groups = []
    cur = []
    for w in words:
        if cur:
            if float(w["start"]) - float(cur[-1]["end"]) > 1.1:
                groups.append(cur)
                cur = []
        cur.append(w)
        if re.search(r"[.!?]$", (w.get("text") or "").strip()):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def _sentence(group):
    return " ".join(bare(w["text"]) for w in group if bare(w["text"]))


def retake_spans(words):
    words = as_words(words)
    groups = _groups(words)
    found = []
    seen = set()
    at = 0
    packed = []
    for group in groups:
        start_i = at
        at += len(group)
        packed.append((start_i, group))
    for n, (start_i, group) in enumerate(packed):
        said = " ".join(w["text"] for w in group)
        low = said.lower()
        if any(cue in low for cue in RESTARTS):
            found.append(_span(words, start_i, start_i + len(group) - 1, "retake", False))
            seen.add(n)
            continue
        if n + 1 >= len(packed) or n in seen:
            continue
        nxt = packed[n + 1][1]
        a = _sentence(group)
        b = _sentence(nxt)
        if len(a.split()) < 4 or len(b.split()) < 4:
            continue
        if difflib.SequenceMatcher(None, a, b).ratio() < 0.8:
            continue
        found.append(_span(words, start_i, start_i + len(group) - 1, "retake", False))
        seen.add(n)
    return found


def review(words, pause_sec=0.6, duration=0, dictionary=""):
    words = apply_dictionary(words, dictionary)
    return {
        "words": words,
        "fillers": filler_spans(words),
        "pauses": pause_spans(words, pause_sec, duration),
        "retakes": retake_spans(words),
    }


def widen_cuts(cuts, words, duration):
    words = as_words(words)
    try:
        duration = float(duration or 0)
    except (TypeError, ValueError):
        duration = 0
    if not duration and words:
        duration = words[-1]["end"]
    out = []
    for c in cuts or []:
        try:
            a = float(c.get("start") or 0)
            b = float(c.get("end") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if b < a:
            a, b = b, a
        kind = ""
        if isinstance(c, dict):
            kind = c.get("kind") or ""
        if kind != "pause" and words:
            prev_end = 0.0
            next_start = duration if duration else b
            for w in words:
                if w["end"] <= a + 0.02:
                    prev_end = max(prev_end, w["end"])
                elif w["start"] >= b - 0.02:
                    next_start = w["start"]
                    break
            a = max(prev_end, a - 0.04)
            b = min(next_start, b + 0.04)
        if duration:
            a = min(max(0.0, a), duration)
            b = min(max(0.0, b), duration)
        if b - a >= 0.02:
            out.append({"start": a, "end": b})
    return out


def keep_ranges(duration, cuts):
    try:
        duration = float(duration or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration < 0:
        duration = 0
    spans = []
    for c in cuts or []:
        a = float(c["start"])
        b = float(c["end"])
        if b > a:
            spans.append((a, b))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + 0.01:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    if duration <= 0:
        if not merged:
            return []
        duration = merged[-1][1]
    keeps = []
    pos = 0.0
    for a, b in merged:
        if a > pos + 0.02:
            keeps.append({"start": pos, "end": a})
        pos = max(pos, b)
    if duration > pos + 0.02:
        keeps.append({"start": pos, "end": duration})
    return keeps


def _map_time(t, keeps):
    acc = 0.0
    for seg in keeps:
        if t < seg["start"]:
            return acc
        if t <= seg["end"]:
            return acc + (t - seg["start"])
        acc += seg["end"] - seg["start"]
    return acc


def shift_words(words, keeps):
    words = as_words(words)
    if not keeps:
        return words
    out = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        home = None
        for seg in keeps:
            if seg["start"] <= mid <= seg["end"]:
                home = seg
                break
        if home is None:
            continue
        start = max(w["start"], home["start"])
        end = min(w["end"], home["end"])
        if end < start:
            end = start
        row = {
            "text": w["text"],
            "start": _map_time(start, keeps),
            "end": _map_time(end, keeps),
        }
        if w.get("color"):
            row["color"] = w["color"]
        out.append(row)
    return out


def phrase_groups(words, limit):
    words = as_words(words)
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 3
    if limit < 1:
        limit = 1
    groups = []
    cur = []
    for w in words:
        cur.append(w)
        tail = (w["text"] or "").rstrip()
        if len(cur) >= limit or (tail and tail[-1] in ".!?"):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups
