# 门禁 05 · 配音（audio）

**目标**：全部台词/旁白定稿——先声音后画面。
**交付物**：`audio.csv` + `audio/` 音频文件（`native-av` 模式下音频随画面生成）
**适用管线**：portrait、drama、talking、montage、localize

## 自动检查（`run check`）

| ID | 判据 | 说明 |
|---|---|---|
| `audio.csv-exists` | `audio.csv` 存在 | |
| `audio.header` | 含 `seg_id,shot_id,speaker,voice_id,text,file,dur_s` | |
| `audio.files` | 每行 `file` 存在 | **native-av 时跳过**（无独立音频） |
| `audio.native-av` | 提示：须在 edit 验收音轨与口型 | 仅 native-av |
| `audio.coverage` | 剧本每个 `[Sxx]` 段有对应行 | 与模式无关 |
| `audio.voice-cards` | 每个 `voice_id` 有声线卡 | 与模式无关 |

> `native-av` 模式：`audio.csv` 仍要填 `text`（台词稿），`file` 可空；音色由声线卡指定。

## 人工签核

```bash
./studio/run attest <ep> audio.attest-audio --note "逐段试听：语气/断句/专名读法通过"
```

## 退出标准

- 每句台词在清单中，且与剧本文本一致。
- 声线卡参数锁定，全集不换。
- 专有名词、数字读法核对。

## 常见失败

- 先出画面再配音 → 口型与情绪脱节。
- `native-av` 换了音色却没更新声线卡 → 跨镜音色漂。
- 长文本整段合成导致吞字。

## AI 可调用工具（先跑 `./studio/run env`）

| 能力 | 工具 | 接口 | 产物 |
|---|---|---|---|
| `tts` | CosyVoice2（6GB 可跑）/ GPT-SoVITS / edge-tts | python/cli | `audio/*.wav` |
| `qc` | ffmpeg loudnorm | cli | 响度数值 |

音色、语速、情感参数写入声线卡与 `locks.tts`；调用后写 `locks.toolchain`。
