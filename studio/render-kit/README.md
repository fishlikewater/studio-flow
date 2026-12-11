# render-kit · 程序化动效组件

给 Remotion 渲染工程复用的动效零件，配套 [motion-spec](../spec/motion-spec.md)。拷进 `render/<ep>/src/kit/` 直接用，不引入第三方依赖（只需要 `remotion` + `react`）。

| 组件 | 作用 | 关键参数 |
|---|---|---|
| `MotionCamera` | 推近/拉远/横移/上下摇/手持漂移/固定 | `move`、`amount`(0.04–0.10) |
| `Parallax` | 前景/中景/背景分层漂移 | `layers[{depth,children}]`、`range` |
| `KineticCaption` | 逐词弹出、关键词强调 | `text`、`highlight`、`delay` |
| `SceneTransition` | 硬切/划屏/墨滴/水波/翻页/色彩冲刷 | `type`、`progress`(0–1) |
| `Ambient` | 纸纹底、暗角、浮动微粒 | `paper`、`particles`、`accent`、`seed` |

## 组合示例

```tsx
import {AbsoluteFill, Sequence, useCurrentFrame, interpolate} from "remotion";
import {Ambient, MotionCamera, Parallax, KineticCaption, SceneTransition} from "./kit";

const ShotS02: React.FC<{duration: number}> = ({duration}) => {
  return (
    <AbsoluteFill>
      <Ambient seed={2} />
      <MotionCamera move="pan-right" amount={0.05}>
        <Parallax layers={[
          {depth: 0.3, children: <FarHills />},
          {depth: 1.0, children: <InkDrawing delay={6} />},
        ]} range={14} />
      </MotionCamera>
      <KineticCaption text="门槛的高度，是实用和礼制的平衡" highlight="平衡" delay={12} />
    </AbsoluteFill>
  );
};
```

转场由外层驱动 `progress`：

```tsx
const p = interpolate(frame, [cutFrame - 9, cutFrame], [0, 1], {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
<SceneTransition type="ink" progress={p} from={<ShotS02 duration={90} />} to={<ShotS03 duration={90} />} />
```

## 规则

- 所有动效参数写死在源码，禁随机；`Ambient` 用固定 `seed`。
- 每镜至少 L0/L1 + L2/L4 两层在动，对应 `shots.motion` 检查。
- 30fps；粒子 ≤60；单帧 DOM 节点 ≤300。
- 剪辑或整片重渲染时，转场帧数 6–12 帧，转场不抢台词。
