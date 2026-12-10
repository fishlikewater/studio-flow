# 第 5 步 · 配音（audio）创作引导

**这一步产出**：`audio.csv` + 全部台词音频。**音频定稿后才生成画面。**

## 开始前

- 剧本已定稿。
- 声线卡已建（第 4 步）。
- 明确 `episode.json.audio_mode`（voiceover / tts-lipsync / native-av）。

## 操作步骤

1. **定声线参数**：音色、语速（0.9–1.0）、情感写进声线卡，全集不变。
2. **分句合成**：按 `[Sxx]` 逐段生成，一段一个文件，避免长文本吞字。
3. **试听**：重点听专有名词、数字、断句。
4. **写清单**：`audio.csv` 填 `seg_id/shot_id/speaker/voice_id/text/file/dur_s`。
5. **对齐时长**：单段音频时长与分镜 `dur_s` 接近（±20%）。
6. **native-av 模式**：仍需填台词稿与音色，`file` 可空，声音随画面生成。

## 合格示例

```csv
seg_id,shot_id,speaker,voice_id,text,file,dur_s
A01,S01,旁白,voice-narrator,她手里这支绒花，能让枯枝重新开花,audio/A01.wav,4.5
```

## 常见错误

- 整篇一次合成 → 语气漂移、吞字。
- 先出画面再配音 → 口型与情绪脱节。
- 台账里 `shot_id` 与剧本对不上 → `audio.coverage` 拦。
- 换声线不更新卡 → 跨集音色不一致。

## 检查手段

| 自动检查 | 人工签核 | 自查 |
|---|---|---|
| `audio.csv-exists` `audio.header` `audio.files` `audio.coverage` `audio.voice-cards` | `audio.attest-audio` | 每句都听了吗？ |
| native-av：`audio.files` 跳过 | | 专名读法对吗？ |
| | | 每段时长接近分镜吗？ |

## 过关后

`./studio/run advance <ep>` → 进入生成（mv 管线为配乐）。
