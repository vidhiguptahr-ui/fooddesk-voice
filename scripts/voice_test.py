#!/usr/bin/env python3
"""Food Desk voice test: same lines, many engines and settings, soft voices. Writes out/<name>.mp3 and out/result.txt."""
import os, sys, time, subprocess, asyncio, pathlib, traceback
OUT = pathlib.Path("out"); OUT.mkdir(exist_ok=True)
EN = "Onion prices just crashed at Lasalgaon, India's biggest onion market. Here is what it means for your kitchen budget this week."
HI = "लासलगांव में प्याज़ के दाम अचानक गिर गए हैं। जानिए इसका आपकी रसोई के बजट पर क्या असर होगा।"
HG = "Lasalgaon mein onion ke daam achanak gir gaye hain. Jaaniye iska aapke kitchen budget par kya asar hoga."
log = open(OUT / "result.txt", "a")
def note(s): print(s); log.write(s + "\n"); log.flush()
def mp3(wav, name):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "96k", str(OUT / (name + ".mp3"))], check=True)
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(OUT / (name + ".mp3"))], capture_output=True, text=True).stdout.strip()
    return d
def run(name, fn):
    t = time.time()
    try: d = fn(); note(f"{name}: ok, {time.time()-t:.0f}s to make, {float(d or 0):.1f}s audio")
    except Exception as e: note(f"{name}: FAIL after {time.time()-t:.0f}s: {str(e)[:200]}"); traceback.print_exc()

which = sys.argv[1]
if which == "edge":
    import edge_tts
    def edge(text, voice, name, rate="-8%", pitch="-2Hz"):
        async def go(): await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(OUT / (name + ".mp3")))
        asyncio.run(go())
        return subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(OUT / (name + ".mp3"))], capture_output=True, text=True).stdout.strip()
    run("edge_en_female_neerja", lambda: edge(EN, "en-IN-NeerjaNeural", "edge_en_female_neerja"))
    run("edge_en_male_prabhat", lambda: edge(EN, "en-IN-PrabhatNeural", "edge_en_male_prabhat"))
    run("edge_hi_female_swara", lambda: edge(HI, "hi-IN-SwaraNeural", "edge_hi_female_swara"))
    run("edge_hi_male_madhur", lambda: edge(HI, "hi-IN-MadhurNeural", "edge_hi_male_madhur"))
    run("edge_hinglish_neerja", lambda: edge(HG, "en-IN-NeerjaNeural", "edge_hinglish_neerja"))
elif which == "kokoro":
    from kokoro import KPipeline
    import soundfile as sf, numpy as np
    def kok(text, lang, voice, name, speed=0.92):
        p = KPipeline(lang_code=lang)
        aud = np.concatenate([a for _, _, a in p(text, voice=voice, speed=speed)])
        sf.write("/tmp/k.wav", aud, 24000); return mp3("/tmp/k.wav", name)
    run("kokoro_en_female_heart", lambda: kok(EN, "a", "af_heart", "kokoro_en_female_heart"))
    run("kokoro_en_female_emma_uk", lambda: kok(EN, "b", "bf_emma", "kokoro_en_female_emma_uk"))
    run("kokoro_hi_female_alpha", lambda: kok(HI, "h", "hf_alpha", "kokoro_hi_female_alpha"))
    run("kokoro_hi_female_beta", lambda: kok(HI, "h", "hf_beta", "kokoro_hi_female_beta"))
    run("kokoro_hi_male_omega", lambda: kok(HI, "h", "hm_omega", "kokoro_hi_male_omega"))
elif which == "omnivoice":
    import torch
    from omnivoice.models.omnivoice import OmniVoice
    import soundfile as sf, numpy as np
    def save_audio(path, a, sr):
        a = a.detach().cpu().numpy() if hasattr(a, 'detach') else np.asarray(a)
        sf.write(path, a.squeeze(), sr)
    torch.set_num_threads(os.cpu_count() or 2)
    t = time.time(); m = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cpu", dtype=torch.float32, allow_tokenizer_fallback=True); note(f"omnivoice model load {time.time()-t:.0f}s, cores {os.cpu_count()}")
    def ov(text, lang, instruct, steps, name):
        a = m.generate(text=text, language=lang, instruct=instruct, num_step=steps, speed=0.95)
        save_audio("/tmp/o.wav", a[0], m.sampling_rate); return mp3("/tmp/o.wav", name)
    for steps in (8, 16):
        run(f"omni_en_female_soft_{steps}", lambda: ov(EN, "English", "female, indian accent, young adult, low pitch", steps, f"omni_en_female_soft_{steps}"))
    run("omni_en_female_moderate_16", lambda: ov(EN, "English", "female, indian accent, moderate pitch", 16, "omni_en_female_moderate_16"))
    run("omni_en_male_soft_16", lambda: ov(EN, "English", "male, indian accent, low pitch", 16, "omni_en_male_soft_16"))
    run("omni_hi_female_soft_16", lambda: ov(HI, "Hindi", "female, young adult, low pitch", 16, "omni_hi_female_soft_16"))
    run("omni_hinglish_female_soft_16", lambda: ov(HG, "English", "female, indian accent, young adult, low pitch", 16, "omni_hinglish_female_soft_16"))
