# GPT 订阅后台（自动回复与自动示意图）· 2026-10-27

学习库的原提问框、发送按钮和图片按钮不变；**后台默认改用本机 Codex 的 ChatGPT 登录额度**，
不再默认花 DeepSeek API 的钱。判据：`.ai-memory/chatgpt-same-window-backend-req.md`。

## 为什么是 Codex

- 普通 ChatGPT 的聊天额度**没有官方后台接口**；官方 "Sign in with ChatGPT" 让应用用的就是
  订阅里的 Codex/Work 用量。本程序因此调用本机已登录的 Codex CLI（`codex exec`）。
- 一次回答实测 20–40 秒（gpt-6.1-sol；Terra 约 23 秒）。没有流式输出，页面显示等待。
- 额度用完、Codex 没登录、找不到 Codex：明确报错，**不会偷偷切回付费 API**。
  失败不自动重发；用户可以稍后主动重试。
- 订阅额度与电脑上的 Codex 编程共用。5 小时窗口参考（官方区间）：Sol 15–160 条、
  Terra 35–285 条、Luna 350–3000 条，不等于固定题数。

## 哪些走订阅，哪些不走

| 入口 | 默认后台 |
|---|---|
| 阅读器提问/追问（含选区原图）、本页导读、AI 笔记草稿、自测题 | Codex 订阅 |
| 计算题上传后的逐步校对 | Codex 订阅（自动，恢复旧行为） |
| 课程设计访谈、专题评审 | Codex 订阅 |
| AI 生图 / 画图表 | Codex 订阅出几何规则，本机画矢量 SVG |
| 找参考图 | 免费图源（Wikimedia/Openverse）检索；不调付费视觉 |
| 公式重排、整页重做 | 普通 Chat 手动导回（原生位图没有官方后台） |
| kcs / qa / backfill 批量提取 | 原 API（不是“自动回复”，一次批量会吃光订阅额度） |

前端「AI 来源」三个选项：**GPT 订阅（自动，默认）** / 原 AI 接口（收费）/ Plus 普通 Chat（手动导回）。

## 选模型 / 调整

- 默认 `gpt-6.1-sol`（本机 Codex 配置有就用配置）。环境变量 `COURSE_GPT_MODEL` 可改，
  例如 `gpt-6.1-terra`（更快、质量略低）。
- 推理强度默认 `low`，可用 `COURSE_GPT_EFFORT` 调（low/medium/high）。
- 指定可执行文件：`COURSE_CODEX_EXE`（测试用）。
- 检查：打开学习库，页面顶部 AI 徽标；或 `/api/ping` 看 `backend/model/why`。

## 失败对照

| 现象 | 原因 / 处理 |
|---|---|
| “GPT 订阅暂不可用” | Codex 没登录 ChatGPT。打开电脑上的 Codex 完成登录。 |
| “订阅额度暂不可用” | 5 小时/周窗口用完。等恢复，或临时在「AI 来源」选手动 Chat。 |
| 回答很慢 | 正常 20–40 秒；模型越强越慢。可换 Terra。 |
| 生图只有示意图 | 原生写实图没有官方后台；需要原生图时用「重排公式/重做本页」走手动 Chat。 |

## 验证边界

自动化测试全部用假 runner，不发起真实订阅调用；真实 Codex 只在本机人工验证时使用。
浏览器自动检查在配置 `PLAYWRIGHT_NODE_MODULES` 后才跑。

## 2026-10-27 实测记录

- gpt-6.1-sol：物理解释 39 秒 / 407 字；看图判读 22 秒；极小提示冷启动 22 秒。
- gpt-6.1-terra：同题 23 秒。
