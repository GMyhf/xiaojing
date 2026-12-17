# 评估样例：成功、边界与失败

本项目的验证分三层：**单元测试**（可重复、沙盒）、**真实运行记录**（初始状态 + 本地 4B 模型）、**手工边界检查**。下面如实列出结果，包括不理想的地方。

## 一、自动化测试（439 项，全部通过）

```bash
python -m unittest discover -s tests
# Ran 439 tests ... OK
```

| 文件 | 用例数 | 覆盖 |
|---|---:|---|
| `tests/test_home.py` | 182 | 家的世界：默认状态/换地点/夜晚与睡觉/喂洗便签玩耍/一天卡片/从账本重建/一起玩回合 |
| `tests/test_system.py` | 141 | 情绪与心情/承诺与忽略/记忆与叙事/场景与焦点/语义与事件识别/一致性闸门/家规/成长档/生活节拍/时间感 |
| `tests/test_intent.py` | 49 | 家里决定（react/consider/wake/play）的解析与兜底 |
| `tests/test_semantics.py` | 20 | 语义角色层：主客、肯定否定、双重否定、条件、问句 |
| `tests/test_memory_events.py` | 23 | 事件记忆：幂等、首次标记、遗忘可回退、三态检索、身世、性能 |
| `tests/test_drawing.py` | 11 | 涂鸦生成与落盘 |
| `tests/test_regressions.py` | 13 | 单实例锁/模型排队/去重截断/身份底线/写事实校验/同源检查 |

代表性用例（名称可直接在测试文件里搜到）：

- 事件驱动情绪：`test_being_satisfied_drops_more_than_one_step`、`test_late_promise_breaks_while_alone`、`test_ignored_while_alone_but_not_punished_on_return`
- 逗弄按语气区分：`test_playful_tease_is_fun_not_mockery`、`test_playful_nickname_is_fun_and_flat_tease_stays_mild`、`test_hug_only_closes_concerns_it_helps`、`test_repair_right_after_tease_keeps_her_huffing`
- 语义角色与事件分类：`test_person_swap_is_caught`、`test_feed_questions_are_not_feed`、`test_event_layer_feed_and_reassure_split`、`test_owner_leaving_phrase_is_recognized`
- 场景连续性：`test_short_reply_keeps_topic`、`test_short_reply_keeps_open_question`、`test_stale_scene_disappears`
- 遗忘/幂等：`test_consolidate_day_and_dedupe`（在 `test_memory_events.py`）、`test_backstory_survives_forget`
- 性能边界：`test_retrieve_with_3000_events_is_fast`（3000 条事件检索要求 < 0.5 秒）

### 边界与异常用例（测试里已覆盖）

| 场景 | 预期行为 | 测试/验证 |
|---|---|---|
| 缺状态文件（初始状态首次运行） | 从默认值启动：心情 62、肚子 70、家默认布置、无历史 | `tests/test_system.py` 多处 + 首次启动冒烟测试 |
| 同一事件重复进入构建 | 确定性 ID 去重，不重复记；首次出现才标 `first_time` | `tests/test_memory_events.py`（幂等/重跑） |
| 低重要度且 30 天未命中的事件 | 淡出到 `faded-YYYY-MM.jsonl`，可回退；身世/首次/重要项保留 | `test_backstory_survives_forget` 等 |
| 被逗后立刻被抱 | 抱只按比例安抚，不把刚生的气立刻抹掉；仍留小别扭 | `test_calm_cannot_bury_a_fresh_tease`、`test_repair_right_after_tease_keeps_her_huffing` |
| 刚喂饱又被问饿不饿 | 按肚子照实说，不喊还饿 | `full_feed_issue` 相关测试 |
| 回复重复/句尾模板化/非中文 | 检测后重说；仍不通过则用保底短句，不会返回空/乱码 | `test_repetition_catches_repeated_sentence_tail`、`test_degenerate_reply_falls_back_to_chinese` |
| 主客/肯定否定说反（"主人抱我"被答成"我抱主人"） | 语义角色检测后纠正重说 | `test_person_swap_is_caught`、`test_short_question_object_is_not_master` |
| 陌生人让叫主人/给饭 | 不叫、不跟走、不认新主人；喂饭只允许主人 | `SpeakerFixTest`（`tests/test_system.py`） |
| 模型端点不可用 | 网页与家的世界照常工作；`/api/chat` 等模型超时后返回 503"还在醒过来，等一下"，不会崩溃；家的互动有 `home_lines.py` 台词池兜底 | `chat_server.py` + 手工验证（不启动模型时的网页） |
| 账本损坏/状态丢失 | 家的状态可从最近账本 `after` 快照重建 | `tests/test_home.py` 重建类测试 |
| 3000 条事件下检索 | < 0.5 秒 | `test_retrieve_with_3000_events_is_fast` |

## 二、真实运行样例（成功路径）

完整记录见 [`demo_session.md`](demo_session.md)。5 轮对话后的状态演变与设计预期一致：

1. 问候（无事件）→ 状态不变（心情 62）
2. "宝宝真乖，来摸摸头～"（praise + touch）→ 心情 62→70，情绪：开心 0.55
3. "来，给你大白饭，快吃吧。"（feed）→ 肚子 70→100，心情 70→76，情绪：开心 0.62
4. "小鲸，记住：每天都要好好吃饭。"（家规）→ 原始话写入 `house_rules.json`，下轮起注入；她用宝宝口气应了一声"记得啦，主人！吃完就不闹了～"
5. "我出去一下，一会儿回来。"（leave + 承诺）→ 心情 76→68，情绪：**难过 0.45**，想要：**主人陪我玩 3**，压着：**别把我一个人留下 5**；回复"呜……主人去哪里呀？别丢下我 ……"

另外两类成功样例（来自测试集，可本地复现）：

- **逗弄语气区分**：`傻鲸鲸`（亲昵小名）→ 开心 0.35 + 安心 0.25（当作玩）；平平地说`你真笨`→ 委屈 0.38 + 生气 0.15（轻微、很快过去）。
- **三态回忆**：问"我给你发过照片吗"在没有记录时回答"还没给你发过照片"（coverage=never）；问"前几天我们一起做过什么"查不到时答"记不清"（coverage=unknown），不编造。

## 三、失败模式与已知问题（如实记录）

1. **4B 模型的语言质量不稳定**：真实记录第 1 句"在水里顶小哦主人抱一抱好不好？"断句不顺、有语病；偶尔会出现重复、答非所问。系统通过一致性闸门可以拦住"事实/身份/主客说反/重复"等硬伤，但拦不住所有不流畅——这属于模型能力边界。
2. **复杂推理弱**：多步逻辑、长上下文归纳表现差；长日记/长回复可能需要重试（偶发）。
3. **依赖本地模型服务**：默认需要 NVIDIA 显卡（约 8GB）或改用 Ollama/兼容接口；在线评测时如果没有 GPU 且无法访问模型端点，聊天会停留在"还在醒过来…"，但可以查看本仓库的真实样例输出、截图与测试结果作为可检查的演示材料。
4. **语音为可选且对路径敏感**：需要 `piper-tts` + `ffmpeg`；如果项目放在含中文的用户目录下，底层 espeak 加载可能报 `Illegal byte sequence`（放在纯英文路径即可）；无依赖时静默跳过，不影响其他功能。
5. **看照片默认关闭**：需要额外下载 `Qwen3-VL-2B-Instruct` 并在 CPU 推理，单张约几十秒到几分钟，未纳入默认测试。
6. **参数是经验值**：情绪半衰期、欲望涨幅等按心理学常识与人工观察设定，没有做大规模标定；不同模型下表现会有差异。
7. **没有多用户/鉴权**：服务只监听 `127.0.0.1`，设计为单机单人陪伴，不是多用户在线服务。

## 四、怎么自己验证

```bash
python -m unittest discover -s tests     # 439 项单元测试
python run.py                            # 从初始状态真实运行，打开 http://127.0.0.1:8791/
python run.py --reset                    # 归档当前数据，回到初始状态重新测
```

也可以直接看接口快照：`GET http://127.0.0.1:8791/api/snapshot`（心情/情绪/肚子/想要/压着）与 `GET /api/home/day`（她的一天）。
