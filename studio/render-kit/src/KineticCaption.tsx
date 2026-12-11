import React from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";

const chunk = (text: string, size = 3, highlight?: string): string[] => {
  const split = (t: string): string[] => {
    const out: string[] = [];
    let buf = "";
    for (const ch of t) {
      buf += ch;
      if (buf.length >= size || /[，。！？；：、,.!?;:]/.test(ch)) {
        out.push(buf);
        buf = "";
      }
    }
    if (buf) out.push(buf);
    return out;
  };
  if (!highlight || !text.includes(highlight)) return split(text);
  const out: string[] = [];
  let rest = text;
  while (rest) {
    const i = rest.indexOf(highlight);
    if (i < 0) {
      out.push(...split(rest));
      break;
    }
    if (i > 0) out.push(...split(rest.slice(0, i)));
    out.push(highlight);
    rest = rest.slice(i + highlight.length);
    while (rest && /[，。！？；：、,.!?;:]/.test(rest[0])) {
      out[out.length - 1] += rest[0];
      rest = rest.slice(1);
    }
  }
  return out;
};

export const KineticCaption: React.FC<{
  text: string;
  highlight?: string;
  delay?: number;
  bottom?: number;
  fontSize?: number;
  color?: string;
  accent?: string;
  gapFrames?: number;
  chunkSize?: number;
  fontFamily?: string;
}> = ({
  text,
  highlight,
  delay = 0,
  bottom = 180,
  fontSize = 48,
  color = "#f6efe3",
  accent = "#c9a227",
  gapFrames = 3,
  chunkSize = 3,
  fontFamily = "'Microsoft YaHei', 'PingFang SC', sans-serif",
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const words = chunk(text, chunkSize, highlight);

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom,
        display: "flex",
        justifyContent: "center",
        flexWrap: "wrap",
        gap: "0.12em",
        padding: "0 8%",
        fontFamily,
      }}
    >
      {words.map((w, i) => {
        const s = spring({
          frame: frame - delay - i * gapFrames,
          fps,
          config: { damping: 16, stiffness: 120 },
        });
        const hot = Boolean(highlight && w.includes(highlight));
        return (
          <span
            key={i}
            style={{
              display: "inline-block",
              fontSize,
              fontWeight: 700,
              color: hot ? accent : color,
              transform: `scale(${(hot ? 1.08 : 1) * (0.92 + 0.08 * s)}) translateY(${(1 - s) * 12}px)`,
              opacity: s,
              textShadow: "0 2px 8px rgba(0,0,0,0.45)",
            }}
          >
            {w}
          </span>
        );
      })}
    </div>
  );
};
