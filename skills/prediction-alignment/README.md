# 预测样本对齐 1.0.2

类别映射文件最大 1 MiB。重复键、去除首尾空白或 Unicode NFC 规范化后重名的键会被拒绝，以免后一个定义覆盖前一个。编码值允许非空字符串或整数。请先确认映射含义，再重新生成报告。

复制整个目录，使用 Python 3.11–3.13，无需安装包、模型或启动服务。以下命令在本目录执行。WorkSwarm 可用本地技能导入整个文件夹。在会话中指定两张 CSV 并说明列名。

    python scripts/align.py examples/test.csv examples/shuffled.csv
    python scripts/align.py examples/test.csv examples/duplicate.csv --output report.json
    python check.py

文件为 UTF-8 CSV，首行列名。单表限制 12 MiB、10 万行、200 列。ID 保留前导零，去首尾空白并按 Unicode NFC 规范化。默认探测 id 或 sample_id，存在两个候选时需指定。不同列名用 --id uid --pred-id user 配合 --label target --truth y_true --prediction result。可传 --fold fold 或 --mapping map.json，后者为原类别到目标编码的 JSON 对象。默认隐藏原始标签示例，确有需要再加 --show-labels。输出文件采用新建模式。

alignment/1.0 给出 test_rows、prediction_rows、paired、verified、counts、evidence 和 summary。行号包含表头。最多给出 15 处定位，计数覆盖全表。重复键整组排除，有效 ID 数不包含空值。合并类别时原始冲突仍保留。退出码 0 为已对齐，1 为异常或证据不足，2 为输入错误。这里仅核验样本归属及真值一致性，分数计算另行进行。

内含六组合成示例，预期输出在 [examples/expected.json](examples/expected.json)。每项依次是退出码、状态、唯一配对数、真值核对通过数和异常计数。目录自带 `pairing.py`，无需安装 BenchTrust。作者团队 Astra。许可证见 [Apache-2.0](LICENSE)。

## 复现一个容易误判的例子

把 `examples/test.csv` 和 `examples/duplicate.csv` 交给助手，问“测试集有 3 条记录，预测表多了一行。能否直接去重算准确率？请给出有问题的行号。”ID `02` 在预测表第 3、4 行重复，两行都不能直接参与唯一配对。共 2 条唯一配对，真值相符 2 条。此时 `suspected` 与退出码 1 表示检查已完成且发现异常，不能任意保留第一条。

再用 `shuffled.csv` 替换预测表。虽然行序不同，3 条记录均可唯一配对且真值相符。`noid.csv` 则表示仅有相同行数，缺少可核验的共同 ID。两种结论可用于预测导出前的质量检查或复现实验的材料验收。

列名不同请先检查输出的 headers 和 missing_roles。例如确认 uid 对应 key 后，用 --id uid --pred-id key --label target --truth truth --prediction pred。缺少预测列时仍检查重复和缺失，查看 counts、evidence 中的行号。对齐成功不代表模型预测正确。
