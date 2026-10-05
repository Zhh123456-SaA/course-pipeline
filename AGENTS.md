# AGENTS.md — 课程流水线（course-pipeline）

> 位置：`D:\deepseek harness\course-pipeline`。AI 每次在这里开工前先读本文件。

## 这是什么

把课程素材（讲义 PDF / 视频 / 字幕）变成**可反复重跑的知识库**，并接上 Obsidian 与 Anki。
需求确认记录在 `../.ai-memory/course-pipeline-req.md`，**那是唯一判据**。

## 硬性规则（继承工作区根 AGENTS.md）

1. 每个功能完成并通过测试后必须 `git commit`（一次功能一个 commit，可回滚）。
2. 每次改动必须更新或新增测试。
3. 先保证可运行，再优化；不做无关重构。
4. 需求未收敛不写代码，确认未落盘视为未确认。
5. AI 自测通过 ≠ 人工验收通过；验收步骤必须交给人类执行。
6. 不主动 push / merge / 发布。

## 本项目的三条铁律

1. **账本是唯一真相源**（`.ledger/` 下的 JSON）。`assets/`、`out/` 随时可删，必须能从账本无损重建。
2. **`source/` 只读**。程序永远不写、不改、不删用户放进来的原始素材。
3. **幂等**：同样的输入跑两遍，产物必须字节完全一致。任何新功能都要配一条幂等断言。

## 课程 vs 专题（**不要为此新增文件格式**）

| 目录里有什么 | 认成什么 | 学习形态 |
|---|---|---|
| `.ledger/source.json`（有原件） | **课程** | 翻页 / 拖框标记 / 阶梯追问 / 出卡 |
| `.ledger/kcs.json` 但没有 `source.json` | **专题** | 单元 + 设计题 + AI 当评审（`src/topic.py`） |

专题的第一个是**架构设计**（8 单元，骨架 = 《软件架构》官方中文 24 章目录）。
`python run.py --course <专题名> topic` 把骨架**幂等**写进 `kcs.json`；
单元页由服务端**现渲染**（`/_t/<专题>/<W3>`），**不落静态 HTML** ——
落一份就会多出一份会和账本漂移的副本（违反铁律 1）。
骨架的真相源是 `src/topic.py` 的 `UNITS`（能评审、能 diff）；
学习进度在 `study.json`（设计稿走 `POST /api/design`），重跑骨架动不到它。
**★ 改了骨架必须重跑 `topic`**：单元页读的是账本里的骨架，不是内存里那份。

## 靶子：事实一律现扫，不许抄进骨架

单元页的「🧪 现场证据」和「可点的检查」都来自 `src/targets.py`（**只读**你的项目）。

- **事实不写进骨架**：只写「看什么/怎么判断」，文件数、谁依赖谁、有没有 `type="module"`
  一律**运行时现扫**并附「扫于何时 + 靶子工程 commit」。
  事故记录：AI 把 `index.html` 的**加载顺序**当成了依赖关系写进内容，
  还把 S6 才实现的 `search.js` 桩写成「一条管道」—— 抄进文档的事实第二天就漂。
- **只读**：跑完比对靶子目录指纹，结果带 `untouched`；测试里有「靶子零改动」断言。
- **命令白名单**：能跑什么写在 `TARGETS` 里；`POST /api/check` 只接受 `id`，不接受命令。
- **靶子目录是本机配置**：`<库>\.targets.json`（跟 `library.path` 同一性质），
  没配就用声明里的兜底位置，目录不在就给一句人话。

## 目录约定

```
course-pipeline/          程序（代码）
  vendor/                 自带的第三方库（脚本生成，不入库）
  scripts/setup_vendor.py 建依赖库（取 wheel 解包）
  src/                    源码
  tests/                  测试
  run.py                  命令行入口
  library.path            本机配置：学习库在哪（不入库）

<学习库>\<课程名>\          数据（Obsidian 库）
  source/                 用户放的原始素材（只读）
  .ledger/                账本（唯一真相源；Obsidian 默认忽略点开头目录）
  assets/                 从素材抽出的图片
  notes/                  生成的笔记
  cards/                  Anki 卡片导出
```

**库的位置不要写死。** 一律走 `src/libroot.py` 解析：
环境变量 `COURSE_LIB` → 程序目录下的 `library.path` → 兜底 `<程序目录>\..\学习库`。
本机当前是 `D:\学习库`（独立目录，不放在开发工作区里面）。
测试侧用 `tests/_pick.py` 的 `library_root()`，它直接复用同一个 `libroot`，
**不要自己拼相对路径** —— 两处各写一份必然漂移，测试就会看错库。

## 运行方式

```powershell
# 本机没有 bash / npm，Python 用 miniforge 基础解释器 + 项目自带 vendor
python run.py --help
```

## 会话切分与交接（省钱的第一杠杆）

**为什么必须切**：DSH 每次模型调用都要把**整个会话重发一遍**。本项目实测
长会话的每次调用重发 **~48.7 万 tokens（¥4.4/小时）**；新会话从 2~5 万起 ——
**差一个数量级**。所以"一个功能一个会话"不只是卫生习惯，是最大的省钱手段。

**什么时候切**

- ✅ 一个功能**做完并 commit** 之后
- ✅ 话题换方向（例：从"改课件页"跳到"做工作台"）
- ✅ 你已经说不清"我们现在在改哪个文件"
- ❌ 同一个 bug 正在诊断中（**现场就是资产**，切了要从头复现）
- ❌ 需求还在收敛、还没落盘

**切之前（AI 必须产出三样，缺一样不算交接完）**

1. **需求/决策落盘**：`.ai-memory/<feature>-req.md`（唯一判据：确认未落盘 = 未确认）
2. **commit**：一次功能一个，message 写清「改了什么 / 为什么 / 测试情况」
3. **交接段落**：写进 req 文档顶部或本文件末尾 ——
   **当前状态 / 下一步 / 别做什么 / 已知坑（含已验证的环境事实）**

**新会话第一句话（「交接卡」的模板，用户直接复制）**

> 格式定义在 skill `deepseek-collab-workflow` 的「交接卡」一节；这里是本项目的具体填法。

> 读 `AGENTS.md` 和 `.ai-memory/<feature>-req.md`，再跑 `git log --oneline -5`。
> 目标是：<一句话>。**不要整份读 `.ai-memory/session-log.md`**（很长，烧钱）。
> 已查清的事别重查，文档里有的直接用。

**别做的**

- 不要在新会话里**重新调研已经查清的事实** —— 查一遍就要落盘，否则每次都要再查一遍
- 不要把新会话开在别的**工作区**里（会挂到别的项目分组，读不到本项目的 AGENTS.md）
- 旧会话**不要删**：它是档案，随时可以回去翻当时的判断

## 环境事实（省得再摸一遍）

- **无 bash**（但 **node / npm 现在有**：2026-10 实测 `node -v` = v24.19.0、`npm` 在 PATH 上；
  另无 DSH_CHECKOUT）。依赖仍然一律用
  `python scripts\setup_vendor.py` 取 wheel 解包到 `vendor/`（仓库自包含，克隆即可重建）。
- 控制台是 GBK：**不要直接 print 中文/特殊符号**，一律写 UTF-8 文件再用读取工具看。
- `github.com` 实测：**`http.sslBackend=schannel` 会报 `SEC_E_NO_CREDENTIALS`**，
  改 `git config http.sslBackend openssl` 即通；走本地代理 `127.0.0.1:7897`。
- **git 调编辑器会失败**（沙箱里 MSYS 的 `sh.exe`/`true.exe` 起不来，`Win32 error 5`）
  → 任何需要编辑器的 git 操作都要用 `-m` / `-C` / `-F` 提供信息，或改走
  「手动 commit + `git rebase --quit`」。
- HuggingFace 不通，模型源走 ModelScope。
