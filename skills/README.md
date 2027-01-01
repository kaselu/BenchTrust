# 三个可以单独试用的 BenchTrust 技能

[返回工作台](../README.md) · [单独使用 Evidence Guard 插件](../plugins/)

要知道两张表能否一一配对、升级影响了哪些用户，或一份报告能否按原表重算，选对应的一项即可。每项都包含使用说明、脚本、示例或示例生成器、自测和许可证。

以下命令都从**仓库根目录**运行，使用 Python 3.11 至 3.13 的标准库。无需启动工作台、安装插件或填写密钥。系统使用 `python3` 时请替换命令名。

| 想做的事 | 版本与完整用法 | 导入目录与技能说明 |
| --- | --- | --- |
| 对齐标准答案和预测 | [预测样本对齐 1.0.2](prediction-alignment/README.md) | [prediction-alignment](prediction-alignment/SKILL.md) |
| 查找升级后变差的用户群 | [隐藏退化群体发现 1.0.0](hidden-regression/README.md) | [hidden-regression](hidden-regression/SKILL.md) |
| 复查验收文件和原表 | [实验可信度审计 2.0.0](benchtrust-audit/README.md) | [benchtrust-audit](benchtrust-audit/SKILL.md) |

在 WorkSwarm 中选择本地技能导入，选中表中对应的整个目录。每个目录内的 `SKILL.md` 说明何时使用、需要什么输入和怎样解读结果。单独复制一个技能时，请在它的目录内按自己的 README 运行。

## 两张表顺序不同，能直接算分吗？

先用[标准答案](prediction-alignment/examples/test.csv)和[打乱行序的预测表](prediction-alignment/examples/shuffled.csv)配对，再换成[编号重复的预测表](prediction-alignment/examples/duplicate.csv)。

```sh
python -B -X utf8 skills/prediction-alignment/scripts/align.py skills/prediction-alignment/examples/test.csv skills/prediction-alignment/examples/shuffled.csv
python -B -X utf8 skills/prediction-alignment/scripts/align.py skills/prediction-alignment/examples/test.csv skills/prediction-alignment/examples/duplicate.csv
```

第一条命令能配好全部 3 条。第二条会标出预测表第 3、4 行，回到表中可以看到两行的编号都是 `02`。其余 2 条能唯一配对。退出码 1 表示已发现需核对的问题。先向数据提供者确认应保留哪条，再算分。

## 新版多分对了 6 条，为什么还要查？

[升级对照表](hidden-regression/examples/upgrade.csv)的每一行都包含标准答案、旧版和新版预测，以及地区和使用渠道。

```sh
python -B -X utf8 skills/hidden-regression/scripts/scan.py skills/hidden-regression/examples/upgrade.csv
```

80 条记录中，旧版分对 58 条，新版分对 64 条。单看示例地区或手机应用渠道，准确率都没变。把两个条件合起来看，该地区通过手机应用使用服务的 20 条记录里，错误从 2 条增加到 8 条。结果中的 `East` 是模拟地区名，`App` 表示手机应用渠道。可对照[预期输出](hidden-regression/examples/expected.json)查看各组计数。

## 能按验收文件重算一份报告吗？

第一条命令会在仓库旁新建 `benchtrust-audit-demo`，写入三份模拟资料。接着分别检查签收凭证齐全和缺失的情形。再次练习时请给示例目录换一个新名字，并同步修改后两条命令中的路径。

```sh
python -B -X utf8 skills/benchtrust-audit/scripts/example.py ../benchtrust-audit-demo
python -B -X utf8 skills/benchtrust-audit/scripts/audit.py --project ../benchtrust-audit-demo/approved.zip --scope acceptance --output ../benchtrust-audit-demo/approved-result
python -B -X utf8 skills/benchtrust-audit/scripts/audit.py --project ../benchtrust-audit-demo/missing.zip --scope acceptance --output ../benchtrust-audit-demo/missing-result
```

打开各结果目录中的 `audit.html`。第一份资料里 4 条分对 3 条，准确率 75%。第二份的验收说明引用了编号 `Z82` 的签收凭证，资料中缺少这份文件，程序返回退出码 1 并列出待补材料。程序接入时可读取同目录的 `audit.json`。

## 运行三个技能的自测

```sh
python -B -X utf8 skills/prediction-alignment/check.py
python -B -X utf8 skills/hidden-regression/check.py
python -B -X utf8 skills/benchtrust-audit/check.py
```

按顺序分别为 11、5、11 项检查。需要核对报告中的百分比、增幅单位和证据引用时，请看[插件示例](../plugins/examples/)和[调用说明](../plugins/docs/安装与调用.md)。
