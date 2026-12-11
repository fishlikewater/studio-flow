import React from "react";
import { useCurrentFrame } from "remotion";
import { mulberry32 } from "./seed";

export const Ambient: React.FC<{
  paper?: string;
  particles?: number;
  accent?: string;
  seed?: number;
  vignette?: number;
}> = ({ paper = "#f4ecd9", particles = 36, accent = "#c9a227", seed = 42, vignette = 0.18 }) => {
  const frame = useCurrentFrame();
  const rand = React.useMemo(() => mulberry32(seed), [seed]);
  const dots = React.useMemo(
    () =>
      Array.from({ length: particles }, () => ({
        x: rand() * 100,
        y: rand() * 100,
        r: 1 + rand() * 2.2,
        speed: 0.15 + rand() * 0.5,
        phase: rand() * Math.PI * 2,
        opacity: 0.06 + rand() * 0.12,
      })),
    [particles, seed, rand]
  );

  return (
    <div style={{ position: "absolute", inset: 0, backgroundColor: paper }}>
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage: `radial-gradient(circle at 18% 24%, ${accent}18, transparent 46%), radial-gradient(circle at 82% 78%, #00000012, transparent 42%)`,
        }}
      />
      <svg
        width="100%"
        height="100%"
        style={{ position: "absolute", inset: 0, opacity: 0.35 }}
        preserveAspectRatio="none"
      >
        <filter id="sf-grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={seed} />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width="100%" height="100%" filter="url(#sf-grain)" opacity={0.05} />
      </svg>
      {dots.map((d, i) => {
        const drift = Math.sin(frame * 0.012 * d.speed + d.phase);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: `${d.x}%`,
              top: `${d.y}%`,
              width: d.r * 2,
              height: d.r * 2,
              borderRadius: "50%",
              backgroundColor: accent,
              opacity: d.opacity,
              transform: `translate(${drift * 14}px, ${drift * 9}px)`,
            }}
          />
        );
      })}
      <div
        style={{
          position: "absolute",
          inset: 0,
          boxShadow: `inset 0 0 ${vignette * 900}px rgba(0,0,0,${vignette})`,
        }}
      />
    </div>
  );
};
