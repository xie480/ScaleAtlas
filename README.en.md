<h1 align="center">ScaleAtlas</h1>

<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

<p align="center">
  <strong>Keep AI design and implementation aligned with the real scale of a project</strong><br>
  A project-context Skill for coding agents
</p>

<p align="center">
  <a href="https://github.com/xie480/ScaleAtlas/releases/latest"><img src="https://img.shields.io/badge/release-v1.1.0-2563eb" alt="Release v1.1.0"></a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB" alt="Python 3.12 or later">
  <img src="https://img.shields.io/badge/dependencies-standard%20library-5B8C5A" alt="Python standard library only">
</p>

<p align="center">
  <a href="#why-scaleatlas">Why ScaleAtlas</a> ·
  <a href="#workflow">Workflow</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#data-and-security">Data and security</a> ·
  <a href="#verification">Verification</a>
</p>

---

## Why ScaleAtlas

When taking over a project, AI can often see the code but does not know whom it serves, where it runs, or what peak load it needs to handle. ScaleAtlas first assembles the technology stack from project evidence, then asks the user to confirm business scenarios and scale, producing a project profile that remains readable across sessions.

Subsequent requirements analysis, design, implementation, testing, and review use the profile as a boundary. This helps address real performance and reliability requirements without introducing unnecessary components based on assumed scale.

ScaleAtlas uses the standard [Agent Skills directory structure](https://agentskills.io/specification). The core instructions are in <code>SKILL.md</code>, and its helper scripts use only the Python standard library. Coding agents supporting this format can load it according to their own discovery rules. Agents without automatic discovery can directly read <code>SKILL.md</code> and invoke the scripts. The repository's <code>agents/openai.yaml</code> provides only optional OpenAI interface metadata.

**Suitable for** teams and individuals who want their coding agents to consistently respect real project constraints.

**Not included:** load testing, specialized concurrency defect checks, or choosing Redis, messaging systems, or a fixed architecture for the user. Performance verification is the responsibility of the separate ScaleProof project.

## Workflow

| Stage | What ScaleAtlas does |
| --- | --- |
| 1 · Scan | Read project files and list languages, dependencies, entry points, and deployment clues |
| 2 · Confirm technology | Confirm with the user which technologies are integrated, merely declared, or planned |
| 3 · Confirm business | Separately confirm users, online users, concurrency, QPS, data volume, and goals |
| 4 · Maintain profile | Update only user-confirmed project facts and flag substantive changes |
| 5 · Support development | Consult the profile and comparable benchmarks during design, coding, testing, and review |

Total users, simultaneously online users, concurrent requests, and QPS are recorded separately. Missing evidence or data remains unknown; precise capacity is not inferred.

## Installation

### Codex installation

Use the Skill Installer in Codex:

    $skill-installer --url https://github.com/xie480/ScaleAtlas/tree/v1.1.0/skills/scale-atlas

Then invoke <code>$scale-atlas 初始化当前项目画像</code> (initialize the current project profile). Codex discovers user-level Skills in a new session.

### Installation for other agents

Place the entire <code>skills/scale-atlas</code> directory in the project-level or user-level Skill directory supported by the target agent. If the agent supports the Agent Skills format, follow its discovery rules. Otherwise, ask the agent to read <code>SKILL.md</code> directly. The helper scripts require Python 3.12+.

Typical Codex directory examples:

| Scope | Directory |
| --- | --- |
| Project | <code>&lt;repo&gt;/.agents/skills/scale-atlas</code> |
| User on Windows | <code>%USERPROFILE%\.agents\skills\scale-atlas</code> |
| User on macOS / Linux | <code>~/.agents/skills/scale-atlas</code> |

Other agents may use different directory conventions. Follow their respective Skill installation instructions. Do not overwrite an existing directory of the same name; compare contents before upgrading.

### Continuous use

The user may explicitly invoke the Skill. To read the profile for every project task, add a rule like the following to the project's instruction file (e.g. <code>AGENTS.md</code> for agents supporting it):

> Before requirements analysis, design, coding, refactoring, testing, and review, invoke $scale-atlas and read the persistent profile and comparable verified performance baseline for the current checkout. Initialize the profile if missing. Obtain consent before changing key dependencies, update the profile, and recheck it after completion.

## Run the CLI directly

The scripts require Python 3.12+. Git projects require Git 2.31+.

    python -I -B <skill-directory>/scripts/atlas.py status <project-directory>
    python -I -B <skill-directory>/scripts/atlas.py scan <project-directory>

<code>status</code> only reads the profile, key configuration changes, and baseline status. <code>scan</code> displays technology clues pending confirmation. Use <code>apply</code> to write the profile only after both rounds of user confirmation. See the [data contract](skills/scale-atlas/references/contract.md) for the input format and update rules.

## Data and security

| File | Purpose and write boundary |
| --- | --- |
| <code>.project-context/profile.md</code> | The only project profile written by ScaleAtlas |
| <code>.project-context/performance-baseline.md</code> | Maintained by the future ScaleProof workflow; read-only for ScaleAtlas |
| <code>.project-context/reports/</code>, <code>test-scripts/</code> | Maintained by the future ScaleProof workflow; read-only for ScaleAtlas |

The entire <code>.project-context/</code> directory is added to the project root's ignore rules to prevent the profile from entering Git. If the materials are already tracked, ScaleAtlas stops and prompts for remediation.

In a Git worktree, it scans the current checkout's source and reads the profile from the persistent primary worktree verified by Git common-dir and worktree registration. An independent clone is not treated as the same project even if its directory has the same name. Removing a temporary worktree leaves the profile and performance materials in the primary worktree.

The scanner only reads project files and never runs project code. It does not output values from <code>.env</code>, nor are environment variable values written into the profile. Static detection provides clues pending confirmation, not proof that a service is connected. Dynamic invocation, nonstandard project layouts, and unrecognized components require further agent verification.

ScaleAtlas checks baseline timestamps, commits, and configuration fingerprints. Matching fields alone cannot establish comparable test environments and loads; reports and actual test conditions must also be checked before citing results. Without a comparable baseline, it does not invent performance conclusions.

## Verification

Run from the repository root. Tests use isolated synthetic projects and do not read real production configuration.

    $env:TEMP = $env:TMP = "D:\\Codex\\ScaleAtlas-checks"
    New-Item -ItemType Directory -Force $env:TEMP | Out-Null
    python -B -m unittest discover -s tests -v

All 22 automated tests passed on Windows with Python 3.13, covering empty directories, sensitive values, profile confirmation and updates, ignore rules, baselines, external worktrees, same-name clones, and cleanup.

## Design references

The file format follows the [Agent Skills specification](https://agentskills.io/specification). The design draws on [Conductor](https://github.com/wshobson/agents/tree/main/plugins/conductor) for its context workflow, [Spec Kit](https://github.com/github/spec-kit/blob/main/templates/plan-template.md) for technical constraint checks, and [GSD](https://github.com/gsd-build/get-shit-done/blob/main/get-shit-done/workflows/map-codebase.md) for layered repository scanning. Only methods were adopted; no code or framework was imported.

## Releases

The current stable version is [v1.1.0](https://github.com/xie480/ScaleAtlas/releases/tag/v1.1.0). See [Releases](https://github.com/xie480/ScaleAtlas/releases) for the change history.

### Structured load targets

When initializing or updating the profile, in addition to the natural-language business field, business_targets can confirm total users, online users, in-flight concurrency, peak QPS, target QPS, and row count. Unknown values are null and never guessed. ScaleProof can validate scale using fixed units. Legacy profiles remain readable; numeric values awaiting confirmation count only as partial coverage. See the [contract](skills/scale-atlas/references/contract.md).
