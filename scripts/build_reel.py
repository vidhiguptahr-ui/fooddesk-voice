#!/usr/bin/env python3
"""Build one Food Desk Reel (1080x1920, ~14 s) from the inputs the Apps Script bot sends.

Env: ID, CARD (9:16 story card URL), ENDC (end card URL), ART (AI art URL, optional),
VIDEO (stock clip URL, optional), STYLE ("motion|#accent|mood"), LINES ("kicker||headline||beat1||beat2"),
SEED (number). Writes reels/<ID>.mp4.

Every Reel is different: the seed picks the camera move, the transitions, the text timing and the music
(key, chords, tempo). Music is synthesised here, so there is no licence to worry about.
"""
import os, re, sys, random, subprocess, textwrap, urllib.request, pathlib, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

W, H, FPS = 1080, 1920, 30
work = pathlib.Path("work"); work.mkdir(exist_ok=True)
pathlib.Path("reels").mkdir(exist_ok=True)

ID = os.environ["ID"]
seed = int(os.environ.get("SEED") or "1") or 1
rnd = random.Random(seed)
style, accent, mood = (os.environ.get("STYLE", "motion|#D4FF3F|calm").split("|") + ["", "", ""])[:3]
style = style or "motion"
accent = accent if accent.startswith("#") and len(accent) == 7 else "#D4FF3F"
mood = (mood or "calm").lower()
parts = [p.strip() for p in os.environ.get("LINES", "").split("||")]
kicker = parts[0] if parts else ""
headline = parts[1] if len(parts) > 1 else ""
beats = [b for b in parts[2:5] if b]


def get(url, name):
    if not url:
        return None
    dst = work / name
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 fooddesk-reels"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
        f.write(r.read())
    return str(dst) if dst.stat().st_size > 1000 else None


def font(url, name, fallback):
    try:
        p = get(url, name)
        if p:
            return p
    except Exception as e:
        print("font fallback", name, e)
    return fallback


card = get(os.environ["CARD"], "card.jpg")
endc = get(os.environ["ENDC"], "end.jpg")
art = video = None
try:
    art = get(os.environ.get("ART", ""), "art.jpg")
except Exception as e:
    print("art skipped", e)
try:
    video = get(os.environ.get("VIDEO", ""), "clip.mp4") if style == "stock" else None
except Exception as e:
    print("video skipped", e)
if style == "stock" and not video:
    style = "motion"
if style == "motion" and not art:
    style = "card"  # nothing to animate: card-only Reel, still with music

GF = "https://github.com/google/fonts/raw/main/ofl/"
DV = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
display_choices = [("anton/Anton-Regular.ttf", 0.50), ("bebasneue/BebasNeue-Regular.ttf", 0.42),
                   ("archivoblack/ArchivoBlack-Regular.ttf", 0.62), ("dmserifdisplay/DMSerifDisplay-Regular.ttf", 0.55),
                   ("alfaslabone/AlfaSlabOne-Regular.ttf", 0.62)]
dfile, dwidth = rnd.choice(display_choices)
f_display = font(GF + dfile, "display.ttf", DV)
if f_display == DV:
    dwidth = 0.62
f_body = font(GF + "archivoblack/ArchivoBlack-Regular.ttf", "body.ttf", DV)


def wrap(text, size, width_factor, max_w=W - 160):
    chars = max(8, int(max_w / (size * width_factor)))
    return "\n".join(textwrap.wrap(text, chars)[:5])


def tfile(name, text):
    p = work / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def alpha(s, e, fin=0.35, fout=0.3):
    return f"if(lt(t,{s:.2f}),0,if(lt(t,{s+fin:.2f}),(t-{s:.2f})/{fin},if(lt(t,{e-fout:.2f}),1,if(lt(t,{e:.2f}),({e:.2f}-t)/{fout},0))))"


def dt_lines(tag, text, size, wf, xexpr, ytop, a):
    # one drawtext per line: a newline inside drawtext shows as a box with some fonts
    out = ""
    for j, line in enumerate(wrap(text, size, wf).split("\n")):
        out += (f",drawtext=fontfile='{esc(f_display)}':expansion=none:textfile='{esc(tfile(f'{tag}{j}.txt', line))}':"
                f"fontsize={size}:fontcolor=white:shadowcolor=black@0.6:shadowx=3:shadowy=3:"
                f"x={xexpr}:y={ytop}+{j * int(size * 1.15)}:alpha='{a}'")
    return out


def esc(p):
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


ACC = "0x" + accent[1:]

# ── Voiceover + synced captions (owner 16 Dec). VOICE = the script to read; TOPIC = badge text. Without VOICE the Reel is built as before. ──
VOICE_TEXT = (os.environ.get("VOICE") or "").strip()
TOPIC = (os.environ.get("TOPIC") or "").strip() or " ".join(headline.split()[:3])
voice = None
if VOICE_TEXT and style != "card":
    try:
        import voice as vmod
        voice = vmod.make_voice(VOICE_TEXT, str(work / "voice.wav"))
    except Exception as e:
        print("voice skipped:", e)
VS = 0.4  # voice starts here


def caption_pngs(words):
    """Groups words into short lines (max 4 words or a sentence end) and draws each as a PNG: white, black outline, the key word yellow."""
    from PIL import Image, ImageDraw, ImageFont
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 4 or re.search(r"[.!?,;:]$", w["w"]):
            groups.append(cur); cur = []
    if cur: groups.append(cur)
    STOP = {"about", "after", "their", "there", "these", "those", "which", "while", "would", "could", "should", "where", "being"}
    out = []
    for gi, g in enumerate(groups):
        toks = [x["w"] for x in g]
        key = next((i for i, t in enumerate(toks) if re.search(r"\d|rupee|percent", t, re.I)), None)
        if key is None:
            cand = [(len(re.sub(r"\W", "", t)), i) for i, t in enumerate(toks) if re.sub(r"\W", "", t).lower() not in STOP]
            key = max(cand)[1] if cand and max(cand)[0] >= 5 else None
        size = 78
        RUPEE_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"  # the display fonts may not have ₹
        def segs(t):
            return [(p, p == "₹") for p in re.split(r"(₹)", t) if p]
        while True:
            font = ImageFont.truetype(f_body, size)
            rfont = ImageFont.truetype(RUPEE_FONT, size) if os.path.exists(RUPEE_FONT) else font
            widths = [sum((rfont if r else font).getlength(p) for p, r in segs(t)) + font.getlength(" ") for t in toks]
            if sum(widths) < W - 140 or size <= 50: break
            size -= 4
        img = Image.new("RGBA", (W, int(size * 1.6)), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        x = (W - sum(widths)) / 2
        for i, t in enumerate(toks):
            col = (255, 212, 0, 255) if i == key else (255, 255, 255, 255); xx = x
            for p, r in segs(t):
                f_ = rfont if r else font
                d.text((xx, size * 0.2), p, font=f_, fill=col, stroke_width=6, stroke_fill=(0, 0, 0, 230)); xx += f_.getlength(p)
            x += widths[i]
        path = work / f"cap{gi}.png"; img.save(path)
        s0 = VS + g[0]["s"]; e0 = VS + g[-1]["e"] + 0.12
        if gi + 1 < len(groups): e0 = min(e0, VS + groups[gi + 1][0]["s"])
        out.append((str(path), s0, max(e0, s0 + 0.4)))
    return out


def badge_png():
    from PIL import Image, ImageDraw, ImageFont
    f1 = ImageFont.truetype(f_body, 30); f2 = ImageFont.truetype(f_display, 64)
    t1 = ("— " + (kicker or "THE FOOD DESK")).upper(); t2 = TOPIC
    w = int(max(f1.getlength(t1), f2.getlength(t2)) + 56)
    img = Image.new("RGBA", (w, 150), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, 149), radius=14, fill=(15, 15, 15, 215))
    d.text((28, 16), t1, font=f1, fill=tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
    d.text((28, 52), t2, font=f2, fill=(255, 255, 255, 255))
    path = work / "badge.png"; img.save(path); return str(path)

# ── Clip A: the story told over moving art or stock video ──
TH = 3.4                       # headline on screen
TB = 2.9                       # each beat
TA = TH + TB * len(beats) + 0.4 if style != "card" else 0
if voice: TA = max(6.0, VS + voice[0] + 0.7)
chains, inputs = [], []
if style != "card":
    if style == "stock":
        inputs += ["-stream_loop", "-1", "-t", f"{TA:.2f}", "-i", video]
        base = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
                f"eq=brightness=-0.06:saturation=1.12,setsar=1")
    else:
        inputs += ["-loop", "1", "-t", f"{TA:.2f}", "-i", art]
        n = int(TA * FPS)
        move = rnd.choice(["in", "out", "left", "right", "up"])
        z = {"in": "min(1+0.0009*on,1.25)", "out": "max(1.25-0.0009*on,1.0)"}.get(move, "1.18")
        x = {"left": f"(iw-iw/zoom)*(1-on/{n})", "right": f"(iw-iw/zoom)*on/{n}"}.get(move, "iw/2-(iw/zoom/2)")
        y = {"up": f"(ih-ih/zoom)*(1-on/{n})"}.get(move, "ih/2-(ih/zoom/2)")
        base = (f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={W}x{H}:fps={FPS},setsar=1")
    # dark gradient at the bottom so text always reads
    if voice:  # 16 Dec: full picture, captions carry the story
        base += ",drawbox=x=0:y=ih*0.62:w=iw:h=ih*0.38:color=black@0.35:t=fill,drawbox=x=0:y=ih*0.56:w=iw:h=ih*0.06:color=black@0.18:t=fill"
    else:
        base += ",drawbox=x=0:y=ih*0.50:w=iw:h=ih*0.50:color=black@0.82:t=fill,drawbox=x=0:y=ih*0.44:w=iw:h=ih*0.06:color=black@0.40:t=fill"  # 11 Dec: solid text panel, the art stays clear in the top half
    base += f",drawbox=x=0:y=0:w=iw:h=14:color={ACC}@1:t=fill"
    base += (f",drawtext=fontfile='{esc(f_body)}':text='THE FOOD DESK':fontsize=34:fontcolor={ACC}:x=64:y=70")
    if kicker and not voice:
        base += (f",drawtext=fontfile='{esc(f_body)}':expansion=none:textfile='{esc(tfile('k.txt', kicker.upper()))}':fontsize=36:"
                 f"fontcolor=black:box=1:boxcolor={ACC}@1:boxborderw=14:x=64:y=h*0.535")
    hs = 104 if len(headline) < 40 else (88 if len(headline) < 70 else 74)
    pos = "left"  # 11 Dec (owner): one consistent alignment
    xexpr = "64" if pos == "left" else "(w-text_w)/2"
    barx = "64" if pos == "left" else "(iw-120)/2"
    if not voice: base += dt_lines("h", headline, hs, dwidth, xexpr, "h*0.60", alpha(0.2, TH))
    for i, b in enumerate([] if voice else beats):
        s = TH + i * TB
        base += dt_lines(f"b{i}_", b, 84, dwidth, xexpr, "h*0.615", alpha(s, s + TB))
        base += (f",drawbox=x={barx}:y=ih*0.595:w=120:h=10:color={ACC}@1:t=fill:enable='between(t,{s:.2f},{s+TB:.2f})'")
    base += f",trim=duration={TA:.2f},format=yuv420p" + ("[a0]" if voice else "[a]")
    chains.append(base)

# ── Clip B: the designed story card (only when there is nothing to animate; owner 3 Dec: no card inside a moving Reel) ──
TC = 6.5
bi = 0
if style == "card":
    inputs += ["-loop", "1", "-t", f"{TC:.2f}", "-i", card]
    nC = int(TC * FPS)
    zc = rnd.choice(["min(zoom+0.0006,1.10)", "max(1.10-0.0006*on,1.0)"])
    chains.append(f"[0:v]scale={W*2}:{H*2},zoompan=z='{zc}':d={nC}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                  f"s={W}x{H}:fps={FPS},setsar=1,trim=duration={TC:.2f},format=yuv420p[b]")

# ── Clip C: follow end card ──
TE = 2.5
inputs += ["-loop", "1", "-t", f"{TE:.2f}", "-i", endc]
ei = 1
chains.append(f"[{ei}:v]scale={W}:{H},setsar=1,fps={FPS},trim=duration={TE:.2f},format=yuv420p[c]")

voice_in = None
if voice:
    k = 2; lab = "a0"
    inputs += ["-loop", "1", "-t", f"{TA:.2f}", "-i", badge_png()]
    chains.append(f"[{lab}][{k}:v]overlay=64:150:enable='between(t,0.3,{TA:.2f})'[ab]"); lab = "ab"; k += 1
    for j, (png, s0, e0) in enumerate(caption_pngs(voice[1])):
        inputs += ["-loop", "1", "-t", f"{TA:.2f}", "-i", png]
        chains.append(f"[{lab}][{k}:v]overlay=0:H*0.70:enable='between(t,{s0:.2f},{e0:.2f})'[ac{j}]"); lab = f"ac{j}"; k += 1
    chains.append(f"[{lab}]null[a]")
    inputs += ["-i", str(work / "voice.wav")]; voice_in = k

trans = ["fade", "slideleft", "slideup", "circleopen", "wipeleft", "smoothup", "radial", "dissolve", "zoomin"]
t1, t2 = rnd.choice(trans), rnd.choice(["fade", "fadeblack", "dissolve"])
if style != "card":
    chains.append(f"[a][c]xfade=transition={t2}:duration=0.5:offset={TA - 0.5:.2f}[v]")
    total = TA + TE - 0.5
else:
    chains.append(f"[b][c]xfade=transition={t2}:duration=0.5:offset={TC - 0.5:.2f}[v]")
    total = TC + TE - 0.5

# ── Music: synthesised bed, different every time ──
minor = any(w in mood for w in ["serious", "tense", "sad", "urgent", "concern", "alarm", "dark", "warning", "breaking"])
root = 110 * 2 ** (rnd.randint(-3, 4) / 12)            # around A2
prog = rnd.choice([[0, 7, 9, 5], [9, 5, 0, 7], [0, 5, 7, 5], [0, 9, 5, 7]]) if not minor else \
       rnd.choice([[0, 8, 3, 10], [0, 5, 8, 7], [0, 10, 8, 7]])
third = 3 if minor else 4
bpm = rnd.choice([84, 92, 100, 108]) if not minor else rnd.choice([72, 80, 88])
beat = 60 / bpm
bar = beat * 4


def chord_expr(offset):
    # frequency of one chord tone, switching every bar
    fs = []
    for deg in prog:
        semis = deg + offset
        fs.append(root * 2 ** (semis / 12))
    m = f"mod(t,{bar*4:.4f})"
    return (f"if(lt({m},{bar:.4f}),{fs[0]:.3f},if(lt({m},{2*bar:.4f}),{fs[1]:.3f},"
            f"if(lt({m},{3*bar:.4f}),{fs[2]:.3f},{fs[3]:.3f})))")


env = f"min(1,mod(t,{bar:.4f})*3)*min(1,({bar:.4f}-mod(t,{bar:.4f}))*3)"
pad = (f"({env})*(0.10*sin(2*PI*({chord_expr(0)})*t)+0.07*sin(2*PI*({chord_expr(third)})*t)"
       f"+0.06*sin(2*PI*({chord_expr(7)})*t)+0.04*sin(2*PI*2*({chord_expr(0)})*t))")
kick = f"0.22*sin(2*PI*52*t)*exp(-14*mod(t,{beat:.4f}))"
tick = f"0.03*sin(2*PI*3200*t)*exp(-60*mod(t+{beat/2:.4f},{beat:.4f}))"
music = f"aevalsrc='{pad}+{kick}+{tick}|{pad}+{kick}+{tick}':s=44100:d={total:.2f}"
audio = (f"{music},lowpass=f=3200,aecho=0.8:0.7:{int(beat*1000*0.75)}:0.25,"
         f"afade=t=in:d=0.8,afade=t=out:st={total-1.2:.2f}:d=1.2,volume=" + ("0.45[mus]" if voice_in else "1.6[aud]"))
chains.append(audio)
if voice_in:  # music quieter under the voice
    ms = int(VS * 1000)
    chains.append(f"[{voice_in}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=1.5[vo]")
    chains.append("[mus][vo]amix=inputs=2:duration=first:normalize=0[aud]")

cmd = ["ffmpeg", "-y", "-loglevel", "error"] + inputs + [
    "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[aud]",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", "-movflags", "+faststart", f"reels/{ID}.mp4"]
print("voice", "yes" if voice else "no", "| style", style, "| transitions", t1, t2, "| bpm", bpm, "| minor", minor, "| total", round(total, 1))
subprocess.run(cmd, check=True)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"reels/{ID}.mp4", "-vf", f"fps={6/total:.4f},scale=360:640,tile=3x2", "-frames:v", "1", f"reels/{ID}_frames.jpg"], check=False)
