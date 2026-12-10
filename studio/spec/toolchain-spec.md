# 工具链规范（AI 可调用优先）

本规范回答一个问题：**每道工序该让 AI 用什么工具、怎么调用**。
机器可读的唯一事实源是 [studio/capabilities.json](../capabilities.json)；本文件是给人看的解释版。

## 一、原则

1. **接口优先**：AI 直接调用的优先级最高（CLI / HTTP / Python），GUI 只作兜底。
2. **生成类走 API**：出图、出视频、口型用第三方 API（供应商与评分见 [providers.json](../providers.json)），用 `pick` 锁定、`spend` 记账。规范见 [provider-spec.md](provider-spec.md)。
3. **其余能力开源优先**：配音、字幕、剪辑、插帧等优先社区活跃的开源项目。
4. **本机如实**：标注 6GB 显卡上的可行性（ok / slow / cpu-ok / cloud / gui / api），不吹。

## 二、使用流程

```bash
./studio/run env                                   # 1. 本机能力 + API 密钥状态
./studio/run pick --capability image2video          # 2. 生成类先选供应商
```

3. 按工序查 `capabilities.json` 选能力（不看本文件也行，表格是它的镜像）。
4. 调用工具，产物落到该工序规定的文件。
5. 生成类调用后 `spend <ep> ...` 记账；全部调用写 `episode.json.locks.toolchain`。

## 三、能力矩阵

| 能力 | 工序 | 首选 | 接口 | 本机/渠道 |
|---|---|---|---|---|
| `llm` | brief, script, board | Ollama + qwen2.5 | cli/http | slow（长文走云端） |
| `image-gen` | assets, shots | 即梦 Seedream（API） | http | api（本地 SD1.5 兜底） |
| `image2video` | shots | 即梦 Seedance（API） | http | api（本地 Wan1.3B 兜底） |
| `depth` | shots | Depth Anything V2 | http/python | ok |
| `tts` | audio, music | CosyVoice2 | python/cli | ok |
| `asr` | edit | faster-whisper / WhisperX | cli/python | ok（CPU 可） |
| `lipsync` | shots, edit | 即梦/可灵对口型（API） | http | api（本地 MuseTalk 等兜底） |
| `interpolation` | edit | rife-ncnn-vulkan | cli | ok（免 CUDA） |
| `render` | edit | FFmpeg（Remotion/剪映兜底） | cli | ok |
| `qc` | edit, review | ffprobe / loudnorm | cli | ok |
| `music-gen` | music | ACE-Step / MusicGen | python | slow |
| `publish` | publish | 人工 + 回填 | gui | 无开源方案 |

## 四、本机策略（GTX 1660 6GB）

- **稳定可跑**：CosyVoice2、faster-whisper、RIFE、Wav2Lip、LivePortrait、FFmpeg、SD1.5、Depth Anything
- **勉强可跑**：SDXL、Wan2.1 1.3B（480p 短片段）、MuseTalk
- **建议租云 GPU**（AutoDL 等按小时租 4090，模型仍是同一套开源）：Wan 14B、Flux、批量 SDXL、ACE-Step 长曲
- **不要硬跑**：本机 7B 以上 LLM 长文、Wan 14B

## 五、调用模板（以各仓库 README 为准）

```bash
# ComfyUI：提交 workflow 并取图
curl -X POST http://127.0.0.1:8188/prompt -d @workflow.json

# CosyVoice2：零样本克隆合成
python cosyvoice_cli.py --reference assets/voices/samples/xxx.wav --text "台词" --out audio/A01.wav

# faster-whisper：出字幕
faster-whisper audio/A01.wav --model small --language zh

# RIFE：24→60fps
rife-ncnn-vulkan -i in.mp4 -o out.mp4 -m model

# FFmpeg：响度核验（-14 LUFS）
ffmpeg -i export/final.mp4 -af loudnorm=print_format=summary -f null -
```

AI 调用工具时只使用本机 `env` 探测为 OK 的能力；MISS 的先报告缺失与安装方式，不假装成功。

## 六、记录规范

调用后写 `episode.json.locks.toolchain`：

```json
"toolchain": {
  "tts": {"tool": "CosyVoice2", "model": "CosyVoice2-0.5B", "ref": "voice-narrator"},
  "image2video": {"tool": "Wan2.1", "model": "1.3B", "res": "480p"},
  "interpolation": {"tool": "rife-ncnn-vulkan"},
  "render": {"tool": "FFmpeg", "version": "7.x"}
}
```

## 七、维护

- 换工具：先改 `capabilities.json`，再同步本文件表格。
- 新增能力：在 capabilities.json 增加条目（含 probe 与安装提示），`env` 自动生效。
- 本文件不写教程；教程以各仓库 README 为准，避免过时。
