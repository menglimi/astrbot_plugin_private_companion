# Third-Party Notices

Third-party components retain their respective licenses. The project's
noncommercial terms apply to the project's own work. Consult the following
notices when distributing bundled components.

- Lucide and Feather icons. [ISC and MIT notices](pages/陪伴小屋/assets/LUCIDE-LICENSE.txt)
- Three.js and OrbitControls. [MIT license](pages/陪伴小屋/assets/THREE-LICENSE.txt) · [Renderer and font notices](pages/陪伴小屋/assets/NOTICE.txt)
- blivedm. [MIT license](astrbot_host/native_extensions/live/blivedm/LICENSE)
- Soullink Emotion. [MIT license](astrbot_host/native_extensions/live/vendor/soullink_emotion_engine/LICENSE)
- Huawei Health adapter. [Provenance](astrbot_host/huawei_health/NOTICE.md) · [MIT license](astrbot_host/huawei_health/vendor/LICENSE.tricy_huawei_health.txt)

This repository includes clean-room implementations and compact reference assets
compatible with third-party open-source audio specifications and libraries.

## 1. Compact Near-Field Binaural HRIR Asset (`astrbot_host/audio/hrir_sadie2_compact.npz`)

- **Bundled Asset Provenance**:
  The bundled `astrbot_host/audio/hrir_sadie2_compact.npz` file (`~15 KB`, 7 azimuths
  at `-90°, -45°, -20°, 0°, +20°, +45°, +90°`, 256 samples × 2 channels, float32 @
  48 kHz) is a **clean-room analytically synthesized** near-field HRIR table generated
  from standard published psychoacoustic equations (Woodworth–Schlosberg spherical-head
  ITD, Brown & Duda 1998 spherical-head diffraction ILD, near-field acoustic proximity,
  and minimum-phase pinna spectral shaping). No raw third-party audio recordings are
  redistributed inside the default `.npz` file.
- **SADIE II HRIR Database Compatibility & Attribution (CC-BY-4.0)**:
  The 7-angle compact schema and optional user-supplied `.sofa` / `.npz` override loader
  in `astrbot_host/audio/asmr_dsp.py` are designed for direct compatibility with the
  **SADIE II Database** (Spatial Audio for Domestic Interactive Entertainment II)
  published by the AudioLab, University of York:
  - **Source**: University of York AudioLab — SADIE II Database
    (<https://www.york.ac.uk/sadie-project/database.html>)
  - **License**: Creative Commons Attribution 4.0 International (**CC-BY-4.0**,
    <https://creativecommons.org/licenses/by/4.0/>)
  - **Citation**: C. Armstrong, L. Thresh, D. Murphy, and G. Kearney, "A Perceptual
    Evaluation of Individual and Non-Individual HRTFs: A Case Study of the SADIE II
    Database," *Applied Sciences*, vol. 8, no. 11, 2029, 2018.
  - Users who supply custom SADIE II `.sofa` or prebaked `.npz` HRIR overrides must
    preserve the CC-BY-4.0 attribution above when redistributing derived audio assets.

## 2. Algorithmic References & Runtime Dependencies

- **Google Binamix** (<https://github.com/google/binamix>, **Apache-2.0**):
  Referenced conceptually for overlap-add binaural convolution and smooth inter-frame
  azimuth interpolation architecture. All DSP code in `astrbot_host/audio/asmr_dsp.py`
  is an original clean-room implementation in NumPy.
- **NumPy** (<https://numpy.org/>, **BSD-3-Clause**):
  Used for FFT overlap-add convolution, near-field HRIR interpolation, dynamic
  sibilance attenuation fallback, and peak limiting.
- **FFmpeg** (<https://ffmpeg.org/>):
  Invoked exclusively as an external runtime subprocess over in-memory stdin/stdout
  pipes (`pipe:0` -> `pipe:1`) when present on the host; not bundled or statically
  linked. When FFmpeg is unavailable, the DSP pipeline falls back transparently to
  pure-NumPy mastering.

## 3. Conceptual Architecture Acknowledgments

- **MaiBot / MaiSaka** (<https://github.com/Mai-with-u/MaiBot>, **GPL-3.0**):
  Referenced strictly at the conceptual architecture level for group-chat social
  rhythm patterns (probabilistic view rhythm, turn-debt pacing, silent-interval
  check-ins, distance-weighted quoting, unified chatroom transcripts with short
  message aliases), standalone-vs-contextual jargon contrast filtering and
  automaton passive matching, vector-indexed expression-style recall, deferred
  tool discovery, rolling 5-bucket topic cards, and audience-scoped cross-window
  awareness streams. All code, data structures, and prompt wording in
  `companion_v2` and `astrbot_host` are original clean-room implementations; no
  GPL-3.0 source files or prompt templates are copied verbatim.

## YSM AI Engine

The Cottage uses the image analysis, Bedrock geometry builder, validator,
packaging and Blockbench export modules in `astrbot_host/ysm_engine/`.
Upstream revision [51ec9f5](https://github.com/chenx5452321/ysm-ai-engine/tree/51ec9f534fa2cb5a52d2dcadea39184a769bc21e).

```text
"THE BEER-WARE LICENSE" (Revision 42):
chenx5452321 wrote this file. As long as you retain this notice you
can do whatever you want with this stuff. If we meet some day, and you think
this stuff is worth it, you can buy me a beer in return.       chenx5452321
```

## 4. Physiological Homeostasis & Circadian Rhythm Acknowledgments (`companion_v2/role_work/life/homeostasis.py`)

- **Arcascope/circadian** (<https://github.com/Arcascope/circadian>, **MIT**):
  Referenced for Borbely Two-Process sleep/wake homeostatic time constants
  (`tau_w = 18.2 h`, `tau_s = 4.2 h`) and continuous exponential formulation
  used in the homeostasis energy reservoir (`compute_borbely_episode_pressure`).
  Implemented independently in pure Python `math` without `scipy`/`numpy`.
- **Morephine/feltstate** (<https://github.com/Morephine/feltstate>, **MIT**):
  Referenced for sampling-frequency-invariant closed-form analytic integration,
  interval-ownership (`last_arousal`) invariants across quiet spans, and read-only
  emotional trajectory (`tide`) modulation.
- **fenghua2006/emotion-engine** (<https://github.com/fenghua2006/emotion-engine>, **MIT**):
  Referenced for elastic half-life homeostatic relaxation (stronger pull at high
  deviation, analytically integrated via exact closed-form Riccati ODE in
  `homeostasis.py`) and pre-computed read-only cross-axis biasing to avoid
  same-tick feedback oscillation.
- **CrystalAI** (<https://github.com/igiagkiozis/CrystalAI>, **MIT**) &
  **big-brain** (<https://github.com/zkat/big-brain>, **Apache-2.0**):
  Referenced for continuous monotonic Utility AI response curves replacing hard
  step thresholds.
- **Published Academic Laws (Independent Mathematical Derivations)**:
  Borbély (1982) Two-Process sleep regulation; Hursh et al. (2004) SAFTE bimodal
  24h+12h circadian rhythm; Meijman & Mulder (1998) Effort-Recovery model;
  McEwen (1998) Allostatic Load (Eustress vs. Distress); Kaplan (1995) Attention
  Restoration Theory (ART); Butler & Randall (2013) Interpersonal Emotion
  Co-Regulation. All implementations in `companion_v2/role_work/life/` are
  original independent pure-Python implementations; zero GPL/AGPL code (such as `FIPS`, `SAFTEr`, or
  `MaiBot`) is copied or derived.
