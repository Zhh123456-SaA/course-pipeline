# AI 来源与 DeepSeek API

学习库 → **AI 设置** → 选择「DeepSeek API」→ **保存设置**。课件底部的「AI 来源」默认跟随全库设置，也能只为当前页面选择 DeepSeek 或 GPT 订阅。已有页面重新打开即可读取新默认值。

- DeepSeek 使用官方 `https://api.deepseek.com` 的 `deepseek-flash`；文字、JSON、原页/选区图片用同一个后端。问答、导读、AI 笔记、自测、课程任务、批量提取与 Pad 计算题校对均可使用。原生图片与整页重做继续保留普通 Chat 导回。
- 如显示「已配置」，可以留空密钥直接保存。读取顺序：本页加密保存的密钥 → `DEEPSEEK_API_KEY` 环境变量 → 指向官方 DeepSeek 的旧文字环境配置/精读器 `.env` → 既有凭据库的具名 DeepSeek 密钥。不会把其他供应商的通用密钥当成 DeepSeek 密钥。
- 新密钥由 Windows 当前用户加密，存于程序目录被 Git 忽略的 `.ai-settings.json`；页面不返回密钥。复制到另一台电脑后可能需要重新填写。保存操作只允许从电脑本机学习库页面发起。
- 原 GPT 订阅默认保留，只有用户主动选择 DeepSeek 才会调用它。不会因订阅额度用完自动转付费接口，也不会在失败、截断或解析失败后自动重发。
- API 费用继续受每月 20 元预算限制：请求前保守预留，返回后按真实 token usage 估算。高峰单价用于保守计算，实际扣款以 DeepSeek 账单为准；余额不足、网络失败或预算达到限制会明确提示。GPT 订阅额度单独查看。

「已配置」只说明读到了密钥，不能证明余额足够、服务连通或回答准确。自动检查用合成课件和模拟模型；人工验收：选择 DeepSeek 后发送一个真实问题，确认回答、原图提示、费用和对话保存；然后切回 GPT 检查切换是否符合预期。

接口、Flash 读图能力与高峰价格核对于 2026-11-06：
- [DeepSeek 请求格式](https://api-docs.deepseek.com/api/create-chat-completion/)
- [图像理解](https://api-docs.deepseek.com/guides/vision/)
- [模型与价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)
