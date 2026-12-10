# 命名规范

原则：**人类可读、机器可校验、不含空格、跨平台安全**。

## 一、系列

- 目录用中文系列名：`series/非遗女神/`。
- 系列名全仓库唯一，不含空格和特殊符号（`·`、`#`、`/` 禁用）。

## 二、集

格式：`E<两位序号>-<slug>`

```
E01-ronghua
E03-ronghua
```

- slug 用拼音或英文小写 kebab-case，不用中文。
- `episode.json` 的 `id` 与目录名一致。

## 三、镜头

格式：`S<两位序号>`，从 `S01` 开始连续编号，与 `storyboard.csv` 的 `shot_id` 一一对应。

```
shots/S01/  shots/S02/ ...
```

## 四、资产 ID

| 类型 | 前缀 | 示例 |
|---|---|---|
| 人物 | `char-` | `char-ronghua` |
| 场景 | `scene-` | `scene-courtyard` |
| 道具 | `prop-` | `prop-velvet-flower` |
| 声线 | `voice-` | `voice-ronghua`、`voice-narrator` |
| 风格 | `style-` | `style-guofeng-soft` |

资产 ID 用拼音/英文小写 kebab-case，姓名、场景、道具各自唯一。

## 五、文件

| 文件 | 位置 |
|---|---|
| `topic.md` `script.md` `storyboard.csv` `review.md` | 集目录根 |
| `episode.json` | 集目录根 |
| `prompt.md` | `shots/Sxx/` |
| `refs/` | 参考图，文件名含资产 ID，如 `char-ronghua-front.png` |
| `takes/` | 生成结果，`take-01.mp4` 递增 |
| `export/` | 成片，`<集ID>-final.mp4` |

## 六、禁止

- 空格、中文标点、`#%&{}<>*?/|"` 等特殊字符。
- `新建文件夹`、`未命名`、`最终版`、`真最终版` 一类命名。
- 改已有资产 ID；确需改时全局替换并更新所有引用。

## 七、时间

- `episode.json` 与审片记录的时间用 `YYYY-MM-DD`。
- 时间码格式 `mm:ss`，跨小时用 `hh:mm:ss`。
