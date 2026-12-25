#!/usr/bin/env python3
"""Generate ElevenLabs narration MP3s for walkthrough panels and upload to R2.

Usage:
    python3 generate_narration.py [--walkthrough <id>] [--panel <id>]
    python3 generate_narration.py --walkthrough shantung-2026 --raw-dir <dir>

Defaults to the computing-heroes walkthrough. For each panel it reads, in order:
  1. `narration.txt` in the panel folder (the authored script, including any
     ElevenLabs delivery direction in [square brackets]);
  2. `narration_text` in panel.json;
  3. `body` in panel.json (the original fallback).

It synthesises with ElevenLabs voice Michelle (C92s6vssSLlabgIln1iY) using the
expressive Eleven v4 model, which reads inline audio tags such as
`[softly]`, `[pause]`, `[thoughtful]` as performance direction. It writes the
MP3 (and a timestamp alignment .json) to --out-dir, gets duration via ffprobe,
uploads to R2, and patches narration + narration_duration into the local
panel.json.

`--raw-dir <dir>` stops after synthesis: it writes `<panel>.mp3` and
`<panel>.json` into <dir> and touches neither R2 nor panel.json. The Shantung
soundtrack build (build_soundtrack.py) uses this to mix SFX and the music bed
before publishing the final tracks.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.request
import urllib.error
from pathlib import Path

# ── Config ──────────────────────────────────────────────────────────────────

VOICE_ID = "C92s6vssSLlabgIln1iY"
# Eleven v4: expressive, supports inline audio tags; voice settings are
# stability + similarity_boost (+ speaker boost). style/speed are ignored by v4.
MODEL_ID = "eleven_v4"
STABILITY = 0.38          # lower than default 0.5: more emotional range, still steady
SIMILARITY_BOOST = 0.75
USE_SPEAKER_BOOST = True

api_key_cache: str | None = None


def api_key() -> str:
    global api_key_cache
    if api_key_cache is None:
        api_key_cache = subprocess.check_output(
            ["security", "find-generic-password", "-s", "eli/elevenlabs", "-w"],
            text=True,
        ).strip()
    return api_key_cache


REPO_ROOT = Path(__file__).parent
DEMO_ROOT = REPO_ROOT / "demo"
CONTENT_ROOT = REPO_ROOT / "content"
OUT_DIR = Path("/tmp/walkthrough-narration")
R2_BUCKET = "parkins-ai-walkthroughs"


def elevenlabs_url(model_id: str = MODEL_ID) -> str:
    return f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/with-timestamps"


def walkthrough_root(wid: str) -> Path:
    """Where a walkthrough's authoring tree lives.

    Older demo walkthroughs live under demo/; the live trip walkthroughs
    (Shantung and the rest of content/) live under content/. Look in both so
    narration generation works for a current walkthrough as well as a demo.
    """
    for root in (CONTENT_ROOT, DEMO_ROOT):
        if (root / wid).is_dir():
            return root / wid
    raise SystemExit(f"No authoring tree for '{wid}' under content/ or demo/.")


def narration_text(panel_dir: Path, panel: dict) -> str:
    """The text to send to ElevenLabs for a panel."""
    script = panel_dir / "narration.txt"
    if script.is_file():
        text = script.read_text().strip()
        if text:
            return text
    text = (panel.get("narration_text") or "").strip()
    if text:
        return text
    return (panel.get("body") or "").strip()


def synthesise(text: str, out_path: Path, alignment_path: Path | None = None,
               model_id: str = MODEL_ID, stability: float = STABILITY,
               similarity: float = SIMILARITY_BOOST) -> None:
    """Call ElevenLabs TTS (with timestamps) and write MP3 to out_path.

    The alignment JSON (character/word timings) is saved next to the MP3 when
    alignment_path is given; the soundtrack build uses it to place SFX cues on
    the beats in the script.
    """
    payload = json.dumps({
        "text": text,
        "model_id": model_id,
        "voice_settings": {
            "stability": stability,
            "similarity_boost": similarity,
            "use_speaker_boost": USE_SPEAKER_BOOST,
        },
    }).encode()

    req = urllib.request.Request(
        elevenlabs_url(model_id),
        data=payload,
        headers={
            "xi-api-key": api_key(),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    print(f"  Calling ElevenLabs ({model_id}, stability {stability}) for {out_path.name}…", end=" ", flush=True)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:400]
        raise SystemExit(f"ElevenLabs HTTP {exc.code}: {body}")

    audio = base64.b64decode(data["audio_base64"])
    if not audio:
        raise SystemExit("ElevenLabs returned empty audio")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(audio)
    if alignment_path is not None:
        alignment = {
            "model_id": model_id,
            "stability": stability,
            "similarity_boost": similarity,
            "text": text,
            "alignment": data.get("alignment"),
            "normalized_alignment": data.get("normalized_alignment"),
        }
        alignment_path.write_text(json.dumps(alignment, indent=2, ensure_ascii=False) + "\n")
    dur = get_duration(out_path)
    print(f"done ({dur}s)")


def get_duration(mp3: Path) -> float:
    """Return audio duration in seconds via ffprobe."""
    try:
        result = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(mp3),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return round(float(result), 2)
    except Exception:
        return 0.0


def get_cf_token() -> str:
    token = subprocess.check_output(
        ["security", "find-generic-password", "-s", "eli/cloudflare-parkins-ai-token", "-w"],
        text=True,
    ).strip()
    if not token:
        raise RuntimeError("Cloudflare API token not found in keychain at eli/cloudflare-parkins-ai-token")
    return token


def r2_upload(local: Path, r2_key: str) -> None:
    """Upload a file to R2 via wrangler."""
    cmd = (
        f'npx wrangler r2 object put "{R2_BUCKET}/{r2_key}"'
        f" --file {local} --remote"
    )
    env = {**os.environ, "CLOUDFLARE_API_TOKEN": get_cf_token()}
    print(f"  Uploading to r2://{R2_BUCKET}/{r2_key}…", end=" ", flush=True)
    subprocess.check_call(cmd, shell=True, cwd=REPO_ROOT, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    print("done")


def process_panel(walkthrough_id: str, panel_id: str, out_dir: Path | None = None,
                  raw_dir: Path | None = None, model_id: str = MODEL_ID,
                  stability: float = STABILITY) -> bool:
    panel_dir = walkthrough_root(walkthrough_id) / "panels" / panel_id
    panel_json_path = panel_dir / "panel.json"

    with open(panel_json_path) as f:
        panel = json.load(f)

    text = narration_text(panel_dir, panel)
    if not text:
        print(f"  [{panel_id}] No narration text — skipping.")
        return False

    target_dir = raw_dir if raw_dir is not None else (out_dir or OUT_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    mp3_path = target_dir / f"{panel_id}.mp3"
    align_path = target_dir / f"{panel_id}.json"

    print(f"\n[{panel_id}] {panel.get('title', panel_id)}")
    synthesise(text, mp3_path, align_path, model_id=model_id, stability=stability)

    if raw_dir is not None:
        return False

    duration = get_duration(mp3_path)
    print(f"  Duration: {duration}s")

    r2_key = f"walkthroughs/{walkthrough_id}/panels/{panel_id}/narration.mp3"
    r2_upload(mp3_path, r2_key)

    # Patch narration info into local panel.json
    panel["narration"] = "narration.mp3"
    panel["narration_duration"] = duration
    with open(panel_json_path, "w") as f:
        json.dump(panel, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"  Updated {panel_json_path.name} with narration_duration={duration}")

    # Also upload updated panel.json to R2
    r2_json_key = f"walkthroughs/{walkthrough_id}/panels/{panel_id}/panel.json"
    r2_upload(panel_json_path, r2_json_key)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--walkthrough", default="computing-heroes")
    parser.add_argument("--panel", default=None, help="Single panel ID, or all if omitted")
    parser.add_argument("--out-dir", default=None, help="Where to write MP3s (default /tmp/walkthrough-narration)")
    parser.add_argument("--raw-dir", default=None,
                        help="Synthesis only: write <panel>.mp3/.json here; no upload, no panel.json patch")
    parser.add_argument("--model", default=MODEL_ID)
    parser.add_argument("--stability", type=float, default=STABILITY)
    args = parser.parse_args()

    wid = args.walkthrough
    manifest_path = walkthrough_root(wid) / "manifest.json"
    with open(manifest_path) as f:
        manifest = json.load(f)

    panels = manifest["panels"]
    if args.panel:
        panels = [p for p in panels if p["id"] == args.panel]
        if not panels:
            print(f"Panel '{args.panel}' not found in manifest.")
            sys.exit(1)

    print(f"Generating narration for {len(panels)} panels in '{wid}'…")
    updated: list[str] = []
    for p in panels:
        if process_panel(wid, p["id"], Path(args.out_dir) if args.out_dir else None,
                         Path(args.raw_dir) if args.raw_dir else None,
                         model_id=args.model, stability=args.stability):
            updated.append(p["id"])

    print("\nAll panels done.")

    # The narration changed these panels, so their baked cast clips are stale.
    # Re-bake them now; prebake also re-audits the walkthrough's cast_baked flag.
    if updated:
        print(f"\nBaking cast videos for {len(updated)} updated panel(s)…")
        cmd = [sys.executable, str(REPO_ROOT / "prebake_cast.py"), "--walkthrough", wid]
        for pid in updated:
            cmd += ["--panel", pid]
        subprocess.run(cmd, check=True, cwd=str(REPO_ROOT))


if __name__ == "__main__":
    main()
