<h1 align="center">ScaleAtlas</h1>

<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

<p align="center">
  <strong>让 AI 的设计和实现贴合项目真实规模</strong><br>
  面向各类 coding Agent 的项目上下文 Skill
</p>

<p align="center">
  <a href="https://github.com/xie480/ScaleAtlas/releases/latest"><img src="https://img.shields.io/badge/release-v1.1.0-2563eb" alt="Release v1.1.0"></a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB" alt="Python 3.12 or later">
  <img src="https://img.shields.io/badge/dependencies-standard%20library-5B8C5A" alt="Python standard library only">
</p>

<p align="center">
  <a href="#为什么需要">为什么需要</a> ·
  <a href="#工作流程">工作流程</a> ·
  <a href="#安装">安装</a> ·
  <a href="#数据与安全">数据与安全</a> ·
  <a href="#验证">验证</a>
</p>

---

## 为什么需要

接手项目时，AI 往往看得到代码，却不知道它服务谁、跑在哪里、峰值负载多大。ScaleAtlas 先从项目证据整理技术栈，再由用户确认业务场景和规模，形成一份跨会话可读的项目画像。

后续需求分析、设计、编码、测试和评审都会以画像为边界。这样既能覆盖真实的性能与可靠性要求，也能避免因假设规模而引入多余组件。

ScaleAtlas 采用通用的 [Agent Skills 目录结构](https://agentskills.io/specification)，核心说明在 <code>SKILL.md</code>，辅助脚本只使用 Python 标准库。支持该格式的 coding Agent 可按自身规则加载；没有自动发现能力的 Agent 也可以直接读取 <code>SKILL.md</code> 并调用脚本。仓库中的 <code>agents/openai.yaml</code> 仅提供可选的 OpenAI 界面元数据。

**适合**希望 coding Agent 持续遵循项目现实约束的团队和个人。

**不包含**压测、并发缺陷专项检查，也不替用户指定 Redis、消息队列或固定架构。需要实测时，由未来的 ScaleProof 负责。

## 工作流程

| 阶段 | ScaleAtlas 做什么 |
| --- | --- |
| 1 · 扫描 | 读取项目文件，列出语言、依赖、入口和部署线索 |
| 2 · 技术确认 | 与用户确认已接入、仅声明和计划采用的技术 |
| 3 · 业务确认 | 分别确认用户、在线量、并发、QPS、数据规模及目标 |
| 4 · 维护画像 | 只更新用户确认的项目事实，持续提示实质变化 |
| 5 · 参与开发 | 在设计、编码、测试和评审时对照画像与可比基线 |

用户基数、同时在线、并发请求和 QPS 分开记录。缺少证据或数据时保留未知，不推算精确容量。

## 安装

### Codex 安装

在 Codex 中使用 Skill Installer：

    $skill-installer --url https://github.com/xie480/ScaleAtlas/tree/v1.1.0/skills/scale-atlas

然后调用 <code>$scale-atlas 初始化当前项目画像</code>。Codex 会在新会话中发现用户级 Skill。

### 其他 Agent 安装

把 <code>skills/scale-atlas</code> 整个目录放入目标 Agent 支持的项目级或用户级 Skill 目录。若 Agent 支持 Agent Skills 格式，按其发现规则加载；若没有自动发现机制，可直接让 Agent 阅读目录中的 <code>SKILL.md</code>。运行辅助脚本需要 Python 3.12+。

Codex 的常用目录示例：

| 范围 | 目录 |
| --- | --- |
| 项目级 | <code>&lt;repo&gt;/.agents/skills/scale-atlas</code> |
| 用户级 Windows | <code>%USERPROFILE%\.agents\skills\scale-atlas</code> |
| 用户级 macOS / Linux | <code>~/.agents/skills/scale-atlas</code> |

其他 Agent 的目录约定可能不同。请按对应 Agent 的 Skill 安装说明放置。不要覆盖已有同名目录，先比较内容再更新。

### 持续应用

Skill 可由用户显式调用。若希望每次项目任务都读取画像，可将下面的规则加入项目指令文件（例如支持该机制的 Agent 使用 <code>AGENTS.md</code>）：

> 需求分析、设计、编码、重构、测试和评审前调用 $scale-atlas，读取当前 checkout 对应的持久画像和可比实测基线。画像缺失时先初始化。关键依赖变化先征得同意并更新画像，完成后复核。

## 直接运行 CLI

脚本需要 Python 3.12+。Git 项目需要 Git 2.31+。

    python -I -B <skill-directory>/scripts/atlas.py status <project-directory>
    python -I -B <skill-directory>/scripts/atlas.py scan <project-directory>

<code>status</code> 只读画像、关键配置变化和基线状态。<code>scan</code> 展示待确认技术线索。两轮用户确认完成后才使用 <code>apply</code> 写画像。输入格式和更新规则见[数据契约](skills/scale-atlas/references/contract.md)。

## 数据与安全

| 文件 | 用途与写入边界 |
| --- | --- |
| <code>.project-context/profile.md</code> | ScaleAtlas 写入的唯一项目画像 |
| <code>.project-context/performance-baseline.md</code> | 未来由 ScaleProof 维护；ScaleAtlas 只读 |
| <code>.project-context/reports/</code>、<code>test-scripts/</code> | 未来由 ScaleProof 维护；ScaleAtlas 只读 |

整个 <code>.project-context/</code> 会加入项目根目录的忽略规则，避免画像进入 Git。若资料已经被跟踪，ScaleAtlas 会停止并提示处理。

Git Worktree 中，扫描当前 checkout 的源码，从通过 Git common-dir 和工作树登记核实的持久主工作树读取画像。独立 clone 即使目录同名，也不会被识别为同一项目。移除临时 Worktree 后，画像和性能资料仍留在主工作树。

扫描器仅读取项目文件，不执行项目代码。它不输出 <code>.env</code> 的值，环境变量值也不进入画像。静态识别只是待确认线索，不能证明服务已经接通。动态调用、非标准项目布局和未识别组件需要 Agent 继续核实。

ScaleAtlas 检查基线的时间、提交和配置指纹。字段匹配仍不足以证明测试环境与负载可比，引用性能结果前还需核对报告和实际测试条件。没有可比基线时，不给出虚构的性能结论。

## 验证

在仓库根目录执行。测试使用隔离的合成项目，不读取真实业务配置。

    $env:TEMP = $env:TMP = "D:\\Codex\\ScaleAtlas-checks"
    New-Item -ItemType Directory -Force $env:TEMP | Out-Null
    python -B -m unittest discover -s tests -v

Windows、Python 3.13 环境下的 22 项自动化测试已通过，覆盖空目录、敏感值、画像确认和更新、忽略规则、基线、外部 Worktree、同名 clone 与清理。

## 设计参考

文件格式遵循 [Agent Skills 规范](https://agentskills.io/specification)。设计过程参考了 [Conductor](https://github.com/wshobson/agents/tree/main/plugins/conductor) 的上下文工作流、[Spec Kit](https://github.com/github/spec-kit/blob/main/templates/plan-template.md) 的技术约束检查，以及 [GSD](https://github.com/gsd-build/get-shit-done/blob/main/get-shit-done/workflows/map-codebase.md) 的分层扫描机制。只借鉴工作方法，没有引入其代码或框架。

## 发布

当前稳定版本为 [v1.1.0](https://github.com/xie480/ScaleAtlas/releases/tag/v1.1.0)。变更记录见 [Releases](https://github.com/xie480/ScaleAtlas/releases)。

### 结构化负载目标

初始化或更新画像时，除了自然语言 business，还可通过 business_targets 确认用户数、在线数、在途并发、峰值 QPS、目标 QPS、数据行数。未知值填 null，绝不自动猜测。ScaleProof 可按固定单位校验规模；旧画像仍可读取，数值待确认时只作部分覆盖。详见[契约](skills/scale-atlas/references/contract.md)。
