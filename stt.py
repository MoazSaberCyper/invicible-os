#!/usr/bin/env python3
"""Speech-to-text server: loads Whisper ONCE, then answers one wav path per line.

Replies are one line each:  the transcript | "" (nothing recognised) | "@SILENT" (the microphone gave no signal).
Diagnostics go to stderr (the log file)."""
import sys, wave, traceback, warnings
warnings.filterwarnings("ignore")
import numpy as np
from faster_whisper import WhisperModel

PROMPT = "أوامر النظام مثل افتح فايرفوكس، اعرض الملفات، اعمل ملف، امسح ملف، اقفل البرنامج"

LANG = sys.argv[2] if len(sys.argv) > 2 else "ar"      # ar | en | auto
LANG = None if LANG == "auto" else LANG
if LANG != "ar":
    PROMPT = None                           # the Arabic hint would bias other languages

SILENT_PEAK = 0.0003    # below this (of full scale) the mic is effectively dead/muted
TARGET_PEAK = 0.7       # quiet recordings (typical in VirtualBox) are scaled up to this


def log(*a):
    print("stt:", *a, file=sys.stderr, flush=True)


def load_audio(path):
    """16 kHz mono wav -> float32 array in [-1, 1], loudness-normalised."""
    with wave.open(path, "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError(f"unexpected sample width {width}")
    a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if rate != 16000 and len(a):                      # arecord is asked for 16k; resample just in case
        a = np.interp(np.linspace(0, len(a) - 1, int(len(a) * 16000 / rate)), np.arange(len(a)), a).astype(np.float32)
    if len(a):
        a = a - a.mean()                              # remove DC offset (common on virtual mics)
    peak = float(np.abs(a).max()) if len(a) else 0.0
    rms = float(np.sqrt(np.mean(a ** 2))) if len(a) else 0.0
    if peak >= SILENT_PEAK:
        a = np.clip(a * (TARGET_PEAK / peak), -1.0, 1.0).astype(np.float32)
    return a, peak, rms


def transcribe(model, audio, vad):
    segments, _ = model.transcribe(audio, beam_size=5, language=LANG, initial_prompt=PROMPT,
                                   vad_filter=vad, vad_parameters=dict(min_silence_duration_ms=500, threshold=0.35),
                                   condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).replace("\n", " ").strip()


model = WhisperModel(sys.argv[1], device="cpu", compute_type="int8")
print("READY", flush=True)
for line in sys.stdin:
    path = line.strip()
    if not path:
        continue
    text = ""
    try:
        audio, peak, rms = load_audio(path)
        log(f"{len(audio) / 16000:.1f}s peak={peak:.4f} rms={rms:.5f}")
        if peak < SILENT_PEAK:
            text = "@SILENT"
        else:
            text = transcribe(model, audio, vad=True)
            if not text:                              # VAD can reject everything on a noisy/quiet mic: retry without it
                text = transcribe(model, audio, vad=False)
                log("retried without VAD ->", repr(text))
            log("text =", repr(text))
    except Exception:                                 # one bad recording must not kill the server
        traceback.print_exc(file=sys.stderr)
        text = ""
    print(text, flush=True)
