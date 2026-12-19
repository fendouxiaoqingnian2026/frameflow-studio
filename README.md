# FrameFlow Studio · 帧流

**一句文案，一条能播的片子。** 文案 → 分镜 → 角色基准 → 图生视频 → 配音字幕 → 剪辑合成，六个环节跑在同一条流水线上，**全本地、全开源、零授权费**。

`Python` · `FastAPI` · `React` · `ComfyUI` · `FFmpeg` · `MIT`

---

## 它解决什么问题

生成式视频工具很多，但没人把「创作者真正要交的那条片子」串起来：

| 卡点 | FrameFlow 的做法 |
| --- | --- |
| 文案写完，不知道怎么拆镜头 | LLM 输出**结构化分镜 JSON**，景别/时长/运镜/转场/负面词一次到位，并自动归一化到目标总时长 |
| 每个镜头都换一张脸 | **角色基准（Character Bible）**：身份锁 + 服装 + 色彩板 + 固定 seed + 四视角参考，I2V 前统一注入 |
| 按秒计费，试错成本高 | 默认全本地：FLUX / Wan2.1 / edge-tts / faster-whisper / FFmpeg，**边际成本 0** |
| 配音、字幕、画面永远对不齐 | 字幕按镜头时间轴生成，成片用**显式 FFmpeg 滤镜图**合成，转场重叠已在时长里算清 |
| 一键成片不可改 | 所有中间产物都是可读文件：`storyboard.json` / `frames/*.png` / `clips/*.mp4` / `subs/*.srt` / `render_plan.json` |

没有 GPU 也能用：**Mock 模式**产出带镜号、时间码与旁白的分镜占位片，用来验证流程、给客户做预演。

## 快速开始

```bash
# 1) 后端（Python 3.11+，需要系统里有 ffmpeg）
cd backend
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.api.main:app --reload                 # http://127.0.0.1:8000/docs

# 2) 前端
cd ../frontend
npm install && npm run dev                        # http://127.0.0.1:5173

# 3) 一键跑通示例片（无需前端、无需 GPU）
cd ..
python tools/run_demo.py                          # → demo/preview.mp4
```

接上本地模型（可选，不配也能跑）：

```bash
cp .env.example .env
COMFYUI_URL=http://127.0.0.1:8188
COMFYUI_IMAGE_WORKFLOW=workflows/flux_schnell_txt2img.api.json
COMFYUI_VIDEO_WORKFLOW=workflows/wan21_i2v.api.json
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:14b-instruct
```

## 六个环节

| # | 环节 | 产物 | 默认实现 |
| --- | --- | --- | --- |
| 01 | 文案 → 分镜 | `script.md` · `storyboard.json` · `storyboard.md` | Ollama / OpenAI 兼容 / Mock |
| 02 | 角色基准 | `characters/alan_front.png` 等四视角 | ComfyUI + IP-Adapter FaceID + PuLID |
| 03 | 首帧 | `frames/S01.png` | ComfyUI + FLUX.1-schnell |
| 04 | 图生视频 | `clips/S01.mp4` | ComfyUI + Wan2.1-I2V |
| 05 | 配音 · 字幕 | `voice/S01.mp3` · `subs/full.srt` · `.ass` | edge-tts / Kokoro + 文本强制对齐 |
| 06 | 剪辑合成 | `out/final.mp4` · `render_plan.json` | FFmpeg（xfade + zoompan + subtitles + loudnorm） |

每个环节幂等：产物已存在就跳过，`force=true` 才重跑；单镜头失败不阻塞整片，缺视频时自动用静帧做 2.5D 缓推兜底。

## 目录

```
backend/app
├── core/            零依赖领域层（可单测，无 GPU / 无网络也能跑）
│   ├── models.py        项目 / 分镜 / 角色 / 状态机
│   ├── timing.py        时长归一化（整数帧，总和精确）
│   ├── subtitle.py      中文断句 → SRT / ASS
│   ├── storyboard.py    分镜校验 + Markdown 导出
│   └── render_plan.py   渲染计划（显式 FFmpeg 命令）
├── providers/       llm / image / video / tts 四种可替换实现 + 自动降级
├── services/        流水线编排、项目落盘
└── api/             FastAPI 路由
frontend/src         React 工作室界面（步骤轨 / 分镜表 / 镜头网格 / 预览）
demo/                示例分镜与文案（《让每个想法都被拍出来》60s）
docs/                产品设计 / 技术架构 / 文案与分镜
tools/run_demo.py    一键生成预览片
```

## 技术选型（全部免费）

| 能力 | 首选 | 备选 |
| --- | --- | --- |
| 文案/分镜 | Ollama + Qwen2.5-14B-Instruct | 任意 OpenAI 兼容端点 |
| 出图 | ComfyUI + FLUX.1-schnell（Apache-2.0） | SDXL / SD3.5 |
| 角色一致 | IP-Adapter FaceID + PuLID + ControlNet | 自训 LoRA |
| 图生视频 | Wan2.1-I2V-14B（Apache-2.0） | LTX-Video / AnimateDiff + SVD |
| 配音 | edge-tts | Kokoro-82M / GPT-SoVITS |
| 转写对齐 | faster-whisper | Whisper.cpp |
| 合成 | FFmpeg | — |

显存参考：12GB 可跑 FLUX-schnell fp8 + Wan2.1-1.3B；24GB 可跑 Wan2.1-14B fp8 @720p。

## 命令

```bash
python -m app.cli init   --project my-film --title "我的短片" --duration 60
python -m app.cli run    --project my-film --topic "免费拍一条 60 秒短片"
python -m app.cli render --project my-film --plan-only   # 只看命令，不执行
python -m app.cli status --project my-film
```

API 也能单独驱动每个环节：`POST /api/projects/{id}/script|storyboard|character|images|clips|voice|render`，文档见 `/docs`。

## 测试

```bash
cd backend && python -m unittest discover -s tests -v
```

覆盖时长归一化（总和精确到帧）、中文字幕断句与时码、分镜校验、渲染滤镜图结构（xfade 标签配平、混音链）。

## 路线图

- [x] v0.1 流水线骨架 + 结构化分镜 + Mock 全链路 + FFmpeg 合成
- [ ] v0.2 工作流模板化接入 + 任务队列 + 显存守卫
- [ ] v0.3 Web 多轨时间线（拖拽 / 转场 / 关键帧）
- [ ] v0.4 声音克隆与对口型、竖屏自动重构图
- [ ] v1.0 剧集模式与团队协作

## License

MIT。示例片《让每个想法都被拍出来》的文案与分镜随仓库一并开放，可自由改写。
