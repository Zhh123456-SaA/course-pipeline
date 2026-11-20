# 配套习题与课件页链接

课程页与课件页中的「配套习题」进入 `/_exercises/<学科>/<课件>`。题目保留原顺序，可按章节、题型、关键词筛选。详解与原参考答案分别展示，答案默认折叠。

每道题的「回看课件 Pn」链接在折叠答案外，直接进入原有阅读器 `/_study/<学科>/<课件>?exercise=<题号>#pN`。阅读器沿用原lesson身份、原笔记/对话/框选；仅在有有效题集时加入「配套习题」入口。若题号属于当前题集，还显示「返回本题」，返回focus筛选后的原题，不接受任意URL。

## 内容与版本

- 题集真源：课程 `.ledger/exercises.json`，格式 `{version:1, sets:{stem:pack}}`。由 `exercises.import_pack()` 校验并原子写入，页面只读现渲染。
- `pack` 包含 `version/stem/title/source_sha256/question_source/provenance/items`；每项有 `id/section/kind/number/question/answer/reference/pages`。
- 导入须精确匹配课件、原习题SHA256，引用页码须实际存在且为正整数；重复题号、越界页码、布尔值伪页码、坏格式会拒绝。相同导入不改字节和mtime，不静默替换不同的已有题集；其他题集保留。
- 课件/习题指纹变更后题集停止显示，须先重新核对映射。不会静默把原题连到新版本的页。
- 本轮导入第三章221题，复用2026-11-06整理的原题、AI详解和原参考答案；没有新增AI生成或改写学术内容。教师未审定。新研究题的信息仍按原材料中的不确定性说明处理。
- 未新增作答进度或掌握度，不自动调用AI。`source/`、已有source/pages/study/annotations/cards保持原样。

## 代码与验证

`src/exercises.py`负责校验、导入、只读筛选及渲染；`src/serve.py`接路由；`src/selfstudy.py`只加入导航；`src/workbench.py`增加课程入口。

`python -B tests/test_exercises.py`在临时库验证重复导入、无损、错误数据拒收、HTML转义、默认折叠、过滤、页码链接、课程入口、阅读器身份与返回路由。新6组和现有自主学习13组通过。

浏览器入口：`tests/test_exercises_browser.mjs <本地baseURL> <学科> <stem> <课程组> <截图目录>`。需配置现有 `PLAYWRIGHT_NODE_MODULES`，可选 `READER_BROWSER_EXECUTABLE`。浏览器将AI与写入API替换为隔离响应，并阻断外部请求，不验证真实模型。

本轮真实内容的桌面1440×1000和手机390×844截图已检查；验证221题、筛选、FRAP题到P45原图实际进入视野并加载、返回原题、长填空题、无JS筛选和35道判断题。验证期间跨四门课程29份顶层账本JSON的指纹一致。截图与日志在任务材料目录，执行摘要见项目交接。

现有 `test_workbench.py` 为61通过/1失败；在本次改动前的workbench源码上复测结果相同，失败项为“家底那一段不出现百分比”，不属于本轮引入，未顺手修改旧断言。其余测试通过不等于用户验收。

## 本轮工作流

request ID：`course-exercises-20261113-01a1af52`。DeepSeek Flash 1/2次尝试，传输断流，`preflight.code=draft_empty`、`category=transport`，原草稿为空，无可复用代码；未付费重试。输入/输出token及货币费用均未知。按范围收窄为既有221题接入，由Codex完成必要适配和验证，未开发新的生成或导入管理界面。

共享用量账本沿用 `CODEX_HOME/workflow-state/ledger.sqlite3`；任务草稿与验证产物保留在原任务资料目录。本地提交，不push。用户实际学习体验待验收。

## 逐题复习标记（2026-11-20）

题末可标“过关”或“不熟悉”，再次点击已选项撤销。顶部按状态筛选，数量对应整份题集。章节、题型、关键词可叠加；在课件阅读器返回本题时优先定位该题。记录由本机服务写入当前学科的 `.ledger/exercise_marks.json`，按课件和题号区分。标记是学习者的自评。

已用第三章279题副本验证保存后刷新、切换、清除、筛选、错误反馈和课件往返，检查了桌面与390px手机截图。既有习题测试6组，标记测试3组。共享请求 course-exercises-20261113-01a1af52，本次单元 exercise-marks-nov20。Flash本轮1次，240秒后未返回正文，draft_empty/transport；本地检查确认原稿0字节，没有可复用内容。由主模型实现并核查，输入和输出token未报告。人工体验待使用者确认。
