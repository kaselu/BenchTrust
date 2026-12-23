# BenchTrust Evidence Guard · AI 可信证据核验插件

接到一份声称“从 64% 升至 80%，提升 25 个百分点”的周报，Agent 可以在转发前把结论和原始数值交给本插件。复算结果为 **16 个百分点**，相对增幅为 **25%**。只有修正了口径和声明值，结构化交付检查才会通过。

Local, deterministic tools for evidence binding, independent recalculation and pre-delivery checks. No model, API key, external service or BenchTrust installation is needed for the calculations.

## 在 WorkSwarm 中使用

在扩展中安装原生 Agent 插件 `benchtrust-evidence-guard`，新对话选中插件。输入上面的周报案例，要求调用 `evaluate_claim`，显示 `status`、复算值和错误码。这个包提供主动调用的工具，宿主负责在交付前执行检查并遵守决定。没有后台拦截器。

```text
Agent → ToolCard → 只读输入检查 → 独立复算与条件核对 → 核验回执
                                                       ↓
                                          补件 / 更正 / 人工复核 / 限定范围交付
```

六个工具都接收一个对象 `payload`。可直接复制给 `evaluate_claim` 的完整参数如下。

```json
{"payload":{"claim":{"source":"sales","metric":"percentage_points","value":25},"evidence":[{"id":"sales","data":{"before":0.64,"after":0.80}}]}}
```

第一个结果为 `fail`，`issues[0].code` 为 `METRIC_MISMATCH`。将 `value` 改为 `16` 再调用，结果为 `pass`。只有 `evaluate_claim` 的 `decision=release_within_scope` 表示提交的结构化数值及已声明条件通过。上游要独立提供可信来源、必要条件和允许范围。

| 工具 | 核验对象 |
|---|---|
| `verify_evidence` | 引用的证据 ID、预期字段或文件 SHA-256 |
| `recalculate_metrics` | 唯一 ID 配对，分类指标、变化量、百分比和百分点 |
| `verify_report` | 通用结构化报告，或 B39 / B39.1 调查报告与原始 ZIP |
| `check_consistency` | 同一口径下的字段矛盾、范围和条件 |
| `compare_reports` | 同类核验回执或报告的差异，比较完成不表示报告有效 |
| `evaluate_claim` | 将单个指标声明绑定到指定原始数据并检查交付条件 |

## 独立调用

解压后在含 `manifest.json` 的目录，用 Python 3.11+ 运行 `python -B -X utf8 guard.py recalculate_metrics request.json`。`request.json` 内容直接写 `{"data":{"part":9,"total":12},"expected":{"percentage":75}}`。命令行省略外层 `payload`。退出码分别为通过 0、矛盾 1、人工复核 2、无法判断 3。

默认关闭证据文件读取。命令行通过 `--root` 授权，Agent 宿主在启动前设置 `EVIDENCE_GUARD_ROOT` 为独立只读目录。不要授权用户主目录、密钥目录或共享临时目录。多租户应分进程隔离。宿主模型和日志可能记录工具参数，应在交给 Agent 前去标识化。

`manifest.json` 声明六张工具卡，`avatars/` 为图标，`tools/` 为宿主适配、纯标准库核验引擎与安全检查，`guard.py` 为离线入口。详见 [协议与错误码](PROTOCOL.md)。

本插件只检查输入能够支持的结构化关系。哈希相符仅说明字节一致。真实来源、签章、文书语义、未声明的限制和任意自然语言结论仍需独立审查。B39 复核覆盖目录、引用、计数与部分事件，完整调查重放和授权解释请使用对应原版。
