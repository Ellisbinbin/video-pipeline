# video-pipeline

[中文](README.md) | English

An AI explainer-video production pipeline: a single source of truth for the script, per-line IDs, incremental rework, programmatic visual templates, local open-source voiceover, subtitles straight from the script, and delivery QA.

The model is a virtual crew — writer, art, camera, continuity, editing, and finishing each own their part, while the creator sits in the director's chair and only nods four times: topic, visual direction, storyboard (script), and final cut.

## Core capabilities

- **Script as source of truth**: YAML with a unique ID per line, including visual type, sources, terminology, and review status (QA fails while unverified items remain)
- **Incremental rework**: per-line content hashes cache voiceover and visual segments, so editing one line only re-renders that line (measured: 13.4s for one line vs 80.5s full rebuild)
- **Visual templates**: title / statement / flow diagram / comparison chart, rendered parametrically with PIL; all text is typeset programmatically
- **Three themes**: A light academic / B dark cinematic / C flat chart, with at most 4 semantic colors
- **Effects modes**: `--fx` restrained motion (push-in, parallax, particles, transitions); `--fx2` strong visual demonstration (kinetic type, demo storyboards, wipe transitions)
- **Voiceover**: local CPU synthesis with Piper (piper-tts is GPL-3.0-or-later; the voice model's license is unverified — see THIRD_PARTY_NOTICES.md), with a pronunciation dictionary and number reading rules; per-line re-synthesis, replaceable backend
- **Subtitles**: generated directly from the script, burned in + SRT, semantic line breaks, size/safe-area per readability standards
- **Delivery QA**: encoding (yuv420p, limited range), loudness (-14±1 LUFS), contrast, Simplified Chinese glyph check, unverified-item check, AI-content labeling reminder

## Visual Intelligence (`vi/`)

A cross-media visual-creation layer built on top of the pipeline (reviewed through gates G0–G6; 206 tests passing):

- **Knowledge base**: 24 knowledge cards split into hard rules / advisory / style choices, with source and license ledgers; retrieval is evaluated honestly (top-1 54%, top-3 68% on the current set — reported, not rounded up)
- **Graphic design**: an editable Design IR (JSON) renders to SVG/HTML; hard-constraint checks cover required text, overflow (geometric and typographic), WCAG contrast with PASS/FAIL/UNKNOWN states, and output safety (injection filtering); editing one layer leaves the rest untouched
- **Image workflow**: observable metrics only (histogram, dominant colors, sharpness, noise estimate — explicitly not aesthetic judgment) plus a reversible edit chain (crop/exposure/contrast/saturation) replayed from the untouched original
- **Video timeline**: narration segments, shots, and timeline are decoupled objects with many-to-many mapping; plan/script conversion preserves narration text verbatim; checks block gaps, missing assets, and subtitle misalignment
- **Real rendering**: timelines render through ffmpeg (image slow-zoom, video clip trimming, burned subtitles, yuv420p output) with per-shot hash caching, so changing one shot re-renders only that shot
- **Preference learning**: pairwise choices become per-domain weights with three confidence states (insufficient / provisional / supported); below the sample threshold it refuses to recommend rather than guess

Honest limits: hard-cut transitions only, no word-level subtitle alignment, aesthetic judgment is rule-assisted rather than expert-level, the voice model's license is unverified, and knowledge retrieval has no no-answer evaluation yet. Examples: `examples/vi-invitation/`, `examples/vi-image/`, `examples/vi-timeline/`, `examples/vi-render/`.

## Usage

```bash
python3 vp.py build <project-dir>          # incremental build (only changed lines re-render)
python3 vp.py build <project-dir> --force  # full rebuild
python3 vp.py build <project-dir> --fx     # restrained effects
python3 vp.py build <project-dir> --fx2    # strong effects
python3 vp.py qa <project-dir>             # delivery QA
python3 vp.py directions <project-dir> <out-dir>  # three visual-direction samples
python3 vp.py direct <plan.yaml> <project-dir>     # director plan -> script.yaml + review checklist (no auto-render)
python3 vp.py direct --check <plan.yaml>        # validate conversion only
python3 vp.py review <project-dir> --approve       # controlled approval (sole entry point for review-state changes, writes a conversion log)
```

Director layer (Phase 4 prototype, `director.py`): a structured `plan.yaml` (topic/audience/duration/aspect/style/purpose + structure/narration/storyboard/shot descriptions/asset requirements) is schema-validated, converted to `script.yaml`, and given a human review checklist. Converted scripts always start as pending review (a plan's self-reported status is ignored); after controlled approval via `review --approve`, run `build` manually. QA verifies the review conversion log. See `examples/director-demo/`. The AI planner interface is an abstraction (a local rule-based example implementation); no real external API is connected.

A project directory holds `script.yaml`; start with the neutral example `examples/basic/` (four generic scene types + fx — copy it and change the copy). Output lands in `<project>/out/`.

Optional config (inside `meta`): `output: "9:16"|"16:9"|"1:1"` aspect ratio (default 9:16; non-vertical formats are letterboxed, not cropped); `theme_custom: {accent: "#RRGGBB"}` theme color override; `fonts: {bold: path, regular: path}` explicit fonts (or env vars `VP_FONT_BOLD`/`VP_FONT_REGULAR`; by default common paths are auto-detected on all three platforms).

Examples: `examples/basic/` is the neutral starter; `examples/demo`, `demo2`, and `demo2-fx2` are legacy examples (demo2-fx2 uses legacy topic-specific storyboards rendered via `legacy_content` compatibility — do not use for new projects).

## Dependencies

- Python 3.12+, ffmpeg
- `pip install piper-tts pillow pyyaml` (the zh_CN-huayan-medium voice model must be downloaded separately into `models/`; it is not distributed with this repo)
- Noto Sans CJK font (the SC Simplified face must be selected; glyph identity is asserted before rendering)

## Notes

The plugin owns the pipeline and the delivery floor, not the creative work itself: demonstration devices, metaphors, and storyboard design still require the creator's judgment. The basis for encoded aesthetic standards is in SKILL.md (tier A hard-coded / tier B conventional defaults / tier C not adopted).

## License

MIT
