# 所有课程的教学默认与专题导师

本次需求：`D:/学习库/.ai-memory/all-course-teaching-tutor-req.md`。

## 已实现：生成教学默认

- 实际生成接口 `generate.generate_course` 强制校验每个单元的 `teaching`；只有目录与知识清单不入账、不自动追加模型调用。`normalize_outline` 的非严格模式只用于兼容旧骨架调用。
- 通用数据契约在 `src/teaching_contract.py`。每单元3~6小节，每节主旨、受控语义图、两段短解释、具体示例、可折叠完整推理；引导练习的各个选项必须有反馈。
- 图只接收有界节点与连线，由程序确定性生成SVG；生成器不执行模型的HTML或JS。架构专题已有6类图保留，通用生成提供5类非领域特定图。
- 新课写 `chapter.unit.teaching`，与架构专题共用渲染器。分步演示可选，不把所有学科强塞进三框流程。
- 主入口课程设计向导的 `prompts/coursepack-v1.md` 也明确相同默认，所有学科都适用。向导仍只导出任务书；课程包导入器尚未实现，不能把任务书约定当作已导入课程。
- 已有账本不自动补编教学，不修改原始材料与个人笔记。旧课要补正文须单独按依据生成。

验证：`test_teaching_contract.py`、`test_generate.py`、`test_design.py`、`test_topic_teaching.py`、`test_topic_visuals.py`。模型均为假实现；测试不证明教学效果或来源已核实。

## 后续：旁边答疑与复习

按照本次需求在同一专题单元页接入，保留平时先解释、复习一次一题、账本历史及首次回答的边界。
