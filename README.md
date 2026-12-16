# 小鲸 · 一个会自己过日子的两岁小鲸鱼宝宝

计算概论大作业仓库。小鲸不是"小模型 + 一段提示词"的聊天框，而是一个**四合一系统**：

- **记忆**：对话、事实、事件记忆、每天的经历归档；可回忆、可淡出、带三态诚实（记得 / 没发生过 / 想不起来）。
- **情绪**：生气、委屈、难过、害怕、开心、安心，按真实时间衰减、被安抚；另有连续值的心情底色。
- **欲望**：大白饭、被抱、被好好说话、陪玩；肚子会饿、饭点会馋，睡觉时饿得慢。
- **场景**：当前话题、上一句问过的话、此刻在家在做什么；以及她当前这一轮该先抓什么。

再加上一个**家**：她有一整天自己的生活（在水里、篮子、门口、窗台……玩、打盹、捡东西、画画、留便签），会自己写日记，会在合适的时候主动来找你说话。

模型只负责"此刻怎么回、怎么选"；状态由真实时间和真实事件驱动。

## 三份文档

| 文档 | 给谁看 | 内容 |
|---|---|---|
| [作业说明](docs/作业说明.md) | 老师 / 评阅人 | 这份作业的意义：为什么它是一个系统，而不是"小模型加提示词" |
| [使用说明](docs/使用说明.md) | 使用者 | 怎么装、怎么启动、界面怎么玩、小鲸是谁、常见问题 |
| [技术说明](docs/技术说明.md) | 想读实现的人 | 四合一系统、家的世界、生活节拍、状态文件、测试与架构 |

## 快速开始

环境：Python 3.10+（开发用 3.12）、Windows / macOS / Linux 均可；本地跑模型需要 NVIDIA 显卡（约 8GB 显存）。核心网页和四合一逻辑只用标准库。

```bash
pip install -r requirements-model.txt
python run.py
```

第一次运行会自动下载 `Qwen/Qwen3-4B-Instruct-2507`（约 7.6GB，可用 `modelscope` 或 Hugging Face），然后启动全部服务并打开「小鲸的家」：<http://127.0.0.1:8791/>。

想回到**初始状态**（没有记忆、没有日记、新的家）：

```bash
python run.py --reset
```

没有 NVIDIA 显卡：可以把 `config.json` 的 `model_base` 指向 Ollama 等任意 OpenAI 兼容端点，并把 `model_autostart` 设为 `false`。见[使用说明](docs/使用说明.md)。

## 仓库里有什么

```
xiaojing/
├─ run.py                 一键启动器（模型、网页、家的世界、生活节拍）与 --reset
├─ model_server.py        本地 OpenAI 兼容模型端点（Qwen3-4B-Instruct-2507 4-bit，自动下载）
├─ config.json / settings.py   端口、模型地址、可选项
├─ brain.py               对话内核：一条消息 → 事件 → 欲望/情绪/记忆/场景 → 模型 → 一致性闸
├─ chat_server.py         「小鲸的家」网页后端与接口（127.0.0.1:8791）
├─ memory.py / memory_events.py / narrative.py   记忆、事件记忆、每日归档
├─ emotion.py / mood.py   离散情绪 episode 与连续值心情
├─ desire.py / satiety.py / sleep.py / life.py   欲望、肚子、睡醒、时间与孤独/困意
├─ scene.py / focus.py / semantics.py / event_v2.py / house_rules.py   场景、优先级、语义角色、事件理解、家规
├─ home_world.py / home_lines.py / drawing.py / intent.py   家的世界时钟、台词池、画画、她的决定
├─ life_tick.py / voice.py   生活节拍（主动消息、日记、整理记忆）、可选语音
├─ embed_server.py / vision_eye.py   可选：语义向量、看照片
├─ persona/               初始人格与配置：anchor.md、persona.json、desires.json、growth.json、concerns*.json
├─ static/                家的网页 home.html 与场景图 static/art/
├─ models/piper/          可选语音模型（zh_CN-huayan-medium）
├─ vendor/                内嵌的账本与 episode 工具
├─ tests/                 391 个单元测试
└─ docs/                  三份文档
```

**初始状态**：仓库里没有 `memory/`、`ping/`、`ledger/`、`home/`、`session/` 这些运行时目录（已写进 `.gitignore`）。第一次运行才从人格设定出发生成全新的状态：心情 62、肚子 70、家是默认布置、没有任何旧记忆或日记。

## 测试

```bash
python -m unittest discover -s tests
```

测试全部在临时目录里跑，不会动仓库里的数据。

## 可选能力

- **语义向量回忆**：装了 `torch` + `transformers` 时 `run.py` 会自动起 `embed_server.py`（`BAAI/bge-base-zh-v1.5`）；没有它记忆照样能用，只是少了语义相似召回。
- **语音**：`pip install piper-tts` 并安装 `ffmpeg` 后，她的"家里的话"会生成语音文件（模型已在 `models/piper/`）。
- **看照片**：`config.json` 里把 `"vision_eye"` 设为 `true`（首次用会下载 `Qwen/Qwen3-VL-2B-Instruct`，CPU 推理较慢）。

更多细节见[使用说明](docs/使用说明.md)与[技术说明](docs/技术说明.md)。
