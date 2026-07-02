# Demo — how `assets/demo.gif` is made

The demo GIF shows the OVITO-MCP pipeline on the real sII hydrate fixture, using **real engine
outputs** (real Tachyon renders + real cage counts), narrated with Remotion.

## 1. Generate the real OVITO frames + data
`gen_demo.py` drives the actual OVITO engine (the same code paths the MCP tools use):
- loads `examples/sII_222_S2.gro`, runs `identify_cages` / `classify_grade` / `order_parameters`,
- renders a 360° Tachyon turntable (30 frames) of the structure,
- renders a second turntable with each water colored by its per-molecule **F4** order parameter,
- writes `data.json` (cage counts, structure, confidence, F4/F3).

```bash
# needs the ovito venv (pip install ovito + this package)
python demo/gen_demo.py           # -> writes frames + data.json to the OUT dir set in the script
```
(Edit the `OUT` path in `gen_demo.py`; copy `spin/`, `f4/`, `data.json` into `demo/remotion/public/`.)

## 2. Render the narrated GIF with Remotion
```bash
cd demo/remotion
npm install
npx remotion render src/index.ts Demo out/demo.gif --codec=gif
# optional size trim:
gifsicle -O3 --lossy=100 --colors 160 --resize-width 480 out/demo.gif -o ../../assets/demo.gif
```

The composition (`src/Demo.tsx`) narrates: prompt → MCP tool calls → the real render turntable +
result card (sII · 5¹²×128 · 5¹²6⁴×64 · F4 0.965) → the F4-colored turntable → outro.

`node_modules/`, `public/` frames, and `out/` are git-ignored (regenerable).
