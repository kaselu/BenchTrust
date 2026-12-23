# 实验可信度审计 2.0.0

Astra 开发。独立版只用 Python 3.11 或更高版本的标准库，无需启动 BenchTrust 服务、配置密钥或安装模型。读取 ZIP 时不解压到磁盘，报告不列出原始样本 ID 和原文。对外分享报告前仍请核对文书编号和文件指纹。

## 先试一次

在技能目录执行以下命令。首条命令在新目录生成三份完全虚构的实验，末条命令运行独立测试。

```text
python -B -X utf8 scripts/example.py demo
python -B -X utf8 scripts/audit.py --project demo/tables.zip --output result1
python -B -X utf8 scripts/audit.py --project demo/approved.zip --scope acceptance --output result2
python -B -X utf8 scripts/audit.py --project demo/missing.zip --scope acceptance --output result3
python -B -X utf8 check.py
```

前两次复算得到 4 条样本中 3 条正确，准确率 75%，宏 F1 约 0.73333333。第三次应提示缺少 `Z82`，不输出正式分数。查看 `audit.html`，或让程序读取 `audit.json`。再次运行请使用新的输出目录。独立版不连接旧版 1.x 的报告服务，补件后重新核验整份 ZIP。

## 输入和边界

- 普通工程的 `test.csv` 含 `id,label`，`predictions.csv` 含 `id,prediction`。支持 `sample_id`、`y_true`、`y_pred` 等明确别名。可另加只有 `id` 的 `train.csv` 核查交集。ID 当文本处理，去首尾空白，按 Unicode NFC 统一形式，保留前导零。发现重复或空 ID、样本集合差异、预测表真值矛盾时停止复算。
- 索引工程含唯一 `*.btindex.json`。`documents` 为文号到 `role,seq,scope,path` 的映射，`runs` 为运行号到测试表与预测表 SHA-256 数组的映射，`tables` 为底表路径列表。具体格式见 `scripts/example.py`。先找对应范围最高序号的 `order`，再沿引用核对附件，最多阅读 3 份文书、复算 3 个运行。支持常见中文分区、审批、撤销、复签和数值门槛。索引由提供方维护，无法独立证明签章、目录和日期真实。复杂表达可能误判，所有选版结果须人工确认。
- 宏 F1 取真实或预测中出现过的所有类别，逐类计算 `2TP / (真实数 + 预测数)` 再等权平均。训练测试 ID 相同只提示可能重叠，无法判断预处理泄漏或训练行为。没有训练表或使用索引模式时，训练集交集显示未检查。
- 推荐 UTF-8 CSV。最多 10 万行、200 列。ZIP 上限 20 MiB，展开总计 50 MiB，单文件 12 MiB，最多 120 项。文书支持 TXT、MD、LOG、CSV、仅含 note 的 JSON 或 JSONL，每份最多 500 字、16 KiB。不会执行脚本、解析宏或联网。

## 结果

退出码 0 对应 `recomputed`。退出码 1 对应 `review`，请查看 `reason`、`issue` 和 `refs`。退出码 2 表示文件、格式或输出目录需要修正。任何状态均不替代正式审批。技能使用 Apache-2.0 许可证。
