import React from "react";
import { AbsoluteFill } from "remotion";
import { easeInOut } from "./seed";

export type TransitionType =
  | "cut"
  | "whip"
  | "wipe"
  | "ink"
  | "ripple"
  | "page"
  | "wash";

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

export const SceneTransition: React.FC<{
  type?: TransitionType;
  progress: number;
  from: React.ReactNode;
  to: React.ReactNode;
  color?: string;
}> = ({ type = "cut", progress, from, to, color = "#1c1a17" }) => {
  const p = easeInOut(clamp01(progress));

  if (type === "cut") {
    return <AbsoluteFill>{p < 0.5 ? from : to}</AbsoluteFill>;
  }

  if (type === "whip") {
    return (
      <AbsoluteFill>
        <AbsoluteFill style={{ transform: `translateX(${-100 * p}%)`, filter: `blur(${p * 14}px)` }}>
          {from}
        </AbsoluteFill>
        <AbsoluteFill style={{ transform: `translateX(${100 * (1 - p)}%)` }}>{to}</AbsoluteFill>
      </AbsoluteFill>
    );
  }

  if (type === "wipe") {
    return (
      <AbsoluteFill>
        {from}
        <AbsoluteFill style={{ clipPath: `inset(0 0 0 ${100 * p}%)` }}>{to}</AbsoluteFill>
      </AbsoluteFill>
    );
  }

  if (type === "ink" || type === "ripple") {
    const radius = p * 140;
    const mask = `radial-gradient(circle at 50% 55%, #000 ${radius}%, transparent ${radius + 12}%)`;
    return (
      <AbsoluteFill>
        {from}
        <AbsoluteFill
          style={{
            WebkitMaskImage: mask,
            maskImage: mask,
            filter: type === "ripple" ? "saturate(1.15) brightness(1.05)" : undefined,
          }}
        >
          {to}
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }

  if (type === "page") {
    return (
      <AbsoluteFill style={{ perspective: 1600 }}>
        <AbsoluteFill
          style={{
            transformOrigin: "left center",
            transform: `rotateY(${-110 * p}deg)`,
            backfaceVisibility: "hidden",
          }}
        >
          {from}
        </AbsoluteFill>
        <AbsoluteFill style={{ opacity: p }}>{to}</AbsoluteFill>
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill>
      {p < 0.5 ? from : to}
      <AbsoluteFill
        style={{ backgroundColor: color, opacity: Math.sin(Math.PI * p) * 0.9 }}
      />
    </AbsoluteFill>
  );
};
