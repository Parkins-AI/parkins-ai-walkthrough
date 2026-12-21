# Shantung — narration, music and sound design

The soundtrack for the `shantung-2026` walkthrough at <https://walkthrough.parkins.ai/shantung-2026> (entry code `BOSHED`, cover screen on). Everything here is original: narration is ElevenLabs Michelle directed with inline audio tags; the music is synthesized in `build_soundtrack.py`; the ambience and SFX stems are generated with the ElevenLabs sound-generation API from the prompts below. No copyrighted music or recordings are used.

## How it is put together

- **`narration.mp3` per panel** (web): trimmed and loudness-normalised narration with that panel's SFX cues mixed in at story beats (resolved from the ElevenLabs character alignment). This is the track the viewer plays as narration, so SFX travel with the voice and stay in sync on pause/restart.
- **`music.mp3`** (manifest `music`, served at `/api/walkthroughs/shantung-2026/music`): a single 160 s seamlessly loopable bed of river water, bare-tree wind, distant river birds and a sparse, warm piano/cello-strings/reed piece in D major (60 bpm, 8-bar progression, five evolving cycles). It is the original composition synthesised additively in `build_soundtrack.py` plus the generated ambience stems. The viewer's **♪ Music** button toggles it; it is **on by default**, starts on the first allowed user gesture (the cover's **Open the day** button, or any first tap/key), and is **ducked by JS** while local narration is playing (volume 0.30 open → 0.08 under speech, ~26 dB below the voice) and swells in pauses/between panels.
- **`soundtrack.mp3` per panel** (cast/TV): the narration+SFX track placed at 2.0 s over a bar-aligned slice of the bed, with sidechain-style ducking derived from the voice envelope (bed gain 0.62 open/lead/outro, 0.115 under speech, ~20–25 dB below the voice; 2.8 s outro). `prebake_cast.py` bakes this (`panel.cast_audio`) into each 600 s `cast.mp4`, so the TV gets narration + music + SFX even though the default Chromecast receiver plays one stream.
- **Panel JSON** carries `narration`, `narration_duration`, `cast_audio`, `cast_duration` and `sfx_cues` (`{t, sfx, anchor}`), so the cue sheet is machine-readable for future players.

## Narration — voice and direction

- Voice: ElevenLabs **Michelle — Northern Ireland** (`C92s6vssSLlabgIln1iY`).
- Model: **`eleven_v4`** (`generate_narration.py`; the API key in Keychain `eli/elevenlabs` permits `v3`, `v4`, `v4_turbo` and `v2.5`/`v2` models; v4 is the newest/most expressive and, like v3, performs inline audio tags as direction rather than reading them. Verified by transcription: tags are not spoken. Voice settings: `stability: 0.38` (more emotional range than the 0.5 default, still steady), `similarity_boost: 0.75`, `use_speaker_boost: true`; v4 uses only stability + similarity (style/speed are not supported by v4).
- Scripts live in `content/shantung-2026/panels/<id>/narration.txt` (authoring tree, gitignored) and are reproduced verbatim below. Per panel ~18–37 s (19 panels, 540 s of narration + SFX; cast mixes 24–43 s including music lead-in/out).
- 84 ElevenLabs direction tags across the 19 scripts (about 4–5 per panel; 1,439 spoken words total): scene/emotion tags (`[Warm, reflective narration]`, `[a touch wry]`, `[Softly, nostalgic]`, `[with a quiet smile]`, `[Dry, amused]`), delivery shifts (`[softly]`, `[quietly]`, `[whispering, tender]`, `[thoughtfully]`), `[pause]` beats and ellipses. Graham's own phrases are kept as spoken lines — the For Sale and Headquarters quotes, “Getting boshed about a bit by the current and the wind”, “Fancy houses”, “Challenging navigation”.

## Loudness (measured on the final MP3s with ffmpeg volumedetect / ebur128)

- `music.mp3`: 160 s, **-19.6 LUFS** integrated, mean -21.4 dB, max -5.4 dB.
- Narration normalisation chain: `highpass=f=65,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=180:makeup=3,loudnorm=I=-16:TP=-1.5:LRA=11`; then ~0.3 s pre-roll / 0.6 s post-roll, SFX cues mixed beneath the voice; peak ceiling −0.6 dBFS.
- Web bed in the viewer: bed is 0.30 volume when open and 0.08 under speech; with the bed at −19.6 LUFS that is about −30 LUFS open and −42 LUFS ducked against narration around −14 LUFS (≈26–28 dB below voice).
- Cast mix: bed under speech measured per panel **−43.2 to −37.6 dBFS**, **20.1 to 26.1 dB below** the voice stem; bed open (lead-in/outro) **−31.7 to −25.3 dBFS**.

| Panel | Narration | Cast | Voice RMS / peak (dBFS) | Narration mean / max (dB) | Narration LUFS | Music under speech (dBFS) | Below voice (dB) | Music open (dBFS) |
|---|---:|---:|---|---|---:|---:|---:|---:|
| 01-for-sale | 26.00 s | 30.80 s | -17.97 / -1.5 | -18.3 / -1.3 | -14.2 | -42.76 | 24.79 | -30.19 |
| 02-montmorency | 25.99 s | 30.79 s | -17.15 / -1.5 | -17.8 / -1.3 | -13.9 | -43.22 | 26.07 | -30.56 |
| 03-approaching-marlow-lock | 21.91 s | 26.71 s | -16.68 / -1.5 | -17.0 / -1.3 | -13.5 | -42.25 | 25.57 | -31.67 |
| 04-marlow-from-the-bank | 28.80 s | 33.60 s | -17.33 / -1.5 | -17.7 / -1.2 | -14.0 | -40.74 | 23.41 | -29.79 |
| 05-temple | 27.75 s | 32.55 s | -17.9 / -1.5 | -18.2 / -1.3 | -14.3 | -40.27 | 22.37 | -29.33 |
| 06-medmenham | 37.44 s | 42.24 s | -17.11 / -1.5 | -17.6 / -1.5 | -14.0 | -39.6 | 22.49 | -28.46 |
| 07-marsh-lock | 32.07 s | 36.87 s | -17.68 / -1.5 | -18.0 / -1.2 | -14.3 | -39.54 | 21.86 | -28.77 |
| 08-headquarters | 19.96 s | 24.76 s | -17.1 / -1.5 | -17.5 / -1.4 | -13.6 | -38.64 | 21.54 | -26.12 |
| 09-getting-boshed-about | 22.38 s | 27.18 s | -17.82 / -1.5 | -18.1 / -1.1 | -14.3 | -39.24 | 21.42 | -25.89 |
| 10-through-marsh-lock | 24.50 s | 29.30 s | -17.49 / -1.5 | -17.8 / -1.4 | -14.1 | -38.44 | 20.95 | -27.23 |
| 11-fancy-houses | 24.10 s | 28.90 s | -17.24 / -1.5 | -17.6 / -0.9 | -13.8 | -37.88 | 20.65 | -27.04 |
| 12-challenging-navigation | 19.30 s | 24.10 s | -17.61 / -1.5 | -18.0 / -1.1 | -14.2 | -37.71 | 20.1 | -25.25 |
| 13-her-story | 31.27 s | 36.07 s | -17.53 / -1.5 | -18.1 / -1.4 | -14.0 | -37.59 | 20.06 | -27.16 |
| 14-shiplake | 35.85 s | 40.65 s | -17.59 / -1.5 | -18.2 / -1.2 | -14.3 | -38.3 | 20.72 | -26.95 |
| 15-haines-365 | 36.15 s | 40.95 s | -17.41 / -1.5 | -18.1 / -1.2 | -13.9 | -38.07 | 20.66 | -28.26 |
| 16-lunch-aboard | 28.32 s | 33.12 s | -17.48 / -1.5 | -18.5 / -1.0 | -14.2 | -38.57 | 21.1 | -25.46 |
| 17-5318008 | 34.70 s | 39.50 s | -16.98 / -1.5 | -17.5 / -1.5 | -13.8 | -41.59 | 24.6 | -29.49 |
| 18-back-with-guy | 37.62 s | 42.42 s | -17.45 / -1.5 | -17.7 / -0.9 | -13.8 | -40.66 | 23.21 | -28.11 |
| 19-do-not-run-engines | 35.54 s | 40.34 s | -18.08 / -1.5 | -18.8 / -1.5 | -14.3 | -39.86 | 21.78 | -28.67 |

## Music bed — composition notes

- Key/tempo: D major / B minor, 60 bpm, 4/4, 8 bars (32 s) per cycle, five cycles = 160 s, tail folded back onto the head for a seamless loop.
- Harmony: `Dmaj9 | Bm7 | Gmaj7 | Asus4→A | D/F# | Em7 | Gmaj7 | A7sus4`.
- Instrumentation (all synthesized in `build_soundtrack.py` with numpy/scipy): felt piano (additive partials with slight inharmonicity, soft hammer thunk, sparse arpeggios + a 16-note melody in cycles 2–5), low string/cello pad with slow vibrato (enters from cycle 1), soft reed/accordion pad in cycles 4–5, convolution reverb from a synthetic stereo impulse response.
- Ambience layer (original ElevenLabs sound-generation stems, looped with equal-power crossfades): river water lapping against the hull, bare winter wind, distant gulls/river birds, at −35/−38/−39 dBFS RMS before the combined bed is normalised to −21 dBFS RMS.
- The cast mixes pick a bar-aligned offset into the bed per panel (`index × 8 s`), so each panel opens on a different part of the piece instead of restarting the same bar.

## SFX cue sheet

Anchors are exact phrases in the clean script (tags stripped); `build_soundtrack.py` resolves them against the ElevenLabs character alignment and places the SFX there. `t` is the resolved start in `narration.mp3`.

### 01-for-sale — For Sale
- `0.00s` **water_loop** · from start
- `0.25s` **creak** · from start
- `5.54s` **bird_call** · anchor “white hull”
- `10.06s` **birds_loop** · anchor “for sale sign”

### 02-montmorency — Montmorency
- `0.00s` **water_loop** · from start
- `2.30s` **bird_call** · anchor “montmorency”
- `6.86s` **oars** · anchor “three men”
- `21.84s` **creak** · anchor “reflections barely moving”

### 03-approaching-marlow-lock — Approaching Marlow Lock
- `0.15s` **engine_idle** · from start
- `0.00s` **water_loop** · from start
- `12.84s` **lock_gate** · anchor “lock landing is dead ahead”

### 04-marlow-from-the-bank — Marlow from the Bank
- `0.20s` **footsteps** · from start
- `0.00s` **water_loop** · from start
- `8.89s` **bell** · anchor “all saints”
- `14.04s` **oars** · anchor “rowers out”
- `18.76s` **bird_call** · anchor “small white cruiser”

### 05-temple — Temple
- `0.00s` **water_loop** · from start
- `4.09s` **kayak** · anchor “three kayakers”
- `7.81s` **wind_loop** · anchor “enamel sign”
- `22.43s` **engine_idle** · anchor “then shantung comes up”

### 06-medmenham — Medmenham
- `0.20s` **rain** · from start
- `0.00s` **water_loop** · from start
- `0.60s` **bird_call** · anchor “medmenham abbey”
- `13.10s` **wind_loop** · anchor “hellfire club”
- `34.09s` **rain** · anchor “rain spots the river”

### 07-marsh-lock — Marsh Lock
- `0.00s` **water_loop** · from start
- `1.33s` **bird_call** · anchor “blue sky”
- `10.45s` **wind_loop** · anchor “monkey puzzle tree”
- `26.05s` **footsteps** · anchor “long wooden bridge”

### 08-headquarters — Headquarters
- `0.15s` **picnic** · from start
- `0.00s` **birds_loop** · from start
- `0.00s` **water_loop** · from start
- `14.16s` **bell** · anchor “hot summer day”

### 09-getting-boshed-about — Getting Boshed About
- `0.15s` **engine_rev** · from start
- `0.00s` **water_loop** · from start
- `9.62s` **creak** · anchor “boshed about”
- `14.82s` **sluice** · anchor “run-off pushes”

### 10-through-marsh-lock — Through Marsh Lock
- `0.50s` **cormorant** · anchor “cormorant on the weir walkway”
- `0.00s` **birds_loop** · from start
- `0.00s` **water_loop** · from start
- `14.83s` **lock_gate** · anchor “in the lock”
- `19.62s` **engine_idle** · anchor “dad is up on the lockside”

### 11-fancy-houses — Fancy Houses
- `0.00s` **water_loop** · from start
- `0.00s` **birds_loop** · from start
- `7.66s` **wind_loop** · anchor “the grotto”
- `14.33s` **bell** · anchor “general conway”

### 12-challenging-navigation — Challenging Navigation
- `0.15s` **engine_rev** · from start
- `0.00s` **wind_loop** · from start
- `0.00s` **water_loop** · from start
- `14.14s` **bird_call** · anchor “sheet of glitter”

### 13-her-story — Her Story
- `0.15s` **boatyard** · from start
- `0.00s` **water_loop** · from start
- `16.22s` **picnic** · anchor “earls court boat show”
- `23.74s` **rope** · anchor “she became shantung”
- `26.62s` **engine_idle** · anchor “selling her a third time”

### 14-shiplake — Shiplake
- `0.00s` **water_loop** · from start
- `0.00s` **birds_loop** · from start
- `3.96s` **swan** · anchor “swan on the water”
- `9.91s` **lock_gate** · anchor “then shiplake lock”
- `17.88s` **train** · anchor “left full that day”
- `28.20s` **sluice** · anchor “emptied again”

### 15-haines-365 — Haines 365
- `0.00s` **water_loop** · from start
- `0.53s` **lock_gate** · anchor “her stern in the lock”
- `11.90s` **creak** · anchor “haines three sixty-five”
- `22.62s` **wind_loop** · anchor “plain-weave silk”
- `31.50s` **bird_call** · anchor “story for dad”

### 16-lunch-aboard — Lunch Aboard
- `0.15s` **cabin** · from start
- `0.00s` **water_loop** · from start
- `9.36s` **creak** · anchor “merry mince pies”
- `22.67s` **bird_call** · anchor “bird on the still water”

### 17-5318008 — 5318008
- `0.00s` **water_loop** · from start
- `0.00s` **wind_loop** · from start
- `17.75s` **calc** · anchor “pocket calculator”
- `24.91s` **bell** · anchor “danesfield”
- `30.55s` **creak** · anchor “tree had fallen down”

### 18-back-with-guy — Back with Guy
- `0.15s` **engine_idle** · from start
- `10.62s` **rope** · anchor “slides in beside”
- `0.00s` **water_loop** · from start
- `0.00s` **birds_loop** · from start
- `19.58s` **creak** · anchor “tied up”
- `31.98s` **bird_call** · anchor “back with guy now”

### 19-do-not-run-engines — Do Not Run Engines
- `0.10s` **engine_idle** · from start
- `0.00s` **water_loop** · from start
- `0.00s` **birds_loop** · from start
- `15.07s` **bottles** · anchor “beck's blue”
- `30.03s` **wind_loop** · anchor “still on the rail”
- `31.39s` **creak** · anchor “shantung.”

## SFX and ambience prompts (ElevenLabs sound-generation, generated once, original)

| Asset | Length | Prompt |
|---|---:|---|
| bell | 10 s | A single distant church bell tolling once across a river valley. Soft, reverberant, far away. No voices, no music. |
| bird_call | 10 s | A small water bird calling softly on a calm river in winter, single clear calls, quiet. No voices, no music. |
| birds_loop | 22 s | Distant gulls and occasional quiet winter river birds over a grey Thames, sparse, far away, calm ambience, no voices, no music. |
| boatyard | 10 s | A quiet boatyard workshop beside a river: faint distant clinking of tools, creaking wooden hulls, water lapping. No voices, no music. |
| bottles | 10 s | Two glass bottles set gently down onto a wooden table inside a boat cabin, soft clink, quiet. No voices, no music. |
| cabin | 10 s | Inside a small boat cabin, quiet: gentle water lapping outside, a paper sandwich wrapper rustling softly, a plastic tub lid opening. No voices, no music. |
| calc | 10 s | A few soft clicks of a pocket calculator keypad being pressed slowly, tiny electronic beep. Quiet, close. No voices, no music. |
| cormorant | 10 s | A large water bird shaking and ruffling its wings on a wooden riverside rail. Soft feather flutter. No voices, no music. |
| creak | 10 s | Gentle wooden boat creak and fender squeak as a cruiser settles against a mooring in calm water. Quiet. No voices, no music. |
| engine_idle | 10 s | A small marine diesel boat engine idling quietly at tickover, warm low chug, muffled from inside the cabin. Steady. No voices, no music. |
| engine_rev | 10 s | A small boat engine revving gently against a river current, then settling back to idle. No voices, no music. |
| footsteps | 10 s | Footsteps running along a dry gravel towpath in winter, steady rhythm. Close. No voices, no music. |
| kayak | 10 s | Three kayak paddles dipping softly in calm river water, gentle splashes. No voices, no music. |
| lock_gate | 10 s | An old steel canal lock gate closing slowly with a low metallic clunk and rumble, then water trickling. No voices, no music. |
| oars | 10 s | Rowing oars dipping and splashing rhythmically in a calm river, a sculling boat passing. No voices, no music. |
| picnic | 10 s | Distant families chatting and laughing at a summer riverside picnic across a lawn. Warm, far away, indistinct. No music. |
| rain | 10 s | Light rain pattering on a river and the roof of a small boat. Very gentle, sparse drizzle. No voices, no music. |
| rope | 10 s | A mooring rope thrown and coiled onto a wooden pontoon, soft thud and rope creak, fenders squeaking gently. No voices, no music. |
| sluice | 10 s | Lock sluice paddles opening and water rushing fast through a lock chamber, then gradually quietening. No voices, no music. |
| swan | 10 s | A swan flapping its wings and taking off from river water with splashes. No voices, no music. |
| swan_gentle | 10 s | A single mute swan gliding on calm river water, soft wing rustle and gentle ripples, quiet. No voices, no music. |
| train | 10 s | A distant passenger train crossing a railway bridge over a river, low gentle rumble and faint clatter. Far away. No voices, no music. |
| water_loop | 22 s | Calm river water gently lapping against a wooden boat hull, slow soft ripples, steady peaceful ambience, no voices, no music, no engines, no birds. |
| wind_loop | 22 s | Bare winter trees swaying gently in a cold breeze beside a river, soft steady wind, airy, no voices, no music, no birds. |

## Narration scripts (verbatim, including ElevenLabs direction)

### 01-for-sale — For Sale (69 spoken words)

```text
[Warm, reflective narration] Five to nine on the twentieth of December, and Shantung sits on her mooring. White hull, navy canopy, bare winter trees behind her… and a For Sale sign on the bow rail. [pause] [Softly] Dad — Trevor — takes her up the Thames today, to be sold. [thoughtful] As Graham says: only our last trip with us. I'm sure she's got a few years' life left yet. [quietly] Not her last trip. Ours.
```

### 02-montmorency — Montmorency (62 spoken words)

```text
[Amused, warm narration] Moored nearby is a cruiser called Montmorency, her name in pale blue on the transom. [with a quiet smile] The dog from Three Men in a Boat — on exactly the right river. Jerome's three men came up this same Thames, past Marlow, Medmenham and Henley. [softly] This morning the marina sits still under a pink-grey sky. Cruisers nose to nose on the pontoons… reflections barely moving.
```

### 03-approaching-marlow-lock — Approaching Marlow Lock (60 spoken words)

```text
[Measured, quietly absorbed narration] Under way, from behind the wheel. Grey water, a wide sky, fields on one bank and moored boats on the other… the compass steady in the middle of the frame. [pause] [Softly] By ten to ten, the lock landing is dead ahead: a long staging with its rail and posts. Tall white townhouses to the right; cottages and steps to the left.
```

### 04-marlow-from-the-bank — Marlow from the Bank (77 spoken words)

```text
[Warm narration] From the towpath now. Graham runs the bank alongside — day two thousand and twelve of the streak — watching for her from the shore. [gently] All Saints' spire, the white suspension bridge, a flat grey river. Rowers out on the water, a scull and a crew. [pause] [Softly] And under the bridge, a small white cruiser. Shantung. [thoughtfully] Tierney Clark built this bridge in eighteen thirty-two, then went on to Budapest. These are the only two of his still standing.
```

### 05-temple — Temple (71 spoken words)

```text
[Gentle, observant narration] The Temple footbridge arcs over the river, closed off, while three kayakers paddle towards it. By the lock, an old enamel sign on a picket fence: Temple to London, fifty-eight and a half miles. To Oxford, fifty-three. [pause] Beside it, a small plate: Flood mark, March nineteen forty-seven — the worst Thames flood of the century. [softly, brightening] Then Shantung comes up towards the lock, fenders out… Dad at the helm in his cap.
```

### 06-medmenham — Medmenham (96 spoken words)

```text
[Warm, storytelling narration] Medmenham Abbey on the far bank… long and white, with its arches, its stone gable, and a weeping willow above a lawn that runs down to the water. [a touch wry] In the seventeen fifties this was Sir Francis Dashwood's Hellfire Club — the Medmenham monks. Their motto, from Rabelais: do what you will. [pause] [Softly] Further on, among bare trees, a small stone shrine of a monument. It marks a lawsuit — eighteen ninety-nine, when the Court of Appeal upheld the public's right to the Medmenham ferry. [thoughtfully] A rare thing: a memorial to a court case. [quietly] Rain spots the river.
```

### 07-marsh-lock — Marsh Lock (95 spoken words)

```text
[Brighter, warm narration] By midday, blue sky. Marsh Lock house in cream, sash windows, a dark tiled roof and a big evergreen behind it. [with a smile] And there by the lock, a monkey puzzle tree, bright in the sun. A Chilean — its name comes from a remark, around eighteen fifty, that it would puzzle a monkey to climb it. [thoughtfully] Its family goes back to the age of the dinosaurs. [softly] The lock lies across the river from the towpath: out on a long wooden bridge, and back to the same bank. The only crossing of its kind on the Thames.
```

### 08-headquarters — Headquarters (47 spoken words)

```text
[Softly, nostalgic] Shantung comes up from Henley under a clear blue sky, the church tower behind her. [pause] [Warm, reflective] Running through Henley brings it all back. Richard's family, Katy's family, and his own family, as it was. [Slowly, tenderly] The hot summer day picnic, with all the families… and Shantung acting as headquarters.
```

### 09-getting-boshed-about — Getting Boshed About (63 spoken words)

```text
[Warm, slightly wry narration] Shantung edges towards Marsh Lock, white fenders hung either side, an orange lifebuoy on the far rail. [with a quiet smile] Graham puts it plainly: getting boshed about a bit by the current and the wind. [measured] The weir is taking a lot of water, and its run-off pushes across the lock approach, just where a boat has to line up. [softly] Then she's inside… and it's flat calm.
```

### 10-through-marsh-lock — Through Marsh Lock (72 spoken words)

```text
[Quiet, observant narration] A cormorant on the weir walkway, up on the mossy top rail, wings held wide to dry in the hazy light. [softly] Its feathers let some water in — enough to help it dive for fish, and enough that it must stand like this afterwards. [pause] [Warm] In the lock, Shantung sits against the wall, blue fenders down her side. Dad is up on the lockside, blue jacket and cap… the lock house behind him.
```

### 11-fancy-houses — Fancy Houses (64 spoken words)

```text
[Dry, amused] Fancy houses. [warm narration] Park Place, from the river: a white gabled boathouse on a green lawn… then the grotto, a brick arch set into the hillside, chalk above it and pollarded trees along the bank. [thoughtfully] General Conway bought the estate in seventeen fifty-two and filled the grounds with follies. In twenty eleven it sold for the highest price ever paid for a house in Britain.
```

### 12-challenging-navigation — Challenging Navigation (50 spoken words)

```text
[Wry, warm] Challenging navigation. [narrative] From the helm, straight into the low December sun. It blazes through the canopy and the spotted windscreen, and the river ahead is all glare. [pause] [Softly] A few minutes on, the water is a sheet of glitter… and a black-and-white timbered house stands silhouetted at the end of it.
```

### 13-her-story — Her Story (82 spoken words)

```text
[Warm, reflective narration] Val Wyatt Marine at Wargrave — est. eighteen forty-five. A big dark shed, boats up on stands, a slipway down to the water. [pause] [Thinking aloud] Passing here, her story comes out. In nineteen ninety-eight she was the display boat on the stand at the Earls Court Boat Show, and Guy Girling sold her straight off it to her first owner. [softly] Later, Guy sold her to Mum and Dad, and she became Shantung. [quietly] Now the same Guy is selling her a third time, from Caversham.
```

### 14-shiplake — Shiplake (92 spoken words)

```text
[Gentle narration] From the side deck, the Shiplake railway bridge ahead, and a swan on the water — white against blue, the bridge on its single pier beyond. [pause] [Warm] Then Shiplake Lock: the brick lock house, railings and yellow lines, the sun flaring low across the frame. [a touch wry] The locks had all been left full that day, and Dad soon found out why. A boat just ahead, going upstream, rose through each one and left it full behind her. [measured] So every lock had to be emptied again — sluices running — before Shantung could go in.
```

### 15-haines-365 — Haines 365 (89 spoken words)

```text
[Warm, admiring narration] Her stern in the lock: Shantung in black script, a bathing ladder, the teak-slatted platform, and a band of rainbow flare across the water. [softly] On her flank, the badge: Haines three sixty-five. [pause] [Thoughtfully] Her name is older than she is. Shantung is the old spelling of Shandong — the Chinese province whose name means east of the mountains — and a plain-weave silk from there, woven from uneven yarn. Its knots and thick places are called slubs. [with a smile] Which of the two she was named for… is a story for Dad.
```

### 16-lunch-aboard — Lunch Aboard (67 spoken words)

```text
[Warm, gently amused narration] Lunch in the cabin. A row of Tesco meal-deal sandwiches — egg and cress twice, chicken, bacon and lettuce among them — and a box of six Merry Mince Pies. [with a quiet smile] Beside them, the Sistema tub that held Charlotte's homemade mince pies from the night before. Mostly eaten by Dad. [softly] Out of the cabin window: a green field, reeds gone gold… and a bird on the still water.
```

### 17-5318008 — 5318008 (96 spoken words)

```text
[Softly, nostalgic narration] The big red-brick house on the hill at Shiplake, through bare winter trees from the river: tall chimneys, mullioned windows, an arched doorway, ivy climbing below. [thoughtfully] Mum used to work here, as bookkeeper. [warm, remembering] Graham went in with her one day, and wrote down all the words you could make on a pocket calculator — five three one eight double-oh eight. [with a quiet smile] The pool was icy cold. And when she picked him up from Danesfield, she was often late, because of the Henley Road. [softly] One time, a lot late… a tree had fallen down and blocked the road.
```

### 18-back-with-guy — Back with Guy (106 spoken words)

```text
[Warm, reflective narration] Just before half past two, at Thames and Kennet Marina in Caversham. Low winter sun across still water, and the long green sheds behind. [gently] Shantung slides in beside Four Winds, fenders out. Dad on the side deck with a line; a man in a white jacket on the pontoon takes it. [pause] [Softly] Then she is tied up… and quiet. [warm] Dad skippered her up from Marlow. Graham ran the towpath. [slowly, tenderly] Sold off the stand at Earls Court by Guy Girling in nineteen ninety-eight. Sold by Guy to Mum and Dad. Back with Guy now. [pause] Only our last trip with her. She has a few years in her yet.
```

### 19-do-not-run-engines — Do Not Run Engines (81 spoken words)

```text
[Soft, elegiac narration] Tied up at Caversham. The last lunch aboard. Dad on the blue saloon seat, still in his blue and black jacket, sailing-boat cushions beside him, low sun through the window. [pause] On the teak table, a bowl of sandwiches, two Beck's Blue… and a sign in careful capitals: Antifreeze in raw water cooling. Do not run engines. [slowly] She is winterised. The next person to start her engines will be someone else. [pause] [whispering, tender] In the heads, her towel is still on the rail. [softly] Shantung.
```

## Show pacing — pictures follow the narration, then auto-advance (2026-12-21)

Graham: "slow down the pictures to fit the narrative more and auto advance after the narration. Then it becomes a real show."

- **Picture cues.** Every panel with 2+ pictures carries `image_cues` (seconds in the `narration.mp3` timeline, one per image in `images[]` order) and `image_cue_anchors` (the script phrase that brings each picture in). `build_image_cues.py` resolves them from the ElevenLabs character alignment, calibrating the clock from the panel's anchored SFX cues so pictures and sound effects share one timeline; its map is saved to `audio/image_cue_map.json`. The viewer moves the picture when narration `currentTime` passes each cue; the last picture holds to the end (and auto-advance). Any other narrated walkthrough without cues spreads its pictures evenly over `narration_duration`; a silent panel falls back to a calm 9 s dwell instead of the old 5 s flip.
- **Cue map (hold in seconds):**

| Panel | Images | Cues (s) | Holds (s) |
|---|---:|---|---|
| 01-for-sale | 2 | 0.0, 14.5 | 14.5, 11.5 |
| 02-montmorency | 2 | 0.0, 15.79 | 15.79, 10.2 |
| 03-approaching-marlow-lock | 2 | 0.0, 12.68 | 12.68, 9.23 |
| 05-temple | 3 | 0.0, 7.41, 22.43 | 7.41, 15.02, 5.32 |
| 06-medmenham | 2 | 0.0, 21.26 | 21.26, 16.18 |
| 07-marsh-lock | 2 | 0.0, 10.45 | 10.45, 21.62 |
| 08-headquarters | 2 | 0.0, 6.64 | 6.64, 13.32 |
| 10-through-marsh-lock | 3 | 0.0, 4.38, 14.83 | 4.38, 10.45, 9.67 |
| 11-fancy-houses | 2 | 0.0, 7.42 | 7.42, 16.68 |
| 12-challenging-navigation | 2 | 0.0, 11.96 | 11.96, 7.34 |
| 13-her-story | 2 | 0.0, 10.51 | 10.51, 20.76 |
| 14-shiplake | 3 | 0.0, 5.48, 11.36 | 5.48, 5.88, 24.49 |
| 15-haines-365 | 4 | 0.0, 5.02, 9.9, 14.19 | 5.02, 4.88, 4.29, 21.96 |
| 16-lunch-aboard | 2 | 0.0, 18.05 | 18.05, 10.27 |
| 18-back-with-guy | 6 | 0.0, 4.94, 10.11, 13.9, 17.82, 21.8 | 4.94, 5.17, 3.79, 3.92, 3.98, 15.82 |
| 19-do-not-run-engines | 2 | 0.0, 28.27 | 28.27, 7.27 |

  Panels 04, 09 and 17 are single-picture panels and have no cue list. A manual dot tap or swipe takes over the picture for that panel.
- **Auto-advance (Show mode).** `Auto ✓` in the bottom dock (on by default, remembered per walkthrough in `localStorage['wt-auto-<wid>']`) advances to the next panel 2.6 s after the narration ends, so the music bed swells in the gap and carries straight into the next panel without restarting. Panel 19 ends with "The end — ↺ to listen again" and does not loop. Manual Next/Back/panel list, pausing, and turning Auto off all cancel a pending advance; turning Auto back on after a narration has ended advances after the gap. While casting, the phone drives the TV's queue on in the same way after `cast_duration`.
- **Cast clips.** `prebake_cast.py` now uses the same cue map: `image_cues` + 2.0 s cast lead-in (1 fps grid), with the last picture held to 600 s; uncued panels keep the fallback dwell (now 9 s). Bake stamp `castbake-v5`; all 19 Shantung clips re-baked and verified.

## Pipeline / rebuild

```bash
# 1. narration takes from narration.txt (Eleven v4, Michelle), raw + alignment only:
python3 generate_narration.py --walkthrough shantung-2026 --raw-dir content/shantung-2026/audio/narration_raw
# 2. music bed + narration/SFX mixes + cast mixes, patch panel/manifest, upload + verify live:
path/to/venv/bin/python build_soundtrack.py          # needs numpy + scipy; --no-upload for local only
# 3. resolve the picture cue map into panel.json (+ upload panel.json with --upload):
python3 build_image_cues.py --upload
# 4. re-bake cast.mp4 from panel.cast_audio and set manifest.cast_baked:
python3 prebake_cast.py --walkthrough shantung-2026 --jobs 3
# 5. deploy viewer/Worker changes and verify served index.html:
bin/deploy.sh production
```

The viewer changes for this work: `#music-btn`/`musEl` now loop the bed, auto-start on the first gesture (including the cover's Open the day), duck under narration via `musicTick()`, pause while casting, and use `cast_duration` for the cast Next cue; `prebake_cast.py` prefers `panel.cast_audio`. `sw.js` cache bumped to `walkthrough-v6`.
