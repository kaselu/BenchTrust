# BenchTrust 实验核验智能体

**Astra 团队 · B39.1**　一个分类实验有多次运行，哪个分数可以用于验收？BenchTrust 先查文书，再取对应的预测表与真值表复算。相同的签批目录中，西岸案例 X01 应采用 R3 的 71/100，换到东岸的 P01 则应采用 R2 的 75/100。缺少关键回执时，系统会保留证据缺口。

本仓库提供 B39.1 工作台、[三个独立 Skill](skills/) 和 [Evidence Guard 原生 Agent 插件](plugins/)。[原始 B39.1 快照](https://github.com/kaselu/BenchTrust/tree/8ea0f3754f847e18e328bc833651b987a7c03da2)可用于复核参赛主程序。

## 运行本机工作台

完整下载或克隆这个仓库。需要 Python 3.11–3.13，默认示例无需安装第三方包或提供 API Key。在仓库根目录执行以下命令。

```sh
cd BenchTrust
python -B -X utf8 -m fieldlab.server
```

浏览器会打开本机页面。若未自动打开，请访问终端显示的完整本机地址。保持终端运行，按 Ctrl+C 退出。Windows 用户还可在根目录双击 `start-windows.bat`，脚本优先使用项目虚拟环境。

1. 在「模型实测回放」选 X01，逐步查看 K75、K46 与 R3 的原始记录。点文号可以对照证据。
2. 切换 P01 对比地点变化，再看 P04 缺少 K46 时如何追问。P02 保留原模型未完成的轨迹。
3. 在 P02 切换到「本地规则核验」，点击「开始核验」。本机应得到 R2、62/100。可下载工程、导出报告，再从「历史与导入」选原工程复验。错配或被修改的报告会被拒绝。

`B32实测` 保存 29 份合成工程及 87 条历史轨迹。`实测回放` 保存 12 份 B39 原始记录，包含 8 次正确数值、3 次正确追问和 1 次未完成。规则复算不改写模型成绩。样例属于已见合成材料，不能据此推断真实业务准确率。

## 可选实时模式

在 Windows x64 使用 Python 3.11。从仓库根目录打开 PowerShell，按顺序执行以下命令。

```powershell
py -3.11 -m venv .\BenchTrust\.venv
& ".\BenchTrust\.venv\Scripts\python.exe" -m pip install -r ".\BenchTrust\requirements-jiuwen.txt" pywin32==312
& ".\BenchTrust\.venv\Scripts\python.exe" -B -X utf8 .\deepseek_local.py --set-key
& ".\BenchTrust\.venv\Scripts\python.exe" -B -X utf8 .\deepseek_local.py --models
.\start-windows.bat
```

密钥通过隐藏输入保存在当前用户的 Windows 凭据管理器，绑定本机安装目录。移动安装目录后需重新配置。鉴权检查只查询模型列表。实时调查会调用 DeepSeek Flash 并产生费用。先在工作台预览发送范围，再按需确认。选中的文书正文、用途代码或另行授权的目标原句、匿名目录及工具观测会发往模型，原始底表留在本机。只使用你有权发送的材料。

每题最多 7 次模型请求、3 份文书、3 个运行。按项目配置估算达到 0.007 美元后不再发起新请求，在途请求仍可能产生费用。遇到用量未知或未结算记录，请停用实时模式并核对本机账本和服务方收据。

## 工具与证据

`fieldlab/workspace.py` 预览并启动调查。`fieldlab/board.py` 和 `benchtrust/lineage_sdk.py` 组织 openJiuwen ReActAgent 与 Runner 调用。`fieldlab/vault.py` 用 SHA-256 校验表格，按唯一 ID 配对复算。`fieldlab/authority.py` 检查用途、签批与适用条件。`verify_product` 按原动作重放报告。签章真伪和索引来源仍需人工确认。

自备 ZIP 需有唯一的 `*.btindex.json`，登记文书、运行和底表。可从工作台下载 X01 查看示例。压缩包上限 20 MiB，展开上限 50 MiB，最多 120 项。建议先用 CSV 和纯文本。

## BenchTrust Evidence Guard 1.0.0

给已有 Agent 增加交付前核验能力。插件接收结构化结论与原始数据，复算分类指标、百分比与相对增幅，检查证据引用、报告版本及适用条件。核心计算无需 API Key。

例如周报把从 64% 到 80% 的变化写成“提升 25 个百分点”，插件会指出实际差值为 16 个百分点，相对增幅为 25%。在仓库根目录执行以下命令，查看四组案例的原始回执与更正结果。

```sh
python -B -X utf8 plugins/examples/run.py
python -I -B -X utf8 -m unittest discover -s plugins/tests
```

[源码与原生 ZIP](plugins/) · [WorkSwarm 安装及 Agent 调用](plugins/docs/安装与调用.md) · [验收记录](plugins/reports/验收报告.md) · [Agentic Hub 资产页](https://agentichub.openjiuwen.com/assets/4f2a899f57a0474089d58edd1c3a2acb)

## 三个独立 Skill

| 目录 | 用途 | Agentic Hub 资产页 |
|---|---|---|
| [prediction-alignment 1.0.2](skills/prediction-alignment/) | 找出两张表中重复、缺失或冲突的 ID，检查类别映射 | [预测样本对齐](https://agentichub.openjiuwen.com/skills/08b2bd494daf407483a1c2ca86acd57d?version=1.0.2) |
| [hidden-regression 1.0.0](skills/hidden-regression/) | 找出总体改善下局部退化的交叉群体 | [隐藏退化群体发现](https://agentichub.openjiuwen.com/skills/05ea9e4f7d4d42c79ffa70eaf1571e59?version=1.0.0) |
| [benchtrust-audit 2.0.0](skills/benchtrust-audit/) | 独立复算分类指标，按用途追溯文书与底表 | [实验可信度审计](https://agentichub.openjiuwen.com/skills/4d138d468b054e9bac95a0f7ab3e042d?version=2.0.0) |

三个目录均可独立使用。表中版本对应本仓库源码。若社区页面无法打开，可直接使用第一列的源码。可将含 `SKILL.md` 的整个目录导入 WorkSwarm，也可按各自的 README 在本机运行。

## 离线验证

在根目录分别运行以下命令。工作台有 6 项发行回归测试，三个技能合计 27 项自测。插件的 97 项测试可用上方命令单独运行。

```sh
python -B -X utf8 skills/prediction-alignment/check.py
python -B -X utf8 skills/hidden-regression/check.py
python -B -X utf8 skills/benchtrust-audit/check.py
cd BenchTrust
python -B -X utf8 -m unittest discover -s tests
```

项目采用 [Apache-2.0](LICENSE) 许可。依赖和使用范围见 [第三方说明](BenchTrust/THIRD_PARTY.md)。
