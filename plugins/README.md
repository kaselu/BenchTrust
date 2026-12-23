# BenchTrust Evidence Guard 1.0.0

**AI 可信证据核验插件**可供其他 Agent 在交付结论前调用。无需启动 BenchTrust 工作台，也无需安装三个 Skill。复算在本地完成，核心逻辑只使用 Python 标准库。

一份周报写着“转化率从 64% 升至 80%，提升 25 个百分点”。`evaluate_claim` 复算得到 **16 个百分点**，返回 `fail` 和 `METRIC_MISMATCH`。25% 是以 64% 为基期的相对增幅。把声明改为 16 个百分点后，同一份证据可以通过这项核验。

## 快速运行

使用 Python 3.11+，从仓库根目录执行。第一条示例命令对比四种场景下更正或补件前后的结果。最后一条故意提交错误声明，预期退出码为 1。

```sh
cd plugins
python -B -X utf8 examples/run.py
python -I -B -X utf8 -m unittest discover -s tests
python -B -X utf8 benchtrust-evidence-guard/guard.py evaluate_claim examples/02_business.json
```

下载源码后还可以直接打开[离线演示](离线演示.html)，逐项查看模型评估、业务周报、质量验收和科研复核的合成案例回执。页面回放已生成的结果，运行上面的命令可独立复算。

## 安装与接入

- [原生安装包](dist/benchtrust-evidence-guard-1.0.0.zip) 与 [插件源码](benchtrust-evidence-guard/) 逐文件一致。完整 ZIP 的 SHA-256 为 `09d1c2b7b64374627c7edf99d027bbc7e5f797d4aaeb66d913cce89377f4fbd6`。
- [安装与调用](docs/安装与调用.md)涵盖 WorkSwarm 隔离安装、`DeepAgent.load_plugin` 和标准输入。[六项工具的协议与错误码](benchtrust-evidence-guard/PROTOCOL.md)说明各项参数、状态和处理建议。
- [Agentic Hub](https://agentichub.openjiuwen.com/assets/4f2a899f57a0474089d58edd1c3a2acb) 于 2026 年 12 月 23 日接收 1.0.0，送审时显示审核中。审核期间可直接从本仓库下载。

## 核验范围

| 工具 | 适用问题 |
|---|---|
| `verify_evidence` | 引用、字段或文件指纹是否与独立参照一致？ |
| `recalculate_metrics` | 对齐样本后，分类指标、百分比或增幅是多少？ |
| `verify_report` | 报告与原始项目、证据和复算值能否对应？ |
| `check_consistency` | 数据是否矛盾，适用范围和前置条件是否满足？ |
| `compare_reports` | 两份报告的证据、指标和结论有哪些变化？ |
| `evaluate_claim` | 在指定证据和条件下，是否允许交付这条结构化数值声明？ |

只有 `evaluate_claim` 返回 `decision=release_within_scope` 才表示所提交的声明通过了指定范围内的核验。调用方负责选择可信数据源、列明必查条件并执行拦截策略。文件指纹只能验证字节一致性。签名真伪及任意自然语言陈述仍需独立审查。

## 可复核记录

在 openJiuwen 0.1.22 与 WorkSwarm 0.2.10 上，实际加载、调用并卸载了 6 个工具。模型选择使用离线脚本替身。97 项单元测试与 108 个新合成案例分别统计，不能据此估计真实业务误判率。

[验收报告](reports/验收报告.md) · [框架记录](reports/acceptance.json) · [架构与安全边界](docs/架构与安全.md) · [与三个 Skill 的分工](docs/生态贡献.md) · [文件校验清单](SHA256SUMS.txt)
