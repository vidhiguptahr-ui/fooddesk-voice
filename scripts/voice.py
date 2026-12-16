"""Food Desk voiceover (owner 16 Dec): Kokoro 'af_heart' (soft female) first, OmniVoice 'female, indian accent, moderate pitch' as backup.
make_voice(text, wav) -> (seconds, [{"w": word, "s": start, "e": end}]) or None. Word times come from Kokoro; for OmniVoice they are spread by length."""
import re, subprocess

def normalize(t):
    t = re.sub(r"₹\s?([\d,]+(?:\.\d+)?)\s*(crore|lakh|lakhs)?", lambda m: m.group(1) + (" " + m.group(2) if m.group(2) else "") + " rupees", t)
    t = t.replace("%", " percent").replace("&", " and ").replace("/kg", " a kilo").replace("/quintal", " a quintal")
    t = re.sub(r"[^\w\s.,!?'’\-:;₹%()]", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def _dur(wav):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav], capture_output=True, text=True).stdout.strip() or 0)

def _spread(text, dur):
    words = text.split(); total = sum(len(w) + 1 for w in words) or 1; t = 0.0; out = []
    for w in words:
        d = dur * (len(w) + 1) / total; out.append({"w": w, "s": round(t, 2), "e": round(t + d, 2)}); t += d
    return out

def kokoro(text, wav):
    from kokoro import KPipeline
    import numpy as np, soundfile as sf
    p = KPipeline(lang_code="a")
    chunks, words, off = [], [], 0.0
    for r in p(text, voice="af_heart", speed=0.92):
        a = r.audio.detach().cpu().numpy() if hasattr(r.audio, "detach") else np.asarray(r.audio)
        for tk in (getattr(r, "tokens", None) or []):
            if getattr(tk, "start_ts", None) is not None and getattr(tk, "end_ts", None) is not None and re.search(r"\w", tk.text):
                words.append({"w": tk.text, "s": round(off + tk.start_ts, 2), "e": round(off + tk.end_ts, 2)})
        chunks.append(a); off += len(a) / 24000
    sf.write(wav, np.concatenate(chunks), 24000)
    d = _dur(wav)
    return d, (words if len(words) >= max(3, len(text.split()) // 2) else _spread(text, d))

def omnivoice(text, wav):
    import torch, numpy as np, soundfile as sf
    from omnivoice.models.omnivoice import OmniVoice
    torch.set_num_threads(4)
    m = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cpu", dtype=torch.float32)
    a = m.generate(text=text, language="English", instruct="female, indian accent, moderate pitch", num_step=16, speed=0.95)[0]
    a = a.detach().cpu().numpy() if hasattr(a, "detach") else np.asarray(a)
    sf.write(wav, a.squeeze(), m.sampling_rate)
    d = _dur(wav)
    return d, _spread(text, d)

def align(orig, timed, dur):
    """Captions use the WRITTEN words (₹430, not 'rupees'), timed from the spoken ones by position in the text."""
    words = orig.split()
    if not timed: return _spread(orig, dur)
    tot = sum(len(t["w"]) for t in timed) or 1; marks, pos = [], 0
    for t in timed: marks.append((pos / tot, (pos + len(t["w"])) / tot, t["s"], t["e"])); pos += len(t["w"])
    def at(f):
        for a, b, s, e in marks:
            if f <= b: return s + (e - s) * (max(0.0, f - a) / max(1e-6, b - a))
        return marks[-1][3]
    otot = sum(len(w) for w in words) or 1; out, pos = [], 0
    for w in words:
        out.append({"w": w, "s": round(at(pos / otot), 2), "e": round(at((pos + len(w)) / otot), 2)}); pos += len(w)
    return out

def make_voice(text, wav):
    orig = re.sub(r"\s+", " ", text).strip()
    text = normalize(text)
    if not text: return None
    for name, fn in (("kokoro", kokoro), ("omnivoice", omnivoice)):
        try:
            d, words = fn(text, wav)
            if d > 1:
                words = align(orig, [w for w in words if re.search(r"\w", w["w"])] if name == "kokoro" else [], d)
                print("voice:", name, round(d, 1), "s,", len(words), "words"); return d, words
        except Exception as e:
            print("voice", name, "failed:", str(e)[:200])
    return None
