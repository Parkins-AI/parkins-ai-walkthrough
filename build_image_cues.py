#!/usr/bin/env python3
"""Resolve the Shantung per-panel image cue map from the narration alignments.

Each panel's `image_cues` is a list of times (seconds, in the same timeline as
`narration.mp3`: 0.30 s pre-roll + trimmed voice) at which the matching picture
in `images[]` comes on screen. The first cue is always 0.0; the last picture is
held until the narration ends (and the viewer then auto-advances).

Anchors are exact phrases in the cleaned script (ElevenLabs [audio tags]
stripped). The alignment-to-narration offset is derived per panel from an
existing anchored SFX cue (`sfx_cues[].anchor` / `t`), so the image cues and the
SFX cues share one clock.

Usage:
    python3 build_image_cues.py            # write panel.json + image_cue_map.json
    python3 build_image_cues.py --upload   # also upload updated panel.json to R2
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parent
ROOT = REPO / "content" / "shantung-2026"
AUDIO = ROOT / "audio"
RAW = AUDIO / "narration_raw"
R2_BUCKET = "parkins-ai-walkthroughs"

# One entry per image, in `images[]` order. None (first image) = 0.0 s; every
# later entry is the phrase in the narration where that picture takes over.
IMAGE_ANCHORS: dict[str, list[str | None]] = {
    "01-for-sale": [None, "takes her up the Thames"],
    "02-montmorency": [None, "This morning the marina sits still"],
    "03-approaching-marlow-lock": [None, "the lock landing is dead ahead"],
    "04-marlow-from-the-bank": [None],
    "05-temple": [None, "an old enamel sign", "Then Shantung comes up towards the lock"],
    "06-medmenham": [None, "a small stone shrine of a monument"],
    "07-marsh-lock": [None, "monkey puzzle tree"],
    "08-headquarters": [None, "Running through Henley"],
    "09-getting-boshed-about": [None],
    "10-through-marsh-lock": [None, "wings held wide to dry", "In the lock, Shantung sits against the wall"],
    "11-fancy-houses": [None, "then the grotto"],
    "12-challenging-navigation": [None, "A few minutes on"],
    "13-her-story": [None, "Passing here, her story comes out"],
    "14-shiplake": [None, "white against blue", "the brick lock house"],
    "15-haines-365": [None, "the teak-slatted platform", "On her flank", "Her name is older"],
    "16-lunch-aboard": [None, "Out of the cabin window"],
    "17-5318008": [None],
    "18-back-with-guy": [None, "Low winter sun", "Shantung slides in beside Four Winds",
                          "Dad on the side deck with a line", "takes it", "Dad skippered her up"],
    "19-do-not-run-engines": [None, "In the heads, her towel"],
}


def clean_text_and_times(alignment: dict) -> tuple[str, list[float]]:
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    out_chars: list[str] = []
    out_starts: list[float] = []
    depth = 0
    for c, s in zip(chars, starts):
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
    return "".join(out_chars), out_starts


def cf_token() -> str:
    return subprocess.check_output(
        ["security", "find-generic-password", "-s", "eli/cloudflare-parkins-ai-token", "-w"],
        text=True,
    ).strip()


def r2_put(local: Path, key: str, token: str) -> None:
    cmd = ["npx", "wrangler", "r2", "object", "put", f"{R2_BUCKET}/{key}",
           "--file", str(local), "--remote"]
    res = subprocess.run(cmd, cwd=REPO, env={**os.environ, "CLOUDFLARE_API_TOKEN": token},
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"R2 put failed for {key}: {res.stderr[-500:]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--upload", action="store_true")
    args = ap.parse_args()

    manifest = json.loads((ROOT / "manifest.json").read_text())
    order = [p["id"] for p in manifest["panels"]]
    missing = [pid for pid in order if pid not in IMAGE_ANCHORS]
    if missing:
        raise SystemExit(f"No image anchor map for: {missing}")

    cue_map: dict[str, dict] = {}
    to_upload: list[Path] = []
    for pid in order:
        pdir = ROOT / "panels" / pid
        pj_path = pdir / "panel.json"
        panel = json.loads(pj_path.read_text())
        images = panel.get("images") or ([panel["image"]] if panel.get("image") else [])
        anchors = IMAGE_ANCHORS[pid]
        if len(anchors) != len(images):
            raise SystemExit(f"[{pid}] {len(anchors)} anchors vs {len(images)} images")
        if len(images) == 1:
            # Single-picture panel: nothing to rotate; leave it alone.
            cue_map[pid] = {"images": images, "image_cues": [0.0], "image_cue_anchors": [None]}
            continue

        align_raw = json.loads((RAW / f"{pid}.json").read_text())["alignment"]
        text, starts = clean_text_and_times(align_raw)

        def t_raw(phrase: str) -> float:
            i = text.lower().find(phrase.lower())
            if i < 0:
                raise SystemExit(f"[{pid}] anchor phrase not found: {phrase!r}")
            return float(starts[i])

        # Calibrate alignment time -> narration.mp3 timeline from an anchored
        # SFX cue already resolved by build_soundtrack.py.
        offset = None
        for c in panel.get("sfx_cues", []):
            if c.get("anchor"):
                offset = float(c["t"]) - t_raw(c["anchor"])
                break
        if offset is None:
            # Even-spread fallback if a panel has no anchored SFX cue.
            dur = float(panel.get("narration_duration") or 0)
            cues = [round(dur * k / len(images), 2) for k in range(len(images))]
            offset = 0.0
        else:
            cues = [0.0] + [round(max(0.0, t_raw(a) + offset), 2) for a in anchors[1:] if a]

        # Guarantee a calm minimum dwell, never a flicker.
        for k in range(1, len(cues)):
            if cues[k] < cues[k - 1] + 3.0:
                cues[k] = round(cues[k - 1] + 3.0, 2)

        panel["image_cues"] = cues
        panel["image_cue_anchors"] = anchors
        pj_path.write_text(json.dumps(panel, indent=2, ensure_ascii=False) + "\n")
        to_upload.append(pj_path)
        cue_map[pid] = {"images": images, "image_cues": cues, "image_cue_anchors": anchors}
        holds = [round(cues[k + 1] - cues[k], 2) for k in range(len(cues) - 1)]
        holds.append(round(float(panel.get("narration_duration") or 0) - cues[-1], 2))
        print(f"[{pid}] cues={cues} holds={holds}")

    (AUDIO / "image_cue_map.json").write_text(json.dumps(cue_map, indent=2, ensure_ascii=False) + "\n")
    print(f"\nWrote {AUDIO / 'image_cue_map.json'}")

    if args.upload:
        token = cf_token()
        items = [(p, f"walkthroughs/shantung-2026/panels/{p.parent.name}/panel.json") for p in to_upload]
        errors = []
        with ThreadPoolExecutor(max_workers=4) as pool:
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
            return 1
        print(f"Uploaded {len(items)} panel.json files to R2.")
        # The picture timing changed, so these panels' baked cast clips are
        # stale. Re-bake them now; prebake keeps manifest.cast_baked truthful.
        updated = [p.parent.name for p in to_upload]
        if updated:
            print(f"\nBaking cast videos for {len(updated)} updated panel(s)…")
            cmd = [sys.executable, str(REPO / "prebake_cast.py"), "--walkthrough", "shantung-2026"]
            for pid in updated:
                cmd += ["--panel", pid]
            subprocess.run(cmd, check=True, cwd=str(REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main())
