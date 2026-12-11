import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { easeInOut } from "./seed";

export type CameraMove =
  | "push"
  | "pull"
  | "pan-left"
  | "pan-right"
  | "tilt-up"
  | "tilt-down"
  | "drift"
  | "still";

export const MotionCamera: React.FC<{
  move?: CameraMove;
  amount?: number;
  driftSeed?: number;
  duration?: number;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ move = "push", amount = 0.06, driftSeed = 1, duration, children, style }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const total = duration ?? durationInFrames;
  const p = easeInOut(
    interpolate(frame, [0, total], [0, 1], { extrapolateRight: "clamp" })
  );
  const a = amount * 100;
  const drift =
    Math.sin((frame / Math.max(1, total)) * Math.PI * 1.4 + driftSeed) * a * 0.12;

  const transforms: Record<CameraMove, string> = {
    push: `scale(${1 + p * amount})`,
    pull: `scale(${1 + amount - p * amount})`,
    "pan-left": `translateX(${a / 2 - p * a}%) scale(1.03)`,
    "pan-right": `translateX(${-a / 2 + p * a}%) scale(1.03)`,
    "tilt-up": `translateY(${a / 2 - p * a}%) scale(1.03)`,
    "tilt-down": `translateY(${-a / 2 + p * a}%) scale(1.03)`,
    drift: `translate(${drift}px, ${drift * 0.7}px) scale(1.03)`,
    still: "scale(1)",
  };

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", ...style }}>
      <div
        style={{
          position: "absolute",
          inset: 0,
          transformOrigin: "center",
          transform: transforms[move],
        }}
      >
        {children}
      </div>
    </div>
  );
};
