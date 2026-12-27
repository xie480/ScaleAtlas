# ScaleAtlas

接手项目时，先弄清有哪些服务真正接通、谁在用、峰值有多大、能花多少资源。ScaleAtlas 把用户确认的答案保存在本机，供 Codex 在需求分析、设计、编码、重构、测试和评审时复用。它不执行压测，不做并发缺陷专项检查，也不会安装中间件。

例如，订单服务有 20 万注册用户，运营只知道月末会集中导出。这个数字不能换算成并发或 QPS。Agent 应核实同时导出的任务数、单次数据量和完成时限，先评估现有服务能否满足，再讨论是否值得增加依赖。没有可比实测时，容量结论保持待验证。

## 在 Codex 中使用

运行脚本需要 Python 3.12+ 标准库。Git 项目还需要 Git 2.31+。将整个 [scale-atlas](skills/scale-atlas/) 复制到目标项目的 `.agents/skills/`，或按需安装到个人目录。以下 PowerShell 命令仅供本人选择执行，不覆盖已有安装。位置见 [Codex Skills](https://learn.chatgpt.com/docs/build-skills)。

```powershell
$dest = Join-Path $HOME '.agents\skills\scale-atlas'
if (Test-Path -LiteralPath $dest) { throw '已有安装，请先比较版本' }
New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
Copy-Item -LiteralPath 'E:\YilenaCode\ScaleAtlas\skills\scale-atlas' -Destination $dest -Recurse
```

在目标项目的新会话中输入以下任一请求。

- `$scale-atlas 接手这个项目，先展示技术证据，再分两轮与我确认画像。`
- `$scale-atlas 结合当前画像和已有基线，评审批量导出方案。`
- `$scale-atlas 我们改为云端部署，请只确认变化和相关的资源限制。`

如需跨会话固定执行，可自行将下段加入目标项目 AGENTS.md。安装本身不保证每次任务都触发。

> 需求分析、设计、编码、重构、测试和评审前调用 $scale-atlas，读取当前 checkout 对应的持久画像和可比实测基线。缺失画像先初始化。按已确认约束设计，完成后复核。关键依赖变动先征得同意并更新画像，普通任务只读。

## 不安装也可以验证 CLI

从本仓库根运行。下例中 ROOT 是你要分析的目录，非 Git 项目须传根目录。

```powershell
$cli = (Resolve-Path .\skills\scale-atlas\scripts\atlas.py).Path
$root = 'D:\Codex\example-project'
python -I -B $cli status $root
python -I -B $cli scan $root
```

1. status 只读，显示当前目录、持久目录、画像、关键文件变化和基线状态。profile 为 null 表示尚未确认。
2. scan 只读，显示有相对路径的候选线索。先确认使用、声明和计划三类技术，再确认业务与规模。没有证据时允许空组和 null。完整字段、扫描索引、增量更新和基线规则见[数据契约](skills/scale-atlas/references/contract.md)。
3. 两轮完成后把确认 JSON 从标准输入传给 apply。PowerShell 7 可使用下面的命令，$approvedJson 为按契约生成的 JSON 字符串。CLI 依赖调用者如实标记用户授权，不能验证聊天记录。只允许一个写者。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$approvedJson | python -I -B $cli apply $root
python -I -B $cli status $root
```

apply 会重新扫描并校验 review。确认期间 HEAD、画像、技术发现或配置指纹发生变化时，重新 scan 并核对差异。更新时只提交变化的业务字段或完整的受影响技术组。不要把分支实验当作项目长期决定。

## Worktree 与资料安全

假设主目录是 E:\Shop，外部工作树为 D:\Work\sale。传入 D:\Work\sale 后，扫描该分支实际文件，从 E:\Shop\.project-context\ 读画像和基线。通过 Git common-dir 与登记路径核验两者关系。普通 clone 即使同名也各自独立。移除外部工作树不影响持久资料。主目录暂不可访问时，恢复主工作树后再操作。非标准布局见契约。

- 唯一画像为 profile.md。Atlas 仅在写入时按需追加主目录 .gitignore 规则，不会把资料加入索引。已跟踪时停止并提示。无 Git 项目也预置忽略规则。
- performance-baseline.md、reports/、test-scripts/ 只读，预留给未来的 ScaleProof。只有时间、提交、指纹与实际测试条件均可比才引用结果。
- 扫描不执行目标代码，不枚举系统环境输出。.env 只识别少数服务前缀，值不参与指纹。其他配置保留文件摘要。相对路径会出现在结果中，请勿在文件名中放秘密。人工确认字段只允许非敏感短文本，格式检查无法识别所有凭据。
- 静态扫描按词表和文件结构提取线索，支持常见 Python、JS/TS、JVM、Go 等项目。跳过链接、嵌套仓库、常见构建和依赖目录。非锁文件超过 1 MiB 会列入 skipped。动态接入、未识别框架、多行依赖和非标准部署需按入口人工核对。status 遍历目录，仅读取清单、锁、配置及部署文件内容；业务变化需用户提供。
- 画像替换使用持久根目录下的同卷临时文件，完成后清除。请在受信任的本机文件系统中操作，避免同时移动目录或并发写画像。

## 回归测试

从仓库根执行，使用自动清理的临时合成项目，不需要真实业务配置、网络或第三方运行库。

```powershell
$env:TEMP = $env:TMP = 'D:\Codex\ScaleAtlas-checks'
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
python -B -m unittest discover -s tests -v
```

## 机制来源

以下项目核对时均使用 MIT 许可证。只借鉴工作方法，未引入框架代码、模板或运行时依赖。

- Conductor 的[初始化](https://github.com/wshobson/agents/blob/main/plugins/conductor/commands/setup.md)和[上下文驱动开发](https://github.com/wshobson/agents/blob/main/plugins/conductor/skills/context-driven-development/SKILL.md)启发了分轮确认和持久画像。[许可证](https://github.com/wshobson/agents/blob/main/LICENSE)
- Spec Kit 的[计划模板](https://github.com/github/spec-kit/blob/main/templates/plan-template.md)启发了技术约束和方案前后复核。[许可证](https://github.com/github/spec-kit/blob/main/LICENSE)
- GSD 的[代码库映射流程](https://github.com/gsd-build/get-shit-done/blob/main/get-shit-done/workflows/map-codebase.md)启发了按入口、技术和部署分别收集证据。[许可证](https://github.com/gsd-build/get-shit-done/blob/main/LICENSE)
