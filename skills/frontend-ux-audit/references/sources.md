# 研究依据与适用范围

2026-11-14 查阅。权重及检查项划分是量表的设计选择。下列来源各自支持具体观察，便于按问题追到原文。引用教学案例时注明读到了作者正文、视频片段、字幕还是仅有分集目录。

## GitHub 上可查的设计规范和真实界面

| 来源 | 从材料能读出什么 | 转成哪种检查 |
|---|---|---|
| Ant Design 的按钮、文案规范 | 一个按钮区有主次；文字从使用者所关心的事情命名。 | A2 在同一区域比较视觉优先级，B2 点开「记录与问答」核对其承诺。一个工作台可有多个不同决策区域。[按钮](https://github.com/ant-design/ant-design/blob/master/docs/spec/buttons.zh-CN.md) · [文案](https://github.com/ant-design/ant-design/blob/master/docs/spec/copywriting.zh-CN.md) |
| Ant Design 的亲密性和数据展示 | 间距能表达归属，数据顺序取决于重要性、频率和关联，长文本和空数据需要单独考虑。 | D2 看相邻条目的标题与动作会不会串组，D3 换成长名复查。具体间距值取决于内容密度。[亲密性](https://github.com/ant-design/ant-design/blob/master/docs/spec/proximity.zh-CN.md) · [数据展示](https://github.com/ant-design/ant-design/blob/master/docs/spec/data-display.zh-CN.md) |
| GOV.UK Design System 的 details、error summary | 折叠用来容纳较少人需要的补充内容；表单错误摘要能获得焦点、把人送到具体问题。 | A4 检查高频动作是否被藏起；F3 从已提交的错误走到字段、修复并继续。错误处理也能在其公开组件示例中实际操作。[折叠](https://github.com/alphagov/govuk-design-system/blob/main/src/components/details/index.md) · [错误摘要源码](https://github.com/alphagov/govuk-design-system/blob/main/src/components/error-summary/index.md) · [可操作示例](https://design-system.service.gov.uk/components/error-summary/) |
| Moodle 的课程总览模板 | 课程分组、搜索、排序和结果区围绕同一批课程组织。 | C1/C4 可对照在结果附近收窄范围的做法。源码无法直接回答本地学生多久找回一份材料。[课程模板](https://github.com/moodle/moodle/blob/main/public/blocks/myoverview/templates/main.mustache) |

## B 站作者发布的改版与教学

- **酸梅干超人的电话亭《提升UI界面，改动小效果好的方式分享》**。作者以电商首页作业说明怎样分别调整模块之间、卡片内部和段落的间距。借到工作台的是判断哪两样东西属于一起的方法。在截图上检验「这条操作属于哪份资料」，不同风格的页面都能作答。核对范围为作者图文正文。[原文](https://www.bilibili.com/opus/1002259828618297428)
- **同作者《B端AppUI设计项目的高效输出思路分享》**。从网站迁到手机的案例讲到操作取舍、导航结构、字段和组件转换。E1/D3 因此用窄屏完成同一个任务，并检查识别对象所需的字段；适合两维比较的表格仍可保留。核对范围为作者图文正文。[原文](https://www.bilibili.com/opus/837858809920618515)
- **同作者《系统后台的导航栏应该怎么设计？》**。文中区分导航节点的展开、跳转与分组作用。可分别点开上级和末级入口，看层级和当前选中是否清楚，给 B1/B2 取证。核对范围为作者专栏正文。[原文](https://www.bilibili.com/read/cv26796989/)
- **怕浪猫《交互原型设计 - Axure 实战》**。文中列出空状态、错误恢复、保留已填信息和从入口到结果的闭环。用它准备 F1/F3 的出错样本，实际验收仍在目标产品进行。核对范围为作者专栏的交互／交接检查内容。[原文](https://www.bilibili.com/read/cv52004444/)
- **视频索引**。酸梅干超人的 B 端课程目录中，5.2「有赞后台首页」有框架搭建和细节完善两节。需要找视觉案例时可直接按节定位；本条只核对了作者目录，结论取自上列可读的正文。[作者分集目录](https://www.bilibili.com/list/393337657?bvid=BV1Q94y1P7xq&oid=367118029)

## 实验、标准与使用者证据

- Tuch 等人的两项实验研究网页第一眼的审美判断，第一项使用 119 张真实网页截图；视觉复杂度较低且符合熟悉布局的画面在实验中取得较高的吸引力评价。量表据此将第一印象的偏好和任务是否完成分开测。实验的截图评分不提供学习、办事等复杂路径的完成率。[研究团队发表的摘要](https://research.google/pubs/the-role-of-visual-complexity-and-prototypicality-regarding-first-impression-of-websites-working-towards-understanding-aesthetic-judgments/)
- GOV.UK 的基准测试记录每项任务的完成率、耗时、误以为完成的比例，并检查失败发生在哪一步。主持测试用逼真的目标和中性提问。H 行保留未受提示的第一次尝试，效率与错误去向另外记录。[基准测试方法](https://www.gov.uk/service-manual/measuring-success/usability-benchmarking-a-website-or-whole-service) · [主持测试](https://www.gov.uk/service-manual/user-research/using-moderated-usability-testing)
- W3C 的规范说明给出尺寸、重排、对比度与焦点遮挡的条件和例外；模态框模式另说明键盘如何进入、循环及退出。抓浏览器可访问性树能检查名称和角色，读屏播报还要在辅助技术中听读。[WCAG 2.2](https://www.w3.org/TR/WCAG22/) · [模态框键盘交互](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) · [USWDS 的搜索组件验收实例](https://designsystem.digital.gov/components/search/accessibility-tests/)
- Chrome 团队对现场指标和实验室诊断有不同采样口径。Nielsen 提醒结合频率、影响、持续性判断严重度。这两组材料分别用于 G 行计量和改动排序。[Web Vitals](https://web.dev/articles/vitals) · [严重度原文](https://www.nngroup.com/articles/how-to-rate-the-severity-of-usability-problems/)

## 同类产品如何借鉴

同样是「从一批材料中找到该看的那份」，Moodle 的源码能检查总览内有哪些控件，Canvas 的学生指南能检查模块与材料如何组织、展开或收起。优先从这类可核实的操作提出自己的检验，例如在有两个相近标题时能否打开指定讲义。只有能获得等价任务、角色和操作证据时才给竞品数值；公开说明留在模式对照栏。[Moodle 课程总览](https://github.com/moodle/moodle/blob/main/public/blocks/myoverview/templates/main.mustache) · [Canvas 学生模块指南](https://community.instructure.com/en/kb/articles/661313-how-do-i-view-modules-as-a-student)
