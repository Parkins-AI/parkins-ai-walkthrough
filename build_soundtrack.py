#!/usr/bin/env python3
"""Build and publish the original Shantung soundtrack (music bed, SFX cues, mixes).

What this produces, all from original material:
  content/shantung-2026/music.mp3
      Loopable ambient+music bed (~2:40): synthesized felt piano, strings and
      reed over gentle river water, bare-tree wind and distant river birds.
      Served at /api/walkthroughs/shantung-2026/music and played by the viewer's
      Music button (ducked under narration). Lyrics-free, original synthesis +
      original ElevenLabs sound-generation ambience (see SFX_PROMPTS).
  content/shantung-2026/panels/<id>/narration.mp3
      Trimmed, loudness-normalised narration with per-panel SFX cues mixed at
      story beats (from content/shantung-2026/audio/narration_raw + alignment).
      This is the track the web viewer plays as narration; SFX ride with it.
  content/shantung-2026/panels/<id>/soundtrack.mp3
      The cast/TV mix: narration+SFX placed over the music bed with sidechain
      ducking (bed low under speech, swelling in intro/outro). prebake_cast.py
      bakes this into cast.mp4 (field `cast_audio` in panel.json).
  panel.json: narration, narration_duration, cast_audio, cast_duration, sfx_cues.
  manifest.json: music = "music.mp3".
  All of the above uploaded to R2 (bucket parkins-ai-walkthroughs).

Raw narration MP3s + ElevenLabs timestamp alignments live in
content/shantung-2026/audio/narration_raw/ (from generate_narration.py --raw-dir).
SFX/ambience assets live in content/shantung-2026/audio/sfx/ (fetched from the
ElevenLabs sound-generation API with the prompts in SFX_PROMPTS if missing).

Requires numpy and scipy (run with the tools venv, e.g. .../shantung-tools/venv).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import scipy.io.wavfile as wf
from scipy import signal

SR = 44100
REPO = Path(__file__).resolve().parent
WID = "shantung-2026"
ROOT = REPO / "content" / WID
AUDIO = ROOT / "audio"
SFX_DIR = AUDIO / "sfx"
RAW_DIR = AUDIO / "narration_raw"
R2_BUCKET = "parkins-ai-walkthroughs"
WORKER = "https://walkthrough.parkins.ai"
FFMPEG = "/opt/homebrew/bin/ffmpeg"

# ── Loudness / mix constants ────────────────────────────────────────────────
VOICE_FILTER = ("highpass=f=65,"
                "acompressor=threshold=-20dB:ratio=2.5:attack=8:release=180:makeup=3,"
                "loudnorm=I=-16:TP=-1.5:LRA=11")
NAR_PRE = 0.30          # seconds of air before the first word
NAR_POST = 0.60         # seconds of tail after the last word
CAST_PRE = 2.00         # music-only lead-in on the cast mix
CAST_POST = 2.80        # music-only outro on the cast mix
BED_OPEN_GAIN = 0.62    # bed gain outside speech (cast mix)
BED_DUCK_GAIN = 0.115   # bed gain under speech (cast mix) ~ 23 dB under voice
BED_RMS_TARGET = -21.0  # dBFS RMS of music.mp3 (also cast bed base)
PEAK_LIMIT = 0.93       # ~ -0.6 dBFS ceiling on final tracks

# ── SFX assets: prompts used to fetch anything missing ──────────────────────
SFX_PROMPTS = {
 "water_loop": (22, "Calm river water gently lapping against a wooden boat hull, slow soft ripples, steady peaceful ambience, no voices, no music, no engines, no birds."),
 "wind_loop": (22, "Bare winter trees swaying gently in a cold breeze beside a river, soft steady wind, airy, no voices, no music, no birds."),
 "birds_loop": (22, "Distant gulls and occasional quiet winter river birds over a grey Thames, sparse, far away, calm ambience, no voices, no music."),
 "engine_idle": (10, "A small marine diesel boat engine idling quietly at tickover, warm low chug, muffled from inside the cabin. Steady. No voices, no music."),
 "engine_rev": (10, "A small boat engine revving gently against a river current, then settling back to idle. No voices, no music."),
 "lock_gate": (10, "An old steel canal lock gate closing slowly with a low metallic clunk and rumble, then water trickling. No voices, no music."),
 "sluice": (10, "Lock sluice paddles opening and water rushing fast through a lock chamber, then gradually quietening. No voices, no music."),
 "rope": (10, "A mooring rope thrown and coiled onto a wooden pontoon, soft thud and rope creak, fenders squeaking gently. No voices, no music."),
 "footsteps": (10, "Footsteps running along a dry gravel towpath in winter, steady rhythm. Close. No voices, no music."),
 "oars": (10, "Rowing oars dipping and splashing rhythmically in a calm river, a sculling boat passing. No voices, no music."),
 "kayak": (10, "Three kayak paddles dipping softly in calm river water, gentle splashes. No voices, no music."),
 "rain": (10, "Light rain pattering on a river and the roof of a small boat. Very gentle, sparse drizzle. No voices, no music."),
 "swan": (10, "A swan flapping its wings and taking off from river water with splashes. No voices, no music."),
 "swan_gentle": (10, "A single mute swan gliding on calm river water, soft wing rustle and gentle ripples, quiet. No voices, no music."),
 "train": (10, "A distant passenger train crossing a railway bridge over a river, low gentle rumble and faint clatter. Far away. No voices, no music."),
 "cormorant": (10, "A large water bird shaking and ruffling its wings on a wooden riverside rail. Soft feather flutter. No voices, no music."),
 "picnic": (10, "Distant families chatting and laughing at a summer riverside picnic across a lawn. Warm, far away, indistinct. No music."),
 "boatyard": (10, "A quiet boatyard workshop beside a river: faint distant clinking of tools, creaking wooden hulls, water lapping. No voices, no music."),
 "cabin": (10, "Inside a small boat cabin, quiet: gentle water lapping outside, a paper sandwich wrapper rustling softly, a plastic tub lid opening. No voices, no music."),
 "calc": (10, "A few soft clicks of a pocket calculator keypad being pressed slowly, tiny electronic beep. Quiet, close. No voices, no music."),
 "bell": (10, "A single distant church bell tolling once across a river valley. Soft, reverberant, far away. No voices, no music."),
 "bottles": (10, "Two glass bottles set gently down onto a wooden table inside a boat cabin, soft clink, quiet. No voices, no music."),
 "bird_call": (10, "A small water bird calling softly on a calm river in winter, single clear calls, quiet. No voices, no music."),
 "creak": (10, "Gentle wooden boat creak and fender squeak as a cruiser settles against a mooring in calm water. Quiet. No voices, no music."),
}
LOOPABLE_ASSETS = {"water_loop", "wind_loop", "birds_loop", "rain", "boatyard", "engine_idle"}

# ── Per-panel SFX cue map ───────────────────────────────────────────────────
# Each cue: sfx asset, where it starts (anchor = exact phrase in the clean
# narration script, or at = seconds from the start of narration.mp3), dur in
# seconds, rms_db = active RMS target in dBFS inside narration.mp3, optional
# asset_start (offset into the SFX asset), lead (start early before the anchor),
# loop (tile the asset if dur exceeds it), fade_in/fade_out.
# Times are resolved from the ElevenLabs character alignment, so cues land on
# the spoken beats even if the take's pacing shifts.
CUES = {
 "01-for-sale": [
   {"sfx": "water_loop", "at": 0.0, "dur": 14.0, "rms_db": -37, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "creak", "at": 0.25, "dur": 5.5, "rms_db": -36, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "bird_call", "anchor": "white hull", "dur": 5.0, "rms_db": -36, "lead": 0.2},
   {"sfx": "birds_loop", "anchor": "for sale sign", "dur": 11.0, "rms_db": -38, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
 ],
 "02-montmorency": [
   {"sfx": "water_loop", "at": 0.0, "dur": 16.0, "rms_db": -37, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "bird_call", "anchor": "montmorency", "asset_start": 1.0, "dur": 4.5, "rms_db": -35, "lead": 0.0},
   {"sfx": "oars", "anchor": "three men", "asset_start": 1.0, "dur": 5.5, "rms_db": -36, "fade_out": 1.2},
   {"sfx": "creak", "anchor": "reflections barely moving", "dur": 4.0, "rms_db": -37, "lead": -0.5},
 ],
 "03-approaching-marlow-lock": [
   {"sfx": "engine_idle", "at": 0.15, "asset_start": 0.4, "dur": 15.0, "rms_db": -33, "loop": True, "fade_in": 0.6, "fade_out": 2.0},
   {"sfx": "water_loop", "at": 0.0, "dur": 15.0, "rms_db": -38, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "lock_gate", "anchor": "lock landing is dead ahead", "dur": 2.6, "rms_db": -38, "fade_out": 0.8},
 ],
 "04-marlow-from-the-bank": [
   {"sfx": "footsteps", "at": 0.2, "asset_start": 0.2, "dur": 7.5, "rms_db": -32, "fade_in": 0.2, "fade_out": 1.2},
   {"sfx": "water_loop", "at": 0.0, "dur": 20.0, "rms_db": -38, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "bell", "anchor": "all saints", "dur": 4.2, "rms_db": -38, "fade_out": 1.2},
   {"sfx": "oars", "anchor": "rowers out", "dur": 5.5, "rms_db": -34, "fade_out": 1.2},
   {"sfx": "bird_call", "anchor": "small white cruiser", "dur": 5.0, "rms_db": -36},
 ],
 "05-temple": [
   {"sfx": "water_loop", "at": 0.0, "dur": 20.0, "rms_db": -38, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "kayak", "anchor": "three kayakers", "asset_start": 0.3, "dur": 5.5, "rms_db": -33, "fade_out": 1.2},
   {"sfx": "wind_loop", "anchor": "enamel sign", "dur": 6.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "engine_idle", "anchor": "then shantung comes up", "asset_start": 0.5, "dur": 5.0, "rms_db": -35, "fade_in": 0.5, "fade_out": 1.5},
 ],
 "06-medmenham": [
   {"sfx": "rain", "at": 0.2, "asset_start": 0.2, "dur": 12.0, "rms_db": -37, "loop": True, "fade_in": 1.0, "fade_out": 3.0},
   {"sfx": "water_loop", "at": 0.0, "dur": 24.0, "rms_db": -39, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "bird_call", "anchor": "medmenham abbey", "dur": 5.0, "rms_db": -36},
   {"sfx": "wind_loop", "anchor": "hellfire club", "dur": 6.0, "rms_db": -38, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "rain", "anchor": "rain spots the river", "asset_start": 1.0, "dur": 3.2, "rms_db": -35, "fade_out": 1.0},
 ],
 "07-marsh-lock": [
   {"sfx": "water_loop", "at": 0.0, "dur": 22.0, "rms_db": -38, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "bird_call", "anchor": "blue sky", "dur": 5.0, "rms_db": -35},
   {"sfx": "wind_loop", "anchor": "monkey puzzle tree", "dur": 7.0, "rms_db": -38, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "footsteps", "anchor": "long wooden bridge", "asset_start": 0.5, "dur": 4.5, "rms_db": -38, "fade_in": 0.3, "fade_out": 1.0},
 ],
 "08-headquarters": [
   {"sfx": "picnic", "at": 0.15, "dur": 8.5, "rms_db": -38, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "birds_loop", "at": 0.0, "dur": 16.0, "rms_db": -38, "loop": True, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "water_loop", "at": 0.0, "dur": 16.0, "rms_db": -39, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "bell", "anchor": "hot summer day", "dur": 4.2, "rms_db": -39, "fade_out": 1.2},
 ],
 "09-getting-boshed-about": [
   {"sfx": "engine_rev", "at": 0.15, "asset_start": 0.3, "dur": 5.5, "rms_db": -29, "fade_in": 0.3, "fade_out": 1.2},
   {"sfx": "water_loop", "at": 0.0, "dur": 12.0, "rms_db": -36, "loop": True, "fade_in": 0.4, "fade_out": 1.5},
   {"sfx": "creak", "anchor": "boshed about", "dur": 4.5, "rms_db": -34, "fade_out": 1.0},
   {"sfx": "sluice", "anchor": "run-off pushes", "asset_start": 1.0, "dur": 6.5, "rms_db": -32, "fade_in": 0.4, "fade_out": 1.5},
 ],
 "10-through-marsh-lock": [
   {"sfx": "cormorant", "anchor": "cormorant on the weir walkway", "asset_start": 0.8, "dur": 4.5, "rms_db": -35, "fade_out": 1.0},
   {"sfx": "birds_loop", "at": 0.0, "dur": 14.0, "rms_db": -38, "loop": True, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "water_loop", "at": 0.0, "dur": 18.0, "rms_db": -38, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "lock_gate", "anchor": "in the lock", "dur": 2.4, "rms_db": -37, "fade_out": 0.8},
   {"sfx": "engine_idle", "anchor": "dad is up on the lockside", "asset_start": 0.5, "dur": 4.5, "rms_db": -37, "fade_in": 0.5, "fade_out": 1.2},
 ],
 "11-fancy-houses": [
   {"sfx": "water_loop", "at": 0.0, "dur": 18.0, "rms_db": -37, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "birds_loop", "at": 0.0, "dur": 18.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "wind_loop", "anchor": "the grotto", "dur": 7.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "bell", "anchor": "general conway", "dur": 4.2, "rms_db": -39, "fade_out": 1.2},
 ],
 "12-challenging-navigation": [
   {"sfx": "engine_rev", "at": 0.15, "asset_start": 0.2, "dur": 5.0, "rms_db": -30, "fade_in": 0.3, "fade_out": 1.2},
   {"sfx": "wind_loop", "at": 0.0, "dur": 12.0, "rms_db": -38, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "water_loop", "at": 0.0, "dur": 12.0, "rms_db": -37, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "bird_call", "anchor": "sheet of glitter", "dur": 5.0, "rms_db": -36},
 ],
 "13-her-story": [
   {"sfx": "boatyard", "at": 0.15, "asset_start": 0.2, "dur": 9.5, "rms_db": -38, "fade_in": 0.6, "fade_out": 2.0},
   {"sfx": "water_loop", "at": 0.0, "dur": 22.0, "rms_db": -39, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "picnic", "anchor": "earls court boat show", "dur": 6.0, "rms_db": -41, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "rope", "anchor": "she became shantung", "dur": 4.5, "rms_db": -37, "fade_out": 1.0},
   {"sfx": "engine_idle", "anchor": "selling her a third time", "asset_start": 0.5, "dur": 4.5, "rms_db": -38, "fade_in": 0.5, "fade_out": 1.2},
 ],
 "14-shiplake": [
   {"sfx": "water_loop", "at": 0.0, "dur": 24.0, "rms_db": -37, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "birds_loop", "at": 0.0, "dur": 24.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "swan", "anchor": "swan on the water", "asset_start": 0.5, "dur": 4.5, "rms_db": -35, "fade_out": 1.2},
   {"sfx": "lock_gate", "anchor": "then shiplake lock", "dur": 2.6, "rms_db": -32, "fade_out": 0.8},
   {"sfx": "train", "anchor": "left full that day", "dur": 6.0, "rms_db": -39, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "sluice", "anchor": "emptied again", "asset_start": 1.0, "dur": 7.5, "rms_db": -30, "fade_in": 0.3, "fade_out": 1.5},
 ],
 "15-haines-365": [
   {"sfx": "water_loop", "at": 0.0, "dur": 24.0, "rms_db": -37, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "lock_gate", "anchor": "her stern in the lock", "dur": 2.4, "rms_db": -37, "fade_out": 0.8},
   {"sfx": "creak", "anchor": "haines three sixty-five", "dur": 4.0, "rms_db": -37, "fade_out": 1.0},
   {"sfx": "wind_loop", "anchor": "plain-weave silk", "dur": 6.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "bird_call", "anchor": "story for dad", "dur": 4.5, "rms_db": -36},
 ],
 "16-lunch-aboard": [
   {"sfx": "cabin", "at": 0.15, "dur": 6.5, "rms_db": -35, "fade_in": 0.4, "fade_out": 1.5},
   {"sfx": "water_loop", "at": 0.0, "dur": 16.0, "rms_db": -39, "loop": True, "fade_in": 0.5, "fade_out": 1.5},
   {"sfx": "creak", "anchor": "merry mince pies", "dur": 3.5, "rms_db": -38, "fade_out": 1.0},
   {"sfx": "bird_call", "anchor": "bird on the still water", "dur": 5.5, "rms_db": -35, "lead": -0.1},
 ],
 "17-5318008": [
   {"sfx": "water_loop", "at": 0.0, "dur": 22.0, "rms_db": -39, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "wind_loop", "at": 0.0, "dur": 16.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "calc", "anchor": "pocket calculator", "dur": 5.5, "rms_db": -33, "fade_out": 1.0},
   {"sfx": "bell", "anchor": "danesfield", "dur": 4.0, "rms_db": -39, "fade_out": 1.2},
   {"sfx": "creak", "anchor": "tree had fallen down", "dur": 4.0, "rms_db": -38, "fade_out": 1.0},
 ],
 "18-back-with-guy": [
   {"sfx": "engine_idle", "at": 0.15, "asset_start": 0.5, "dur": 5.0, "rms_db": -32, "fade_in": 0.4, "fade_out": 2.2},
   {"sfx": "rope", "anchor": "slides in beside", "dur": 6.5, "rms_db": -31, "fade_out": 1.5},
   {"sfx": "water_loop", "at": 0.0, "dur": 28.0, "rms_db": -38, "loop": True, "fade_in": 0.5, "fade_out": 2.0},
   {"sfx": "birds_loop", "at": 0.0, "dur": 28.0, "rms_db": -39, "loop": True, "fade_in": 0.8, "fade_out": 2.0},
   {"sfx": "creak", "anchor": "tied up", "dur": 4.0, "rms_db": -37, "fade_out": 1.0},
   {"sfx": "bird_call", "anchor": "back with guy now", "dur": 5.0, "rms_db": -37},
 ],
 "19-do-not-run-engines": [
   {"sfx": "engine_idle", "at": 0.1, "asset_start": 0.5, "dur": 3.2, "rms_db": -37, "fade_in": 0.2, "fade_out": 2.6},
   {"sfx": "water_loop", "at": 0.0, "dur": 26.0, "rms_db": -39, "loop": True, "fade_in": 0.5, "fade_out": 2.5},
   {"sfx": "birds_loop", "at": 0.0, "dur": 26.0, "rms_db": -41, "loop": True, "fade_in": 0.8, "fade_out": 2.5},
   {"sfx": "bottles", "anchor": "beck's blue", "dur": 3.0, "rms_db": -36, "fade_out": 0.8},
   {"sfx": "wind_loop", "anchor": "still on the rail", "dur": 5.0, "rms_db": -40, "loop": True, "fade_in": 0.8, "fade_out": 1.5},
   {"sfx": "creak", "anchor": "shantung.", "dur": 4.0, "rms_db": -39, "fade_in": 0.5, "fade_out": 2.0},
 ],
}


# ── Small DSP helpers ───────────────────────────────────────────────────────
def db_rms(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x, dtype=float) ** 2)) + 1e-12)


def db_peak(x):
    return 20 * np.log10(np.max(np.abs(x)) + 1e-12)


def normalize_rms(x, target_db):
    cur = db_rms(x)
    if cur < -100:
        return x
    return x * (10 ** ((target_db - cur) / 20))


def normalize_active_rms(x, target_db, peak_cap_db=-10.0):
    """Scale so the *active* part (above -45 dB rel. peak) hits target_db RMS;
    if that pushes the peak above peak_cap_db, scale down to the cap instead."""
    m = x if x.ndim == 1 else x.mean(axis=1)
    pk = np.max(np.abs(m)) + 1e-12
    mask = np.abs(m) > pk * 10 ** (-45 / 20)
    if not mask.any():
        return x
    cur = np.sqrt(np.mean(m[mask] ** 2))
    gain = 10 ** ((target_db - db_rms(m[mask])) / 20)
    peak_after = pk * gain
    cap = 10 ** (peak_cap_db / 20)
    if peak_after > cap:
        gain *= cap / peak_after
    return x * gain


def apply_fade(x, fin=0.0, fout=0.0):
    y = x.copy()
    n = len(y)
    if fin and fin > 0:
        k = min(n, max(1, int(fin * SR)))
        w = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, k))
        if y.ndim > 1:
            y[:k] *= w[:, None]
        else:
            y[:k] *= w
    if fout and fout > 0:
        k = min(n, max(1, int(fout * SR)))
        w = 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, k))
        if y.ndim > 1:
            y[-k:] *= w[:, None]
        else:
            y[-k:] *= w
    return y


def butter_lp(x, cutoff, order=2):
    sos = signal.butter(order, cutoff / (SR / 2), btype="low", output="sos")
    return signal.sosfilt(sos, x, axis=0)


def butter_hp(x, cutoff, order=2):
    sos = signal.butter(order, cutoff / (SR / 2), btype="high", output="sos")
    return signal.sosfilt(sos, x, axis=0)


def decode_audio(path: Path, channels: int = 2, tmpdir: Path | None = None) -> np.ndarray:
    """Decode any audio file to float64 numpy at SR via ffmpeg."""
    tmp = (tmpdir or Path(tempfile.gettempdir())) / f"_decode_{os.getpid()}_{abs(hash(str(path))) % 1000000}.wav"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(path),
                    "-ac", str(channels), "-ar", str(SR), str(tmp)], check=True)
    sr, x = wf.read(str(tmp))
    tmp.unlink(missing_ok=True)
    x = x.astype(np.float64) / 32768.0
    if channels == 1 and x.ndim > 1:
        x = x[:, 0]
    return x


def write_mp3(x: np.ndarray, out_path: Path, bitrate: str = "192k") -> None:
    """Write float [-1,1] numpy to MP3 (stereo 44.1k) via ffmpeg."""
    x = np.clip(x, -1.0, 1.0)
    tmp_wav = out_path.with_suffix(".tmp.wav")
    wf.write(str(tmp_wav), SR, x.astype(np.float32))
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(tmp_wav),
                    "-codec:a", "libmp3lame", "-b:a", bitrate,
                    "-ar", str(SR), "-ac", "2", str(out_path)], check=True)
    tmp_wav.unlink(missing_ok=True)


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", str(path)], text=True)
    return round(float(out.strip()), 2)


def ffmpeg_levels(path: Path) -> dict:
    """volumedetect mean/max dB and ebur128 integrated LUFS of a file."""
    res = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path),
                          "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    mean = mx = None
    for line in res.splitlines():
        if "mean_volume:" in line:
            mean = float(line.split("mean_volume:")[1].split()[0])
        elif "max_volume:" in line:
            mx = float(line.split("max_volume:")[1].split()[0])
    res2 = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path),
                           "-af", "ebur128=peak=true", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
    lufs = None
    for line in res2.splitlines():
        if line.strip().startswith("I:"):
            try:
                lufs = float(line.split("I:")[1].split()[0])
            except Exception:
                pass
    return {"mean_db": mean, "max_db": mx, "integrated_lufs": lufs}


# ── Music bed composition (original) ────────────────────────────────────────
def midi_freq(note: str) -> float:
    names = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5,
             "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}
    return 440.0 * 2 ** ((names[note[:-1]] + 12 * (int(note[-1]) + 1) - 69) / 12)


def piano_note(freq, ring_s, vel=1.0):
    tail = 4.0 if freq < 250 else 3.0
    n = int((ring_s + tail) * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    B = 0.0004
    K = min(16, int(6500 / freq))
    for k in range(1, K + 1):
        fk = freq * k * np.sqrt(1 + B * k * k)
        amp = (1.0 / (k ** 1.5)) * np.exp(-k / 11.0)
        decay = 0.50 + 0.09 * k + freq / 800.0
        env = np.exp(-t * decay)
        att = 1 - np.exp(-t / 0.006)
        out += amp * env * att * (0.62 * np.sin(2 * np.pi * fk * t) +
                                  0.38 * np.sin(2 * np.pi * fk * 1.0018 * t + 0.6))
    idx = int(ring_s * SR)
    if idx < n:
        out[idx:] *= np.exp(-np.arange(n - idx) / (0.45 * SR))
    nh = int(0.025 * SR)
    thunk = np.random.RandomState(int(freq * 10) % 10000).randn(nh) * np.exp(-np.arange(nh) / (0.005 * SR))
    out[:nh] += butter_lp(thunk, 1200) * 0.035
    return vel * out


def string_note(freq, dur_s, vibrato=0.0035, attack=0.9, release=1.4):
    n = int((dur_s + release) * SR)
    t = np.arange(n) / SR
    vib = 1.0 + vibrato * np.sin(2 * np.pi * 5.1 * t) * np.minimum(1.0, t / 1.6)
    phase = 2 * np.pi * freq * np.cumsum(vib) / SR
    out = np.zeros(n)
    for det, ph in ((-0.0025, 0.3), (0.0, 1.1), (0.0028, 2.0)):
        for k in range(1, 11):
            if freq * k > 2600:
                break
            out += (1.0 / (k ** 1.45)) * np.sin(k * phase * (1 + det) + ph)
    env = np.ones(n)
    na = int(attack * SR)
    nr = int(release * SR)
    env[:na] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, na))
    env[-nr:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, nr))
    return butter_lp(out * env, 1500)


def reed_note(freq, dur_s, attack=0.5, release=1.0):
    n = int((dur_s + release) * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for det, ph in ((-0.003, 0.2), (0.003, 1.4)):
        for k in range(1, 10):
            if freq * k > 2200:
                break
            out += (1.0 / (k ** 1.15)) * np.sin(2 * np.pi * freq * k * (1 + det) * t + ph) * (1.0 if k % 2 else 0.35)
    env = np.ones(n)
    na = int(attack * SR)
    nr = int(release * SR)
    env[:na] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, na))
    env[-nr:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, nr))
    return butter_lp(out * env, 1300)


def make_reverb_ir(seconds=2.6):
    rng = np.random.RandomState(42)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    ir = rng.randn(n, 2) * np.exp(-t * 2.6)[:, None]
    ir = butter_lp(ir, 3800, order=2)
    for ms, amp in ((19, 0.5), (31, 0.38), (47, 0.3), (73, 0.22)):
        i = int(ms * 1e-3 * SR)
        if i < n:
            ir[i, 0] += amp
            ir[i, 1] += amp * 0.9
    ir /= np.sqrt(np.sum(ir ** 2, axis=0, keepdims=True))
    return ir


def add_note(buf, note, t, amp, pan=0.0):
    i = int(t * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(note))
    seg = note[:j - i] * amp
    a = math.sqrt((1 - pan) / 2) * math.sqrt(2)
    b = math.sqrt((1 + pan) / 2) * math.sqrt(2)
    buf[i:j, 0] += seg * a
    buf[i:j, 1] += seg * b


CHORDS = [
    ("D2",  ["F#3", "A3", "C#4", "E4"], ["D4", "A4", "F#4"]),
    ("B1",  ["D3", "F#3", "A3", "D4"],  ["B3", "F#4", "D4"]),
    ("G1",  ["B2", "D3", "F#3", "A3"],  ["G3", "D4", "B3"]),
    ("A1",  ["E3", "A3", "D4", "C#4"],  ["A3", "E4", "C#4"]),
    ("F#2", ["D3", "A3", "D4", "F#4"],  ["F#4", "A4", "D4"]),
    ("E2",  ["B2", "D3", "G3", "B3"],   ["G3", "B4", "E4"]),
    ("G2",  ["D3", "B3", "F#4", "A3"],  ["G3", "D4", "B4"]),
    ("A2",  ["E3", "G3", "D4", "C#4"],  ["A3", "E4", "G4"]),
]
ARP = [(0.0, "bass"), (0.85, 1), (1.75, 2), (2.65, 3), (3.4, 0)]
MELODY = [
    (0, 2.0, "F#5", 0.55), (0, 3.2, "E5", 0.45),
    (1, 1.0, "D5", 0.5),  (1, 2.7, "A4", 0.45),
    (2, 1.4, "B4", 0.5),  (2, 3.0, "D5", 0.48),
    (3, 2.0, "E5", 0.52), (3, 3.4, "C#5", 0.42),
    (4, 1.3, "D5", 0.5),  (4, 2.6, "F#5", 0.5),
    (5, 1.0, "E5", 0.48), (5, 2.6, "B4", 0.42),
    (6, 1.2, "A4", 0.46), (6, 2.4, "F#4", 0.4),
    (7, 1.0, "E4", 0.42), (7, 2.7, "A4", 0.46),
]


def seamless_loop(x: np.ndarray, cross_s: float = 3.0) -> np.ndarray:
    cross = int(cross_s * SR)
    n = len(x)
    keep = n - cross
    y = x[:keep].copy()
    t = np.linspace(0, 1, cross)
    a = np.sqrt(1 - t)
    b = np.sqrt(t)
    if x.ndim > 1:
        y[:cross] = x[:cross] * b[:, None] + x[keep:keep + cross] * a[:, None]
    else:
        y[:cross] = x[:cross] * b + x[keep:keep + cross] * a
    return y


def tile_loop(x: np.ndarray, total_len: int) -> np.ndarray:
    reps = int(np.ceil(total_len / len(x)))
    return np.concatenate([x] * reps, axis=0)[:total_len]


def build_music_bed(sfx: dict, out_path: Path, cache: dict | None = None) -> np.ndarray:
    """Synthesize and return the loopable music.mp3 bed (stereo float)."""
    BEAT = 1.0
    BAR = 4 * BEAT
    CYCLE = 8 * BAR
    N_CYCLES = 5
    LENGTH = int(N_CYCLES * CYCLE * SR)   # 160 s
    TAIL = int(6.0 * SR)
    total = LENGTH + TAIL

    piano = np.zeros((total, 2))
    strings = np.zeros((total, 2))
    reed = np.zeros((total, 2))
    s_amp_by_cycle = [0.46, 0.74, 0.92, 1.0, 0.84]
    m_amp_by_cycle = [0.78, 0.94, 1.0, 1.0, 0.80]
    density_by_cycle = [0.86, 0.93, 1.0, 1.0, 0.84]

    for cyc in range(N_CYCLES):
        c0 = cyc * CYCLE
        for bar, (bass, tones, pad) in enumerate(CHORDS):
            bt = c0 + bar * BAR
            rngp = np.random.RandomState(1000 + cyc * 17 + bar)
            for k, (beat, which) in enumerate(ARP):
                if k >= 2 and rngp.rand() > density_by_cycle[cyc]:
                    continue
                note = bass if k == 0 else tones[which % len(tones)]
                tt = max(0.0, bt + beat + rngp.randn() * 0.015)
                vel = 0.55 if k == 0 else (0.42 + 0.12 * rngp.rand())
                add_note(piano, piano_note(midi_freq(note), 4.8 if k == 0 else 4.2, vel=vel),
                         tt, 0.30, pan=float(np.clip(-0.25 + 0.5 * (k / 4.0) + rngp.randn() * 0.05, -0.6, 0.6)))
            # strings pad
            s_amp = s_amp_by_cycle[cyc]
            for i_n, pnote in enumerate([bass] + pad[:2]):
                f = midi_freq(pnote) * (2 if i_n == 0 else 1)
                gain = 0.085 if i_n == 0 else 0.055
                add_note(strings, string_note(f, BAR + 0.15, vibrato=0.003, attack=0.9, release=1.6),
                         max(0.0, bt), gain * s_amp, pan=-0.3 if i_n == 0 else 0.35)
            # reed / accordion pad on the last two cycles
            if cyc in (3, 4):
                r_amp = 0.65 if cyc == 3 else 0.5
                add_note(reed, reed_note(midi_freq(pad[1]), BAR + 0.1, attack=0.6, release=1.3),
                         max(0.0, bt), 0.028 * r_amp, pan=0.15)

        m_amp = m_amp_by_cycle[cyc]
        for bar, beat, note, vel in MELODY:
            if cyc == 4 and bar in (0, 1, 2, 5, 6):
                continue
            tt = c0 + bar * BAR + beat * BEAT
            add_note(piano, piano_note(midi_freq(note), 3.6, vel=vel), tt, 0.34 * m_amp, pan=0.12)

    piano = butter_hp(piano, 35, 2)
    strings = butter_hp(strings, 40, 2)
    reed = butter_hp(reed, 60, 2)
    mix = piano + strings * 2.2 + reed * 1.4
    ir = make_reverb_ir(2.6)
    wet = np.zeros_like(mix)
    for ch in range(2):
        wet[:, ch] = signal.fftconvolve(mix[:, ch], ir[:, ch], mode="full")[:len(mix)]
    music = butter_lp(mix * 0.78 + wet * 0.34, 7500, 2)

    # Ambient layer from the original generated stems
    amb = np.zeros((total, 2))
    for name, target_db, cross in (("water_loop", -35.0, 4.0), ("wind_loop", -38.0, 5.0), ("birds_loop", -39.0, 5.0)):
        x = seamless_loop(sfx[name].copy(), cross_s=cross)
        x = tile_loop(x, total)
        x = normalize_rms(x, target_db)
        amb += x

    # Fold the tail back onto the head for a seamless loop
    m = music[:total]
    tail = m[LENGTH:LENGTH + TAIL] if len(m) >= LENGTH + TAIL else np.zeros((TAIL, 2))
    m2 = m[:LENGTH].copy()
    fade_n = min(TAIL, LENGTH)
    tt = np.linspace(0, 1, fade_n)
    m2[:fade_n] = m2[:fade_n] + tail[:fade_n] * np.sqrt(1 - tt)[:, None] * 0.9
    m2 = normalize_rms(m2, -22.5)
    bed = m2 + amb[:LENGTH]
    bed = normalize_rms(bed, BED_RMS_TARGET)
    if db_peak(bed) > 20 * np.log10(PEAK_LIMIT):
        bed *= 10 ** ((20 * np.log10(PEAK_LIMIT) - db_peak(bed)) / 20)
    write_mp3(bed, out_path, bitrate="160k")
    return bed


# ── SFX asset loading & clip prep ───────────────────────────────────────────
def ensure_sfx_assets(names):
    missing = [n for n in names if not (SFX_DIR / f"{n}.mp3").is_file()]
    if not missing:
        return
    print(f"Fetching {len(missing)} missing SFX asset(s) from ElevenLabs sound-generation…")
    key = subprocess.check_output(["security", "find-generic-password", "-s", "eli/elevenlabs", "-w"], text=True).strip()
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    for name in missing:
        dur, prompt = SFX_PROMPTS[name]
        payload = json.dumps({"text": prompt, "duration_seconds": dur, "prompt_influence": 0.35}).encode()
        req = urllib.request.Request("https://api.elevenlabs.io/v1/sound-generation", data=payload,
                                     headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=180) as r:
            body = r.read()
        (SFX_DIR / f"{name}.mp3").write_bytes(body)
        print(f"  fetched {name} ({len(body)} B)")


def load_sfx_cache(tmpdir: Path, names) -> dict:
    cache = {}
    for n in names:
        cache[n] = decode_audio(SFX_DIR / f"{n}.mp3", channels=2, tmpdir=tmpdir)
    return cache


def make_clip(asset: np.ndarray, spec: dict, loopable: bool, name: str) -> np.ndarray:
    """Slice, loop if asked, normalise and fade one SFX cue."""
    asset_start = float(spec.get("asset_start", 0.0))
    dur = float(spec["dur"])
    i0 = int(asset_start * SR)
    need = int(dur * SR)
    if loopable:
        # allow looping the asset from asset_start: take asset from i0 to end, tile with crossfade
        base = asset[i0:] if i0 < len(asset) else asset
        base = base.copy()
        if asset_start > 0 and name not in ("rain",):
            pass
        clip = loop_buffer(base, need)
    else:
        avail = len(asset) - i0
        clip = asset[i0:i0 + need].copy()
        if len(clip) < need:
            clip = np.concatenate([clip, np.zeros((need - len(clip), 2))], axis=0)
    clip = normalize_active_rms(clip, float(spec.get("rms_db", -32)),
                                peak_cap_db=float(spec.get("peak_cap_db", -10.0)))
    clip = apply_fade(clip, float(spec.get("fade_in", 0.12)), float(spec.get("fade_out", 0.5)))
    return clip


def loop_buffer(x: np.ndarray, need: int, cross_s: float = 0.6) -> np.ndarray:
    """Tile a stereo/1d buffer to exactly `need` samples with equal-power crossfades."""
    if len(x) >= need:
        return x[:need].copy()
    cross = min(int(cross_s * SR), len(x) // 4)
    out = np.zeros((need,) + x.shape[1:], dtype=float)
    pos = 0
    first = True
    while pos < need:
        if first:
            take = min(len(x), need - pos)
            out[pos:pos + take] = x[:take]
            pos += take
            first = False
            continue
        # start `cross` samples before pos, crossfading with existing tail
        start = pos - cross
        take = min(len(x), need - start)
        if cross > 0 and start >= 0:
            t = np.linspace(0, 1, cross)
            if out.ndim > 1:
                out[start:pos] *= np.sqrt(1 - t)[:, None]
                out[start:start + cross] += x[:cross] * np.sqrt(t)[:, None]
            else:
                out[start:pos] *= np.sqrt(1 - t)
                out[start:start + cross] += x[:cross] * np.sqrt(t)
            rem = take - cross
            if rem > 0:
                out[start + cross:start + take] = x[cross:take]
        else:
            out[pos:pos + take] = x[:take]
        pos = start + take
    return out


# ── Text / alignment helpers ────────────────────────────────────────────────
def clean_text_and_times(alignment: dict) -> tuple[str, list[float], list[float]]:
    """Strip [audio tags] from the aligned text while keeping per-char times."""
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    out_chars, out_starts, out_ends = [], [], []
    depth = 0
    for c, s, e in zip(chars, starts, ends):
        if c == "[":
            depth += 1
            continue
        if c == "]":
            if depth > 0:
                depth -= 1
                continue
        if depth > 0:
            continue
        out_chars.append(c)
        out_starts.append(s)
        out_ends.append(e)
    return "".join(out_chars), out_starts, out_ends


def find_phrase(text: str, starts: list[float], phrase: str) -> float:
    i = text.lower().find(phrase.lower())
    if i < 0:
        raise ValueError(f"anchor phrase not found in narration: {phrase!r}")
    return float(starts[i])


def process_panel(panel_id: str, panel: dict, index: int, sfx: dict, bed: np.ndarray,
                  tmpdir: Path, report: list, write_files: bool = True) -> None:
    raw_mp3 = RAW_DIR / f"{panel_id}.mp3"
    raw_json = RAW_DIR / f"{panel_id}.json"
    if not raw_mp3.is_file() or not raw_json.is_file():
        raise SystemExit(f"Missing raw narration for {panel_id} in {RAW_DIR}")

    align = json.loads(raw_json.read_text())
    clean_text, char_starts, char_ends = clean_text_and_times(align["alignment"])

    # 1. Loudness-normalise the raw take via ffmpeg (timing is preserved; verified zero lag)
    norm_wav = tmpdir / f"{panel_id}_norm.wav"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(raw_mp3), "-ac", "1", "-ar", str(SR),
                    "-af", VOICE_FILTER, str(norm_wav)], check=True)
    sr, v = wf.read(str(norm_wav))
    assert sr == SR
    voice = v.astype(np.float64) / 32768.0

    # 2. Trim silence around the performance
    w = int(0.02 * SR)
    env = np.sqrt(np.convolve(voice ** 2, np.ones(w) / w, mode="same"))
    idx = np.where(env > 10 ** (-45 / 20))[0]
    trim_start = max(0, int(idx[0] - 0.05 * SR)) if len(idx) else 0
    trim_end = min(len(voice), int(idx[-1] + 0.12 * SR)) if len(idx) else len(voice)
    voice_trim = voice[trim_start:trim_end].copy()
    voice_trim *= 10 ** ((-1.5) / 20) / (np.max(np.abs(voice_trim)) + 1e-12) if db_peak(voice_trim) > -1.5 else 1.0
    trim_start_s = trim_start / SR
    voice_s = len(voice_trim) / SR

    voice_rms = db_rms(voice_trim)
    voice_peak = db_peak(voice_trim)

    # 3. Resolve cues
    cues = CUES.get(panel_id, [])
    resolved = []
    max_cue_end = 0.0
    for spec in cues:
        name = spec["sfx"]
        if name not in sfx:
            sfx[name] = decode_audio(SFX_DIR / f"{name}.mp3", channels=2, tmpdir=tmpdir)
        if "anchor" in spec:
            t_raw = find_phrase(clean_text, char_starts, spec["anchor"])
            t = NAR_PRE + (t_raw - trim_start_s) + float(spec.get("lead", 0.0))
            anchor = spec["anchor"]
        else:
            t = float(spec["at"])
            anchor = None
        t = max(0.0, t)
        clip = make_clip(sfx[name], spec, bool(spec.get("loop", False)) or name in LOOPABLE_ASSETS, name)
        resolved.append({"t": round(t, 3), "clip": clip, "sfx": name, "anchor": anchor,
                         "rms_db": spec.get("rms_db"), "dur": len(clip) / SR})
        max_cue_end = max(max_cue_end, t + len(clip) / SR)

    base_len = NAR_PRE + voice_s + NAR_POST
    nar_len_s = max(base_len, max_cue_end + 0.15)
    nar_len = int(math.ceil(nar_len_s * SR))
    nar = np.zeros((nar_len, 2))
    vi = int(NAR_PRE * SR)
    nar[vi:vi + len(voice_trim), 0] += voice_trim
    nar[vi:vi + len(voice_trim), 1] += voice_trim

    # Add SFX cues; keep speech clearly on top by capping each clip's peaks
    for c in resolved:
        i = int(c["t"] * SR)
        j = min(nar_len, i + len(c["clip"]))
        nar[i:j] += c["clip"][:j - i]
        c.pop("clip")

    # Peak ceiling for the web narration track
    pk = np.max(np.abs(nar))
    if pk > PEAK_LIMIT:
        nar *= PEAK_LIMIT / pk

    # 4. Build the cast/TV soundtrack: narration+SFX over the bed with ducking
    cast_len = int(CAST_PRE * SR) + nar_len + int(CAST_POST * SR)
    # pick a bar-aligned bed offset that varies per panel
    offset_s = (index * 8) % max(1, int(len(bed) / SR) - int(cast_len / SR) - 2)
    off = int(offset_s * SR)
    bed_seg = np.zeros((cast_len, 2))
    avail = len(bed) - off
    take = min(avail, cast_len)
    bed_seg[:take] = bed[off:off + take]
    if take < cast_len:
        bed_seg[take:] = bed[:cast_len - take]

    # Speech mask from the voice envelope (with hold + smoothing) -> ducking gain
    mask_voice = np.zeros(int(math.ceil(CAST_PRE * SR)) + len(voice_trim) + int(CAST_POST * SR) + 1)
    env50 = np.sqrt(np.convolve(voice_trim ** 2, np.ones(int(0.05 * SR)) / int(0.05 * SR), mode="same"))
    thr = max(10 ** (-45 / 20), np.max(env50) * 10 ** (-28 / 20))
    active = env50 > thr
    # hold the duck ~0.2s either side so short gaps between words stay ducked
    active = signal.fftconvolve(active.astype(float), np.ones(int(0.4 * SR)), mode="same") > 0
    m_full = np.zeros(cast_len)
    vstart = int(CAST_PRE * SR)
    m_full[vstart:vstart + len(active)] = active[:max(0, min(len(active), cast_len - vstart))]
    # smooth gain transition ~0.35s
    kernel = signal.windows.hann(int(0.45 * SR))
    kernel /= kernel.sum()
    smooth = signal.fftconvolve(m_full, kernel, mode="same")
    smooth = np.clip(smooth / max(smooth.max(), 1e-9), 0.0, 1.0)
    gain = BED_OPEN_GAIN + (BED_DUCK_GAIN - BED_OPEN_GAIN) * smooth
    # fade music in at the head and out at the tail
    fi = int(1.2 * SR)
    fo = int(2.2 * SR)
    gain[:fi] *= 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fi))
    gain[-fo:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, fo))
    bed_stem = bed_seg * gain[:, None]
    cast = bed_stem.copy()
    cast[vstart:vstart + nar_len] += nar

    # measurements: bed under speech vs voice, bed open in intro/outro
    speech_idx = np.where(m_full > 0.5)[0]
    bed_under = db_rms(bed_stem[speech_idx]) if len(speech_idx) else float("nan")
    bed_open_idx = np.r_[0:int(CAST_PRE * SR), int(CAST_PRE * SR) + nar_len:cast_len]
    bed_open = db_rms(bed_stem[bed_open_idx])
    voice_stem_rms = db_rms(voice_trim)

    cpk = np.max(np.abs(cast))
    if cpk > PEAK_LIMIT:
        cast *= PEAK_LIMIT / cpk

    # 5. Write files
    panel_dir = ROOT / "panels" / panel_id
    nar_path = panel_dir / "narration.mp3"
    cast_path = panel_dir / "soundtrack.mp3"
    if write_files:
        write_mp3(nar, nar_path, bitrate="192k")
        write_mp3(cast, cast_path, bitrate="192k")
        nar_dur = ffprobe_duration(nar_path)
        cast_dur = ffprobe_duration(cast_path)
        levels = ffmpeg_levels(nar_path)
        cast_levels = ffmpeg_levels(cast_path)
    else:
        nar_dur = round(nar_len / SR, 2)
        cast_dur = round(cast_len / SR, 2)
        levels = {"mean_db": round(db_rms(nar), 2), "max_db": round(db_peak(nar), 2), "integrated_lufs": None}
        cast_levels = {"mean_db": round(db_rms(cast), 2), "max_db": round(db_peak(cast), 2), "integrated_lufs": None}

    # 6. Patch panel.json
    panel["narration"] = "narration.mp3"
    panel["narration_duration"] = nar_dur
    panel["cast_audio"] = "soundtrack.mp3"
    panel["cast_duration"] = cast_dur
    panel["sfx_cues"] = [{"t": c["t"], "sfx": c["sfx"],
                          **({"anchor": c["anchor"]} if c["anchor"] else {})} for c in resolved]
    if write_files:
        (panel_dir / "panel.json").write_text(json.dumps(panel, indent=2, ensure_ascii=False) + "\n")

    row = {
        "panel": panel_id,
        "title": panel.get("title", panel_id),
        "narration_duration": nar_dur,
        "cast_duration": cast_dur,
        "voice_rms_dbfs": round(voice_stem_rms, 2),
        "voice_peak_dbfs": round(voice_peak, 2),
        "narration_mean_db": levels["mean_db"],
        "narration_max_db": levels["max_db"],
        "narration_lufs": levels["integrated_lufs"],
        "cast_mean_db": cast_levels["mean_db"],
        "cast_max_db": cast_levels["max_db"],
        "cast_lufs": cast_levels["integrated_lufs"],
        "music_under_speech_dbfs": round(bed_under, 2),
        "music_open_dbfs": round(bed_open, 2),
        "music_below_voice_db": round(voice_stem_rms - bed_under, 2),
        "sfx_cues": len(resolved),
    }
    report.append(row)
    print(f"[{panel_id}] narration {nar_dur}s (voice {voice_s:.1f}s + {len(resolved)} cues), cast {cast_dur}s | "
          f"narration mean/max {levels['mean_db']}/{levels['max_db']} dB, LUFS {levels['integrated_lufs']} | "
          f"bed under speech {bed_under:.1f} dBFS ({voice_stem_rms - bed_under:.1f} dB below voice), open {bed_open:.1f} dBFS")


# ── R2 upload + live verification ───────────────────────────────────────────
def cf_token() -> str:
    return subprocess.check_output(["security", "find-generic-password", "-s", "eli/cloudflare-parkins-ai-token", "-w"], text=True).strip()


def r2_put(local: Path, key: str, token: str) -> None:
    cmd = ["npx", "wrangler", "r2", "object", "put", f"{R2_BUCKET}/{key}", "--file", str(local), "--remote"]
    res = subprocess.run(cmd, cwd=REPO, env={**os.environ, "CLOUDFLARE_API_TOKEN": token},
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"R2 put failed for {key}: {res.stderr[-500:]}")


def upload_all(items: list[tuple[Path, str]], workers: int = 4) -> None:
    token = cf_token()
    errors = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(r2_put, local, key, token): key for local, key in items}
        for fut in as_completed(futs):
            key = futs[fut]
            try:
                fut.result()
                print(f"  ↑ {key}")
            except Exception as exc:
                errors.append((key, str(exc)))
    if errors:
        for k, e in errors:
            print(f"  FAILED {k}: {e}")
        raise SystemExit(f"{len(errors)} upload(s) failed")


def verify_live(manifest: dict) -> bool:
    """Fetch live manifest + every uploaded asset; check status, size, audio."""
    headers = {"User-Agent": "Mozilla/5.0 (shantung-verify/1.0)"}
    code = manifest.get("entry_code", "")
    url = f"{WORKER}/api/walkthroughs/{WID}?code={urllib.parse.quote(code)}" if code else f"{WORKER}/api/walkthroughs/{WID}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        live = json.loads(r.read())
    ok = True
    print("\nLive verification:")
    if live.get("music") != manifest.get("music"):
        print(f"  WARN live manifest music={live.get('music')!r} expected {manifest.get('music')!r}")
        ok = False
    print(f"  manifest: music={live.get('music')} cast_baked={live.get('cast_baked')} panels={len(live.get('panels', []))}")
    targets = []
    targets.append(("music.mp3", f"{WORKER}/api/walkthroughs/{WID}/music", ROOT / "music.mp3", 0.0))
    tmpdir = Path(tempfile.mkdtemp(prefix="wt_verify_"))
    try:
        for p in manifest["panels"]:
            pid = p["id"]
            pj_path = ROOT / "panels" / pid / "panel.json"
            pj = json.loads(pj_path.read_text())
            for field, fn, expect_dur in (("narration", "narration.mp3", pj.get("narration_duration")),
                                          ("cast_audio", "soundtrack.mp3", pj.get("cast_duration"))):
                if pj.get(field) != fn:
                    print(f"  FAIL local panel {pid}: {field}={pj.get(field)!r}")
                    ok = False
                targets.append((f"{pid}/{fn}", f"{WORKER}/api/walkthroughs/{WID}/asset/{pid}/{fn}",
                                ROOT / "panels" / pid / fn, expect_dur))
            # live panel json matches
            with urllib.request.urlopen(urllib.request.Request(
                    f"{WORKER}/api/walkthroughs/{WID}/panels/{pid}?v={uuid4()}", headers=headers), timeout=30) as r:
                lp = json.loads(r.read())
            if lp.get("narration") != "narration.mp3" or lp.get("narration_duration") != pj.get("narration_duration"):
                print(f"  FAIL live panel.json {pid}: narration={lp.get('narration')} dur={lp.get('narration_duration')}")
                ok = False
        for label, u, local, expect_dur in targets:
            bust = f"{u}{'&' if '?' in u else '?'}v={uuid4()}"
            try:
                with urllib.request.urlopen(urllib.request.Request(bust, headers=headers), timeout=60) as r:
                    body = r.read()
                if r.status != 200 or len(body) != local.stat().st_size:
                    print(f"  FAIL {label}: HTTP {r.status}, {len(body)} B vs local {local.stat().st_size} B")
                    ok = False
                    continue
                tmp = tmpdir / "check.mp3"
                tmp.write_bytes(body)
                dur = ffprobe_duration(tmp)
                lv = ffmpeg_levels(tmp)
                if expect_dur and abs(dur - expect_dur) > 0.35:
                    print(f"  FAIL {label}: live duration {dur}s vs manifest {expect_dur}s")
                    ok = False
                elif lv["max_db"] is None or lv["max_db"] < -35:
                    print(f"  FAIL {label}: silent/too quiet (max {lv['max_db']} dB)")
                    ok = False
                else:
                    print(f"  ok {label}: 200, {len(body)} B, {dur}s, mean {lv['mean_db']} dB, max {lv['max_db']} dB")
            except Exception as exc:
                print(f"  FAIL {label}: {exc}")
                ok = False
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return ok


def uuid4() -> str:
    import uuid
    return uuid.uuid4().hex


def main():
    ap = argparse.ArgumentParser(description="Build and publish the Shantung soundtrack")
    ap.add_argument("--no-upload", action="store_true", help="Build local files only; do not upload")
    ap.add_argument("--verify-only", action="store_true", help="Only verify what is live")
    ap.add_argument("--no-write", action="store_true", help="Dry-run analysis without writing outputs")
    args = ap.parse_args()

    manifest_path = ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text())

    if args.verify_only:
        ok = verify_live(manifest)
        sys.exit(0 if ok else 1)

    for panel_id in [p["id"] for p in manifest["panels"]]:
        if panel_id not in CUES:
            raise SystemExit(f"No cue map for panel {panel_id}")

    ensure_sfx_assets(sorted(set(c["sfx"] for cl in CUES.values() for c in cl) |
                             {"water_loop", "wind_loop", "birds_loop"}))

    tmpdir = Path(tempfile.mkdtemp(prefix="wt_soundtrack_"))
    try:
        print("Loading SFX assets…")
        sfx = load_sfx_cache(tmpdir, sorted(set(c["sfx"] for cl in CUES.values() for c in cl) |
                                             {"water_loop", "wind_loop", "birds_loop"}))
        print("Building original music bed (this takes ~30s)…")
        bed = build_music_bed(sfx, ROOT / "music.mp3", cache=sfx)
        if db_peak(bed) > -0.1:
            raise SystemExit("music bed clipping")
        if not args.no_write:
            lv = ffmpeg_levels(ROOT / "music.mp3")
            print(f"  music.mp3: {ffprobe_duration(ROOT / 'music.mp3')}s, rms {db_rms(bed):.1f} dBFS, "
                  f"mean {lv['mean_db']} dB, max {lv['max_db']} dB, LUFS {lv['integrated_lufs']}")

        report = []
        for idx, p in enumerate(manifest["panels"]):
            pid = p["id"]
            pj_path = ROOT / "panels" / pid / "panel.json"
            pj = json.loads(pj_path.read_text())
            process_panel(pid, pj, idx, sfx, bed, tmpdir, report, write_files=not args.no_write)

        manifest["music"] = "music.mp3"
        if not args.no_write:
            # The soundtrack changed every panel's cast audio; clear cast_baked
            # before publishing so casting falls back to stills until prebake
            # has re-baked and verified every cast.mp4 below.
            if not args.no_upload:
                manifest.pop("cast_baked", None)
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
            (AUDIO / "loudness_report.json").write_text(json.dumps({
                "generated_by": "build_soundtrack.py",
                "voice_filter": VOICE_FILTER,
                "mix": {"bed_rms_target_dbfs": BED_RMS_TARGET, "bed_open_gain": BED_OPEN_GAIN,
                        "bed_duck_gain": BED_DUCK_GAIN, "peak_limit_dbfs": round(20 * math.log10(PEAK_LIMIT), 2),
                        "web_music_volume_open": 0.30, "web_music_volume_duck": 0.08},
                "music_file": {"lufs": ffmpeg_levels(ROOT / "music.mp3")["integrated_lufs"],
                               "mean_db": ffmpeg_levels(ROOT / "music.mp3")["mean_db"],
                               "max_db": ffmpeg_levels(ROOT / "music.mp3")["max_db"],
                               "duration": ffprobe_duration(ROOT / "music.mp3")},
                "panels": report,
            }, indent=2, ensure_ascii=False) + "\n")
            (AUDIO / "cue_map.json").write_text(json.dumps(CUES, indent=2, ensure_ascii=False) + "\n")

        if args.no_upload and not args.no_write:
            print("\nLocal build complete (--no-upload): skipping R2 upload.")
            return

        if not args.no_write:
            items = [(ROOT / "music.mp3", f"walkthroughs/{WID}/music.mp3"),
                     (manifest_path, f"walkthroughs/{WID}/manifest.json")]
            for p in manifest["panels"]:
                pid = p["id"]
                pd = ROOT / "panels" / pid
                items += [
                    (pd / "narration.mp3", f"walkthroughs/{WID}/panels/{pid}/narration.mp3"),
                    (pd / "soundtrack.mp3", f"walkthroughs/{WID}/panels/{pid}/soundtrack.mp3"),
                    (pd / "panel.json", f"walkthroughs/{WID}/panels/{pid}/panel.json"),
                ]
            print(f"\nUploading {len(items)} objects to R2…")
            upload_all(items, workers=4)
            if not verify_live(manifest):
                raise SystemExit("Live verification failed")
            print("\nBaking cast videos for the new soundtrack…")
            subprocess.run(
                [sys.executable, str(REPO / "prebake_cast.py"), "--walkthrough", WID],
                check=True, cwd=str(REPO),
            )
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
