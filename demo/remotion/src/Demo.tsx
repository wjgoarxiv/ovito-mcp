import React from "react";
import { AbsoluteFill, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

const BG = "#0e0b08";
const PANEL = "#141009";
const AMBER = "#f59e0b";
const ORANGE = "#fb923c";
const TEXT = "#ece6d0";
const DIM = "#9b8f7e";
const CYAN = "#06b6d4";
const RED = "#ef4444";
const MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace";
const SANS = "-apple-system, 'Segoe UI', Roboto, sans-serif";
const SPIN = 24;

const src = (dir: string, i: number) => staticFile(`${dir}/f${String(((i % SPIN) + SPIN) % SPIN).padStart(3, "0")}.png`);
const fade = (f: number, at: number, d = 8) => interpolate(f, [at, at + d], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

const Chip: React.FC<{ k: string; v: string; c?: string }> = ({ k, v, c }) => (
  <div style={{ background: PANEL, border: `1px solid ${AMBER}44`, borderRadius: 12, padding: "10px 16px", textAlign: "center", minWidth: 88 }}>
    <div style={{ fontFamily: MONO, fontSize: 13, color: DIM }}>{k}</div>
    <div style={{ fontFamily: MONO, fontSize: 26, fontWeight: 700, color: c || "#fff" }}>{v}</div>
  </div>
);

// Scene 1 — intro + prompt
const Intro: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const y = spring({ frame, fps, config: { damping: 200 }, from: 26, to: 0 });
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div style={{ opacity: fade(frame, 0), transform: `translateY(${y}px)`, textAlign: "center" }}>
        <div style={{ fontFamily: MONO, fontSize: 84, fontWeight: 700, color: "#fff", textShadow: `0 0 40px ${ORANGE}88` }}>ovito-mcp</div>
        <div style={{ fontFamily: SANS, fontSize: 26, color: DIM, marginTop: 10 }}>headless OVITO, driven by your LLM</div>
      </div>
      <div style={{ opacity: fade(frame, 14), marginTop: 44, maxWidth: 760, background: PANEL, border: `1px solid ${AMBER}44`, borderRadius: 18, padding: "20px 28px", fontFamily: SANS, fontSize: 27, color: TEXT }}>
        <span style={{ color: AMBER, fontFamily: MONO, fontSize: 18 }}>you ▸ </span>
        Identify the cages in this sII hydrate and render it.
      </div>
    </AbsoluteFill>
  );
};

// Scene 2 — MCP tool calls
const calls: [string, string][] = [
  ['create_session("sII_222_S2.gro")', "3264 atoms · 1088 waters"],
  ["identify_cages(method=\"trace\")", "192 cages"],
  ["render_cages(renderer=\"ospray\")", "Ortho · AO"],
];
const ToolCalls: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: 90 }}>
      <div style={{ fontFamily: SANS, fontSize: 20, color: DIM, marginBottom: 20, opacity: fade(frame, 0) }}>MCP tool calls → in-process OVITO</div>
      <div style={{ width: 900, background: "#141009", border: `1px solid ${AMBER}33`, borderRadius: 16, padding: "26px 30px", fontFamily: MONO }}>
        {calls.map(([call, res], i) => {
          const at = 4 + i * 7;
          const done = frame > at + 6;
          return (
            <div key={i} style={{ opacity: fade(frame, at), padding: "10px 0" }}>
              <div style={{ fontSize: 23, color: TEXT }}><span style={{ color: ORANGE }}>▸ </span>{call}</div>
              <div style={{ fontSize: 17, color: done ? "#5fd08a" : DIM, marginLeft: 22, marginTop: 4 }}>{done ? "✓ " : "· "}{res}</div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

// Scene 5 — outro
const Outro: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div style={{ textAlign: "center", opacity: fade(frame, 0) }}>
        <div style={{ fontFamily: MONO, fontSize: 62, fontWeight: 700, color: "#fff", textShadow: `0 0 30px ${ORANGE}88` }}>ovito-mcp</div>
        <div style={{ fontFamily: SANS, fontSize: 22, color: DIM, marginTop: 12 }}>headless · in-process · GROMACS / LAMMPS + hydrate cages</div>
        <div style={{ fontFamily: MONO, fontSize: 18, color: AMBER, marginTop: 16 }}>github.com/wjgoarxiv/ovito-mcp</div>
      </div>
    </AbsoluteFill>
  );
};

const Heading: React.FC<{ frame: number; kicker: string; title: string }> = ({ frame, kicker, title }) => (
  <div style={{ opacity: fade(frame, 1) }}>
    <div style={{ fontFamily: MONO, fontSize: 15, color: AMBER, letterSpacing: 1, textTransform: "uppercase" }}>{kicker}</div>
    <div style={{ fontFamily: SANS, fontSize: 38, fontWeight: 700, color: "#fff", marginTop: 6, lineHeight: 1.15 }}>{title}</div>
  </div>
);

export const Demo: React.FC = () => {
  return (
    <AbsoluteFill style={{ backgroundColor: BG }}>
      <Sequence durationInFrames={26}><Intro /></Sequence>

      <Sequence from={26} durationInFrames={22}><ToolCalls /></Sequence>

      <Sequence from={48} durationInFrames={30}>
        <SceneWrap dir="struct">
          {(f: number) => (
            <>
              <Heading frame={f} kicker="OVITO · headless" title="Renders it in-process" />
              <div style={{ fontFamily: SANS, fontSize: 20, color: DIM, lineHeight: 1.5, opacity: fade(f, 6) }}>
                Orthographic view · <span style={{ color: TEXT }}>OSPRay</span> ray-tracing with ambient occlusion — no GUI, no display.
              </div>
            </>
          )}
        </SceneWrap>
      </Sequence>

      <Sequence from={78} durationInFrames={38}>
        <SceneWrap dir="cages">
          {(f: number) => (
            <>
              <Heading frame={f} kicker="hydrate cages" title="Identified & color-coded" />
              <div style={{ display: "flex", gap: 10, opacity: fade(f, 6) }}>
                <Chip k="structure" v="sII" c={AMBER} />
                <Chip k="5¹²" v="128" c={CYAN} />
                <Chip k="5¹²6⁴" v="64" c={RED} />
                <Chip k="F4" v="0.965" />
              </div>
              <div style={{ fontFamily: MONO, fontSize: 17, color: DIM, opacity: fade(f, 12) }}>
                <span style={{ color: CYAN }}>●</span> 5¹² small &nbsp;&nbsp; <span style={{ color: RED }}>●</span> 5¹²6⁴ large
              </div>
            </>
          )}
        </SceneWrap>
      </Sequence>

      <Sequence from={116} durationInFrames={12}><Outro /></Sequence>
    </AbsoluteFill>
  );
};

// wraps Split so children get the local frame
const SceneWrap: React.FC<{ dir: string; children: (f: number) => React.ReactNode }> = ({ dir, children }) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ flexDirection: "row" }}>
      <div style={{ width: "42%", height: "100%", padding: "0 56px", display: "flex", flexDirection: "column", justifyContent: "center", gap: 20 }}>
        {children(frame)}
      </div>
      <div style={{ width: "58%", height: "100%", background: "#0f172a", display: "flex", alignItems: "center", justifyContent: "center" }}>
        <Img src={src(dir, frame)} style={{ width: "94%", height: "94%", objectFit: "contain", opacity: fade(frame, 0, 5) }} />
      </div>
    </AbsoluteFill>
  );
};
