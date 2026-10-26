# 找图方案调研与实施契约

2026-10-26更新：课页不再自动搜图，主动搜索只核对一张，不另调用模型改搜索词；当前计费、缓存和订阅生图见[预算与按需配图](budget-and-images.md)。以下保留原调研记录。

调研日期：2026-10-21。请求来源：用户要求调研国内外可行的找图方法与接入、爬取，再改善现有实现。沿用 `../../.ai-memory/web-images-req.md` 的免费与许可口径。

## 调研结论

| 方法 | 能力与接入 | 本轮决定 |
|---|---|---|
| Wikimedia Commons 官方 Action API | 免费，无 key，`generator=search` + `imageinfo` 返回图片、作者、许可和原页；需具名 UA、缓存、遵守限流 | 主力。当天本机 API 200，不再假定它必然不可达；按检索排名排序，长词降到核心术语 |
| Openverse 官方 API | 免费匿名访问，有速率限制；返回图片、CC 许可、作者、原页；它是索引，许可仍需原页核对 | 主力补充。当天本机 200；长检索词容易零命中，做有限降词 |
| Europe PMC | 免费官方 REST 检索开放获取论文；可作为生物、药学研究配图补充；论文图不一定适合基础概念 | 保留独立补充。保留出处；没有逐图许可时不声称可自由转载 |
| 百度图片 / 搜狗图片网页 | 中文覆盖广；网页内部 JSON 不是正式公共 API；还涉及验证码、字段变化、来源与水印 | 当天读取 robots.txt：百度通用 UA 禁止 `/`，搜狗禁止 `/pics`、`/napi` 等；本轮不接自动抓取，提供人工入口 |
| Bing 图片网页 | 旧实现爬 `murl`，字段和反爬均不稳定 | 当天 robots.txt 禁止 `/images/search?`；停止自动抓这一路，提供人工入口 |
| 博查 Web Search（国内服务商） | 正式 Bearer key API，官方 MCP 文档说明可返回图片链接、网页来源；结果仍需白名单与实际下载 | 可作为国内 API 后续接入方向。需要用户配置并确认计费；本轮未调用、未声称效果 |
| 百度千帆智能识图 / 阿里百炼图搜图 | 官方互联网相似图工具，输入是已有图片；需 API key，可能涉及模型与工具费用 | 可用于以后“拿这张课件图找原图”，不能当免费关键词找图的替代。本轮不调用 |
| 百度/阿里云传统图像搜索、自建图库 | 针对用户先入库的图片做检索；没有全网关键词图库的保证 | 不解决当前全网概念找图，排除 |
| Brave Images API | 正式图片检索接口，返回图片和来源；需订阅凭证 | 可选付费方向，本轮未配置未调用 |
| Serper / SerpAPI | 服务商提供 Google Images 等结构化搜索结果；需账号、key 和费用/试用配额；第三方接口不等于原图授权 | 记录可选方向，本轮不新增收费依赖 |
| Bing 官方 Search API | 微软已于 2025-08-11 停用 | 不能按旧教程新接 |
| Google Custom Search JSON API | 已停止新客户注册，现有客户需在 2027-01-01 前迁移 | 不作为新接入方案 |
| DuckDuckGo 私有接口 / 公共 SearXNG | 非稳定公共图片 API；实例自身限流、可达性与使用条款各不相同 | 不叠加新的脆弱默认依赖 |

“能拿到图片 URL”“能下载”“与问题相关”“适合学习”分别验证；域名在白名单不代表版权自动授予。

## 原始来源

- [Commons API / imageinfo](https://www.mediawiki.org/wiki/API:Imageinfo)、[API 使用要求](https://www.mediawiki.org/wiki/API:Etiquette)
- [Openverse 官方接口与速率限制](https://api.openverse.org/v1/)、[使用条款](https://docs.openverse.org/terms_of_service.html)
- [Europe PMC 官方 REST](https://europepmc.org/RestfulWebService)
- [百度图片 robots.txt](https://image.baidu.com/robots.txt)、[搜狗图片 robots.txt](https://pic.sogou.com/robots.txt)、[Bing robots.txt](https://www.bing.com/robots.txt)
- [博查官方 MCP 仓库](https://github.com/BochaAI/bocha-search-mcp)
- [百度千帆智能识图接口](https://cloud.baidu.com/doc/qianfan-api/s/amokxdj76)、[百度传统自建图库 API](https://cloud.baidu.com/doc/IMAGESEARCH/s/Fl5hjpu87)
- [阿里百炼互联网图搜图](https://help.aliyun.com/zh/model-studio/image-search)、[阿里自建数据集检索](https://help.aliyun.com/zh/document_detail/3039562.html)
- [Brave 官方图片 API](https://api-dashboard.search.brave.com/documentation/services/image-search)、[Serper](https://serper.dev/)、[SerpAPI](https://serpapi.com/google-images-api)
- [Bing 停用公告](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)、[Google 迁移公告](https://developers.google.com/custom-search/v1/overview)

## 实施契约

- 专门生成的 query 优先；只做确定性、最多三级降词，不新增 LLM 猜文件名费用。显式注入的老猜名函数保留兼容。
- 官方独立图源并发；源内请求顺序执行，超时后停止该源；403/429 不换路重试。解析 API 错误不能伪装成正常空结果。
- 保留更多候选，按来源轮流分配、URL 与内容哈希去重；最多尝试 24 次下载，最多调用 8 次视觉核对、返回 5 张。无法下载的候选不耗尽视觉预算。
- 下载优先当前网络。沿用用户已有代理配置和图片代理兜底，不写代理配置。记录 `via`。
- 负缓存 60 秒，旧空缓存失效；成功缓存检查文件存在；缓存命中不写账本。结果为空时 `ok=false`，保留来源诊断、给重试与国内外人工检索入口。
- 测试与联网验证只写临时课程库；每次改动新增/更新测试；提交仅包括本轮源码、测试与文档。

## 验证记录

实施前：现有 `test_webimg.py` 124/124；物理真实找图账本只读统计为 5 次查询、0 次有图。五个固定检索词中的长词在 Commons/Openverse 多次为空，且原代码用整句 concept 覆盖 query。

实施完成：官方 API 并发、保留示意图检索意图的三级降词、候选分配与失败补位、URL/内容去重、负缓存过期、缓存文件检查、重试、国内外人工检索入口、原始来源链接均已落地。默认不再调用猜文件名模型，也不自动请求 Bing 搜索结果页。

### 固定五题真实检索与下载

两版使用相同五个英文检索词、每请求 8 秒超时、两题并发；均关闭视觉模型与文件名猜测模型，均关闭受限的旧 Bing 抓取；各自使用独立沙箱课程库并强制重搜。网络本身会波动，本组是小样本检索/下载对照，不是通用成功率估计。

| 概念（原始英文检索词见探针） | 旧版下载张数 | 本版下载张数 |
|---|---:|---:|
| 细胞膜流动镶嵌模型 | 1 | 5 |
| 皮托管与驻点 | 1 | 5 |
| 文丘里管与液柱高度 | 0 | 5 |
| 流线与流管 | 0 | 3 |
| 旋转圆盘与离心力 | 0 | 5 |
| **至少下载到一张的概念数** | **2/5** | **5/5** |

本版单题检索/下载耗时约 5.7–19.5 秒，未计入视觉核对。最终图片由 Commons 提供，保留作者、许可和原始页面地址。Openverse 单独可达探针曾 200，但本组前两题超时后进入冷处理；Europe PMC 检索接口可达，本组没有提供可用图。这两条补充源不声称已获得稳定出图效果。

调试中目视抽查了部分候选，文丘里管降词加入 `diagram` 后确实找到了收缩管道与压差计示意图。**没有逐图完整核查最终 23 张图，没有调用真实视觉闸门，没有验证真实课页上的实际学习效果。** `gate=null` 的图仍显示“未经核对”；不能把下载成功当相关性通过。

复现（真实联网，只写 `.debug` 沙箱；不调用模型）：

```powershell
python tools\webimg_probe.py --output .debug\webimg-probe.json --timeout 8
```

原始当次结果：`.debug/webimg-before-final.json` 与 `.debug/webimg-final.json`；样图及隔离账本在同名前缀的 `*-sandbox/`。探针支持 `--module-file` 载入事先保留的旧版进行对照，旧源码快照是 `.debug/webimg_before.py`。这些是本机调试产物，不入 git。

### 自动回归与人工验收

7 个相关测试文件共 **533 项通过**：`test_webimg` 124、`test_webimg_reliability` 21、`test_page_js` 34、`test_serve` 166、`test_lesson` 122、`test_threads_note` 24、`test_study` 42。另通过修改模块的语法检查和 `git diff --check`。测试使用临时沙箱/假网络；没有运行会读取真实物理课程的 `test_cards.py`，图片到 Anki 的链路由 `test_webimg.py` 内的隔离用例覆盖。不是全项目全量测试结论。

`test_serve` 原有两条启动脚本断言仍期待 `run.py serve`，已同步为当前 `scripts\launch_app.py` 的真实入口；未修改启动器。真实学习账本、source 原件和现有未提交 AGENTS.md 均未写入。

用户人工验收：

1. 关闭学习库应用后重新打开，进入物理课页，问“文丘里管液柱高度为什么不一样”。现有的旧过课件链接通过服务动态渲染当前模板，不必改写学习账本。
2. 应出现带图注、来源、许可/作者（有则显示）的配图；“查看来源”应打开原页。核对是否确实解释当前问题。
3. 若失败，应能点击“重新找图”，也能点击百度/搜狗/必应/Commons 人工检索入口；不应永久卡在以前的空缓存。
4. 刷新后确认同一对话仍能看到已入账图片；断网时本地图仍能打开。只有用户确认这些行为后，才算真实使用验收完成。
