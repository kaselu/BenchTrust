# BenchTrust 分类模型测试报告助手

**Astra 团队 · openJiuwen 智能体创新大赛**

BenchTrust 帮测试人员把多次分类测试整理成一份可复查的报告。给它**确认文件、标准答案表和系统预测表**，它会查明哪次测试获得了批准，按记录编号逐条对表，列出分错的记录、原表行号和采用这次测试的依据。缺少签字或几份文件说法不一时，联网助手可以引用原话，整理出一段可转给负责人的询问。

例如，网店顾客说“鞋子小了一码，我要退货”，客服系统却把留言转给了查快递的同事。测试员要知道这次测试能否写进对外发布的报告，以及还有哪些留言也转错了。下面用一份网店模拟资料走完这个过程。

[下载完整源码](https://github.com/kaselu/BenchTrust/archive/refs/heads/main.zip) · [使用与部署](docs/使用与部署.md) · [三个独立 Skill](skills/) · [核验插件](plugins/) · [示例资料和调查记录](演示资料/)

## 第一次试用

准备 **Python 3.11 至 3.13** 和现代浏览器。下载后完整解压，保留各目录的相对位置。以下操作只用 Python 标准库，无需密钥，也不会发起模型请求。

**Windows** 双击 [start-windows.bat](start-windows.bat)。在 Windows、macOS 或 Linux 上也可以从源码根目录运行以下命令。系统使用 `python3` 时请替换命令名。

```sh
cd BenchTrust
python -B -X utf8 -m fieldlab.server
```

终端会显示本机网址。浏览器未自动打开时，复制该网址访问。使用期间保持终端打开，结束时按 Ctrl+C。

| 在工作台点击 | 可以核对的结果 |
| --- | --- |
| 看演示案例 → 原稿和盖章件不一致 → 从第一步看 | 原稿暂定用 4 号测试，附件里双方改签了 9 号。点“看原文”可以核对出处。 |
| 看完整结果 → 查看分错的 2 条 | 9 号测试有 25 条留言，23 条分对，准确率 92%。编号 S008 的鞋子和 S020 的外套都应转给办退货的同事。 |
| 复制并修改 → 9 号预测表 → 将 S008 改为办退货 → 用副本在本机重算 | 副本变成 24 条分对，准确率 96%。点“还原原件”回到原结果。 |
| 下载报告 | 将可直接阅读的报告交给同事。需要独立复算时，再点“下载资料包”和“保存复查记录”，把生成的 ZIP 和 JSON 一起交给同事。 |

要核对自己的数据，点“用自己的表格”。可以先点“试填 5 条客服留言”，再换成自己的确认原文、标准答案和预测结果。[表格格式、补签、补表与报告复查](docs/使用与部署.md)

如果拿到的是比赛作品包，解压后双击其中的 `演示导航.html` 即可看视频和体验练习。要处理自己的资料，请按上面的步骤启动源码工作台。

## 联网查证能省下哪一步

打开“客户还没签字” → “对比离线和联网”。这次离线核对提示要补签署记录。联网助手沿着文件引用查到改用 7 号的申请仍在等客户签字，工作台据此整理出一段可以直接复制给客户的询问。

> 您好，客户确认文件里提到，申请改用 7 号测试，尚待客户签字。麻烦发一份已签字或盖章的确认文件，写明最终用哪次测试。谢谢！

测试员可以直接核对原话并发给客户，省下重新翻附件、组织询问的步骤。补入模拟签署件并在本机重算后，7 号测试有 25 条，分对 20 条，准确率 80%。

团队编写了 8 份模拟资料，每份用三种方式各跑一次，保存了 [24 份结果](演示资料/)。其中 4 份可以出分，另 4 份需要补充确认。将各份结果重新导入工作台后，逐一检查分数和询问的复制入口。

| 核对方式 | 可出分的 4 份中算对了几份 | 需确认的 4 份中有几份可直接复制询问 |
| --- | ---: | ---: |
| 本机规则查文件并核算（A） | 4 | 2 |
| 模型先识别一次用途，本机接着查（B） | 4 | 2 |
| 模型逐步查阅文件，本机核算（C） | 4 | 4 |

多出的两份询问来自**客户待签**和**评审否决**。三种方式对能出分的资料算出了相同结果。上面的 92% 衡量网店客服系统把留言分对的比例。

- **核对客户待签** · [资料包](演示资料/N03.zip) · [本机记录](演示资料/N03-A.json) · [一次识别记录](演示资料/N03-B.json) · [多轮查证记录](演示资料/N03-C.json)
- **核对评审否决** · [资料包](演示资料/N02.zip) · [本机记录](演示资料/N02-A.json) · [一次识别记录](演示资料/N02-B.json) · [多轮查证记录](演示资料/N02-C.json)
- **核对网店错误明细** · [资料包](演示资料/N08.zip) · [多轮查证记录](演示资料/N08-C.json) · [用于讲解的留言和类别](演示资料/示例留言.json)

测试原表只含编号和数字类别。团队在实验后补写了网店留言，帮助读者理解“办退货”和“查快递”两个类别。调查和计算使用原始表格。工作台另保留 [12 份早期回放](实测回放/) 和 [更早的三轮记录](B32实测/)，上表只统计本次 8 份资料。

## 怎样从文件得到报告

1. **查依据。** 用户选定用途并授权后，[openJiuwen 的 ReActAgent 和 Runner](BenchTrust/benchtrust/lineage_sdk.py) 运行调查。[模型可用的工具](BenchTrust/fieldlab/board.py)让它根据刚读到的内容决定下一步。网店案例中，模型先读报告说明，再按引用查盖章件，最后提交 9 号测试和确认原话。
2. **核原话、对表。** 工作台检查[签批范围和有效条件](BenchTrust/fieldlab/qualifications.py)、[引用关系](BenchTrust/fieldlab/evidence_links.py)，再按[记录编号计算结果](BenchTrust/fieldlab/vault.py)。两张表行序不同也能配对。[错误明细](BenchTrust/fieldlab/reader.py)同时给出两张表中的行号。
3. **交付和复查。** [工作台](BenchTrust/fieldlab/server.py) 在导出数值报告前通过[插件调用代码](BenchTrust/fieldlab/metrics_guard.py)复算指标。接手人可以用[原资料和复查记录](BenchTrust/fieldlab/workspace.py)重新核对，或在[副本](BenchTrust/fieldlab/copies.py)上试改。

**发起新的联网调查**需要 Windows x64、[openJiuwen 0.1.22](BenchTrust/requirements-jiuwen.txt)、pywin32 312 和 DeepSeek Flash 服务。按[联网配置与费用说明](docs/使用与部署.md#可选的联网调查)把密钥保存在 Windows 凭据管理器。选择“联网查证”后先预览将发送的内容，确认后按用量付费。标准答案表和预测表留在本机。查看已保存的调查过程不会产生新请求。

## 三个独立 Skill 和一个插件

需要给其他项目增加单项检查时，可按[独立试用指南](skills/)运行任一技能，或把含 `SKILL.md` 的对应目录导入 WorkSwarm。工作台交付前核对数字时会直接调用 Evidence Guard 插件。

| 要解决的问题 | 源码和示例 | Agentic Hub |
| --- | --- | --- |
| 预测表里的同一编号出现两次，能和标准答案一一配对吗？ | [预测样本对齐 1.0.2](skills/prediction-alignment/) | [技能页](https://agentichub.openjiuwen.com/skills/08b2bd494daf407483a1c2ca86acd57d?version=1.0.2) |
| 新版总体分对得更多，哪些用户却更常遇到错误？ | [隐藏退化群体发现 1.0.0](skills/hidden-regression/) | [技能页](https://agentichub.openjiuwen.com/skills/05ea9e4f7d4d42c79ffa70eaf1571e59?version=1.0.0) |
| 按验收文件能否重算报告中的分数，还缺哪份签收凭证？ | [实验可信度审计 2.0.0](skills/benchtrust-audit/) | [技能页](https://agentichub.openjiuwen.com/skills/4d138d468b054e9bac95a0f7ab3e042d?version=2.0.0) |
| 准确率从 64% 升到 80%，怎样检查报告里的增幅和单位？ | [Evidence Guard 1.0.0](plugins/) · [原生安装包](plugins/dist/benchtrust-evidence-guard-1.0.0.zip) | [插件页](https://agentichub.openjiuwen.com/assets/4f2a899f57a0474089d58edd1c3a2acb) |

插件提供 [6 个工具](plugins/benchtrust-evidence-guard/PROTOCOL.md)，可核验引用、复算指标、检查报告及适用条件、比对版本和核对交付声明。工作台中点“用原表复查指标”可直接体验。从 64% 升到 80%，正确写法是“增加 16 个百分点”或“相对提高 25%”。插件单次支持最多 2 万条记录。[安装和调用](plugins/docs/安装与调用.md) · [验收记录](plugins/reports/验收报告.md)

## 本机自测

在源码根目录新开终端，依次运行以下命令。三个 Skill 共 27 项检查，插件 97 项，工作台 49 项。示例命令另展示四种场景下更正或补件前后的结果。全程无需模型密钥。

```sh
python -B -X utf8 skills/prediction-alignment/check.py
python -B -X utf8 skills/hidden-regression/check.py
python -B -X utf8 skills/benchtrust-audit/check.py
python -I -B -X utf8 -m unittest discover -s plugins/tests
python -B -X utf8 plugins/examples/run.py
cd BenchTrust
python -B -X utf8 -m unittest discover -s tests
```

[Apache-2.0 许可](LICENSE) · [第三方组件、用途与许可](BenchTrust/THIRD_PARTY.md) · [源码文件校验清单](SHA256SUMS.txt)
