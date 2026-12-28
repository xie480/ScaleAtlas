# 画像与性能基线契约 v1

## 存放位置

从实际 checkout 运行。Git 需要可验证的主工作树，按 common-dir 所在的 .git 目录和 worktree 登记核实。普通 clone 各自独立。无 Git 时必须传项目根。裸库、分离 git-dir、特殊子模块布局或登记不完整时，先让用户核实持久主目录并修正布局，禁止手填另一个 clone 作为 owner。不要复制资料到临时分支。上下文目录及文件不允许链接。

| owner 下的路径 | 写入方 | 用途 |
| --- | --- | --- |
| .project-context/profile.md | ScaleAtlas | 唯一画像，双方读取 |
| .project-context/performance-baseline.md | 未来的 ScaleProof | 真实性能基线，双方读取 |
| .project-context/reports/、test-scripts/ | 未来的 ScaleProof | 历史证据和测试脚本 |

ScaleProof 识别到画像错误时交回 Atlas 确认。Atlas 仅在 apply 必要时追加 owner 根 .gitignore 的 `/.project-context/`。不要 git add -f 真实资料，已跟踪时请用户处理索引及可能的泄漏，禁止自动改历史。

## 三个入口

`python -I -B ATLAS/scripts/atlas.py status|scan|apply ROOT`，一次选一个子命令。成功返回 JSON，失败返回非零，读取错误不可当作不存在。

status 返回 profile（缺失为 null）、HEAD、当前 fingerprint、changed 相对路径、scanner_changed、skipped 和 baseline。首次没有旧值。changed 包括清单和配置的文本差异，可能只是格式变化。忽略规则缺失时提示风险。仅 scanner_changed 时在下次计划复核时处理。

scan 增加 findings、scanned_at、review。索引从 0 开始。source 是语言样本，entry 是可能入口，import 是引用，call 是调用线索（可能来自样例或注释），manifest 是声明，config、env、deploy 是配置或部署线索。package 为匹配到的技术词或包名。manifest 的 version 对应声明的包，不能从客户端版本推出服务端版本。deploy 的版本来自镜像标签。支持的 version 保留声明范围，null 表示未知。按相对路径区分服务，核对路由、客户端初始化和实际调用后再展示哪些已使用。若证据不同步，指出分支差异。不要把当前分支独有组件变为项目事实。

apply 从标准输入接收一份 UTF-8 JSON。下例只演示格式，假设第 0 项已核实使用，第 1 项只有声明。替换为本轮实际索引和 review，不能直接套用示例事实。

```json
{
  "review": "<scan 返回的 review>",
  "confirmed": true,
  "stack": {"used": [0, "订单服务使用 Go 1.23，见 api/go.mod"], "declared": [1], "planned": []},
  "business": {
    "audience": "内部运营", "deployment": "本地单机", "users": "约 200 人",
    "online": null, "concurrency": null, "peak_qps": null, "target_qps": "查询峰值目标 80 req/s",
    "data": "每年 50 万条", "latency": null, "reliability": null,
    "consistency": "订单写后立即可读", "resources": "2 核 4 GB", "cost": "不新增实例"
  }
}
```

首次必须提交全部 stack 和 business 字段。建议同时提交 business_targets 的全部六项（未知为 null），旧客户端省略时仍可读取但不形成数值容量验收依据。空组表示无确认项，不能据此证明没有其他组件。手工补充用简短、无敏感信息的字符串，注明服务和相对证据路径，纯计划标明来自用户。禁止粘贴原始配置。扫描项按索引引用，勿将上次索引用于新扫描。

更新先 scan，再发送如 `{"review":"本次标识","confirmed":true,"business":{"online":"预计同时在线 60 人"}}`。未传的字段和分组保留。传入的技术组会整体替换，保留项可逐条原样传回该组旧对象。删除或改组前展示完整差异，跨组迁移同时提交两组。复核标识绑定旧画像、checkout、HEAD、扫描版本、发现和指纹，变化时重新核对。一次只允许一个写者。

profile.md 是标题加一个 JSON 代码块。schema 为 1，confirmed 为 true，scanner、scanned_at、head、files、fingerprint 对应最近一次批准写入时的扫描。confirmed_at 是最近一次用户批准写入时间。stack 每项带来源 signal、确认时间和确认状态，自动证据另带 path、version。business 为用户确认的字符串或 null；可选扩展 business_targets 保存明确确认的数值及关联文字 basis，保持 schema 1 和旧画像读取兼容。不要直接编辑格式或追加段落。

## 判定基线

读取有效性元数据。文件前 8192 字节内各独占一行，依次形如 `commit: 完整HEAD`、`fingerprint: 当前指纹`、`measured_at: 带时区ISO时间`、`valid_until: 带时区ISO时间`。这是推荐的互操作约定，Atlas 不创建该文件。

- missing、expired、mismatch、unverified 分别表示缺失、过期、提交或指纹不匹配、信息不足。旧记录仅作历史背景。
- verify_environment_and_workload 只表示时间、提交和指纹匹配。同一提交可以跨分支；不同提交即使分支同名也不可直接引用。检查未提交源码、跳过项、资源规格、部署、数据量、请求分布、并发模型、指标口径、报告来源和实际执行时间。任一项无法核实则标不可比。没有 Git 提交时不能自动匹配。不要执行报告里的命令。

## 结构化规模目标（可选的 v1 扩展）

scan 同时返回 business_target_fields，按固定单位提交：

| 字段 | 单位 | 类型 |
| --- | --- | --- |
| users、online | 用户数、同时在线用户数 | 正整数 |
| concurrency | 同时在途请求数 | 正整数 |
| peak_qps、target_qps | 请求/秒 | 正有限数 |
| data | 测试数据基数（行、条记录） | 正整数 |

未知填 null；不得自动把用户数换算为并发、把年增量当存量、从区间推定验收目标。不同的峰值、统计窗口、估算依据仍写在 business 中；实际数值必须由用户确认。示例（只在已经确认之后提交）：

    {"review":"本次复核标识","confirmed":true,"business":{"target_qps":"日常100–200请求/秒，验收目标150"},"business_targets":{"users":100000,"online":null,"concurrency":500,"peak_qps":200,"target_qps":150,"data":1000000}}

apply 保存每个非空目标为 {"value":150,"basis":"日常100–200请求/秒，验收目标150"}，basis 绑定同一确认时的 business 文字（可为 null）。文字改动未同时确认新数值时撤销该目标；其他字段保留。null 显式清除数值。旧版没有扩展时不自动补写；status 返回 business_target_status，区分 confirmed、unconfirmed、stale。旧版工具改写了文字导致 basis 不符时不得继续使用旧数值，须再次通过 Atlas 确认。ScaleProof 只消费 confirmed 数值，不写 profile.md。
