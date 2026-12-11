import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";

export type ParallaxLayer = { depth: number; children: React.ReactNode };

export const Parallax: React.FC<{
  layers: ParallaxLayer[];
  range?: number;
  direction?: "x" | "y";
  duration?: number;
}> = ({ layers, range = 12, direction = "x", duration }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const total = duration ?? durationInFrames;
  const p = interpolate(frame, [0, total], [-0.5, 0.5], {
    extrapolateRight: "clamp",
  });

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      {layers.map((layer, i) => {
        const shift = p * range * layer.depth;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              inset: 0,
              transform:
                direction === "x" ? `translateX(${shift}%)` : `translateY(${shift}%)`,
            }}
          >
            {layer.children}
          </div>
        );
      })}
    </div>
  );
};
