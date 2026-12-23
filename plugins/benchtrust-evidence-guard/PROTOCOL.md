# 输入、回执和错误码 · 1.0.0

## 调用约定

宿主工具使用 `{"payload":{…}}`。下列示例、命令行 JSON 和 `tools.engine.check(operation, payload, root=None)` 直接使用内层对象。所有示例均为合成数据。命令行从文件或标准输入读取 UTF-8，输出可直接解析的 JSON。通过宿主工具传入文件时仅提交授权目录下以 `/` 分隔的相对路径。

## 1　recalculate_metrics

```json
{"data":{"truth":[{"id":"01","label":1},{"id":"02","label":0}],"predictions":[{"id":"02","prediction":0},{"id":"01","prediction":1}],"positive":1},"expected":{"accuracy":1,"macro_f1":1}}
```

`data` 选用下表一行的完整结构。`expected` 可省，提供时每个键均参与复核。准确率等分类指标以 0 到 1 的比例表示。数值必须为 JSON 数字，不接受布尔值或带 `%` 的字符串。

| 数据键 | 指标 | 公式或约束 |
|---|---|---|
| `truth, predictions` | `accuracy, macro_f1` | 对齐 ID 后答对数除以总数，宏 F1 为真实类与预测类并集的逐类 F1 算术平均 |
| 另加 `positive` | `precision, recall, f1` | 指定类别对其余类别。分别为 TP/(TP+FP)、TP/(TP+FN)、2TP/(2TP+FP+FN) |
| `part, total` | `ratio, percentage` | 商及商乘 100。例如 3/4 返回 0.75 和 75 |
| `before, after` | `delta, relative_percent` | 现期减基期，以及差除以带符号基期再乘 100。负基期需自行确认业务口径 |
| 两期都在 [0,1] | `percentage_points` | 差乘 100。0.64 → 0.80 得 16 个百分点，相对增幅为 25% |

每表 1 至 20,000 行，类别并集最多 256。ID、标签可为整数或非空字符串，类型敏感，字符串去首尾空白后做 NFC 归一化，最多 256 个字符。真值列 `label` 也接受 `y_true`、`target`，预测列 `prediction` 也接受 `y_pred`、`pred`。预测行可附 `label` 复核。禁止重复、缺行、额外 ID 和未声明列。返回聚合计数 `counts`，定位编号从 1 开始，不回显样本。

计算以输入 JSON 被 Python 解析后的十进制表示构造分数。数值绝对值至多 10¹⁵，约分后分母至多 10²⁴。声明允许误差为 `min(1e-9, abs(复算值) × 1e-8)`，对零精确比较。请提交未截断的数值。零分母的指标返回 `null` 或无结果，待核指标未定义时为 `unknown`。仅核对绝对变化量时，基期为零不妨碍复算。未指定待核指标时，任何输出指标未定义都会阻止通过。

## 2　verify_evidence

```json
{"scope":"delivery","evidence":[{"id":"Q","scope":"delivery","fields":{"lot":"A17","n":500}}],"refs":[{"id":"Q","fields":{"lot":"A17"}}]}
```

`evidence` 每项有唯一字符串 `id`，并且在 `fields`、`data`、`path` 中只选一项。`fields` 为 1 至 64 个字符串、数值或布尔事实，`data` 为结构化原始数据，`path` 为原件相对路径。可额外声明 `scope` 与 `sha256`。每个 `refs` 项都要给出 `id` 与独立的 `fields` 子集或 `sha256`。单凭引用 ID 不通过。字段匹配检查提交的结构化事实，不从文件自动抽取文意。

```json
{"evidence":[{"id":"F","path":"凭据/验收.txt"}],"refs":[{"id":"F","sha256":"2689367b205c16ce32ed4200942b8b8b1e262dfc70d9bc9fbc77c49699a4f1df"}]}
```

上例文件内容是两个 ASCII 字节 `ok`，没有换行。文件指纹按原始字节计算。对象指纹使用 `hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False).encode("utf-8")).hexdigest()`，在别名转换前计算。`1` 与 `1.0` 序列化可能不同。可信指纹应由调用方从独立渠道提供。

## 3　check_consistency

```json
{"scope":"lab","evidence":[{"id":"A","scope":"lab","fields":{"n":120}},{"id":"B","scope":"lab","fields":{"n":120,"signed":true}}],"conditions":[{"id":"A","field":"n","op":"ge","value":100},{"id":"B","field":"signed","op":"eq","value":true}]}
```

同名 `fields` 键表示相同对象、期间和单位下的同一事实。不同期间应先改成不同字段。要求跨证据同范围，指定 `scope` 时每项均须明确匹配。只有同名事实比较、实际条件核对或有事实的显式范围核对才能通过。`conditions` 逐项逻辑与，`eq` 类型敏感，`gt/ge/lt/le` 只比较数值。可加 `refs`。不推断未声明的审批规则。

## 4　evaluate_claim

```json
{"claim":{"metric":"percentage","value":98,"source":"lot","scope":"delivery"},"evidence":[{"id":"lot","scope":"delivery","data":{"part":196,"total":200}},{"id":"approval","scope":"delivery","fields":{"signed":true}}],"conditions":[{"id":"approval","field":"signed","op":"eq","value":true}]}
```

`source` 必须指向含 `data` 或 JSON 文件 `path` 的证据项。先检查可选 `refs`、同名事实、范围和条件，再独立复算单个指标。若前置步骤失败，`computed_value` 可以为空。外部策略须固定必要证据和条件，不应允许提出结论的模型自行删除必查项。只在此操作且 `decision` 为 `release_within_scope` 时，才具备限定范围内的交付依据。

## 5　verify_report

通用报告使用 `report` 对象或其相对 JSON 路径，配对独立 `project`。先调用 `recalculate_metrics` 获取 `evidence[0].sha256`，由可信数据持有方保留后登记为 `source_sha256`。以下 Python 示例在插件目录内直接运行。

```python
from tools.engine import check

data = {"part": 4, "total": 5}
pin = check("recalculate_metrics", {"data": data})["evidence"][0]["sha256"]
report = {
    "project_id": "A",
    "source_sha256": pin,
    "metrics": {"percentage": 80},
    "claim": {"metric": "percentage", "op": "ge", "value": 75},
}
print(check("verify_report", {"report": report, "project": {"id": "A", "data": data}}))
```

`project` 可用 `path` 替代 `data`，此时以文件字节为准。两侧可同时加相同 `scope`。可选 `claim` 只支持针对已声明指标的单个阈值，精确比较。示例在一次运行中生成数据和指纹仅演示接口，不能据此建立独立信任。

BenchTrust 使用 `{"report":"调查.json","project":{"path":"原始工程.zip","scope":"acceptance","authorized_run":"R3"}}`。`scope`、`authorized_run` 是可选外部约束。支持带 `result.revision` 的 B39、B39.1 原档，校验报告摘要、ZIP 指纹、唯一目录、文书字节和原文、引用、事件顺序及提交记录，按绑定的 CSV 双指纹复算已记录运行及终态计数。未完成、需补证或尚无交付判断时返回 `review`。不解析 Excel 文书或 Parquet 底表，不重做文书语义授权、模型行为、计费和完整状态机重放。已脱敏文书与原文不一致会被保守拦截。

## 6　compare_reports

`{"before":旧对象,"after":新对象}` 中传两份同类完整回执、通用报告或 B39 系列报告。回执和历史报告先检查自摘要。`changes` 提供变化类别和前后摘要，`metric_changes` 提供支持的扁平数值差异。比较成功只代表已完成差异提取。需另调 `verify_report` 检查原件。摘要不提供签名保证。

## 中文别名

支持 `数据、真值表、预测表、正类、样本编号、样本ID、编号、标识、真实值、真值、预测值、预测、分子、分母、基期、现期、声明值、指标、值、结论、引用、证据、来源、范围、条件、字段、字段名、运算符、文件、指纹、报告、工程、工程编号、数据指纹、指标值、旧报告、新报告`。`工程编号` 对应 `project_id`，工程内部的 `id` 用 `编号`。指标可用 `准确率、精确率、查准率、召回率、F1、宏 F1、百分比、百分数、比例、变化量、相对增幅、百分点`。不能同时使用同义键。`fields` 内的业务键不自动翻译。

## 回执和诊断

`status` 为 `pass`、`fail`、`review`、`unknown` 之一，只有 `pass` 才返回 `success=true`。`decision` 依次为 `checked` 或限定交付、`block`、`human_review`、`request_evidence`。`claim` 仅保留指标与来源标识摘要。`expected_value`、`computed_value` 为指标字典或空，`issues` 返回首个阻断原因与可用的编号，`recommendations` 给出修复建议。`evidence` 给出证据序号和摘要，`verification_scope`、`limitations` 界定覆盖范围。`input_sha256` 为请求指纹，`verification_id` 为除自身外的回执指纹。修正后重调并在宿主侧保留两次回执。

| 状态 | 代码 | 处理 |
|---|---|---|
| fail | `METRIC_MISMATCH`, `CONDITION_UNMET`, `SCOPE_MISMATCH` | 核对数值单位、门槛和适用对象 |
| fail | `DUPLICATE_ID`, `SAMPLE_MISMATCH`, `LABEL_CONFLICT`, `DUPLICATE_KEY` | 修正行、重复键与冲突标签 |
| fail | `EVIDENCE_CONFLICT`, `HASH_MISMATCH`, `PROJECT_MISMATCH`, `REPORT_INTEGRITY` | 恢复正确版本并从可信渠道重新绑定 |
| fail | `UNSAFE_PATH`, `UNSAFE_ZIP` | 移除非法路径、链接、加密或嵌套内容 |
| unknown | `NO_ROOT`, `MISSING_FILE`, `MISSING_EVIDENCE` | 由宿主授权或提供缺失原件 |
| unknown | `ZERO_DENOMINATOR`, `UNSUPPORTED` | 澄清口径或人工判断 |
| review | `INVALID_INPUT`, `LIMIT`, `INCOMPLETE`, `INTERNAL` | 修正协议、缩减输入、完成调查或人工排障 |

## 安全和容量

JSON 文件或标准输入上限 4 MiB，深度 24，节点 150,000。传入 SDK 对象还须在宿主入口限制请求体、并发和超时。证据最多 32 项，单文件 8 MiB，总读取 16 MiB。ZIP 只在内存读取，至多 128 项，中央目录 256 KiB，单项 4 MiB，展开总量 16 MiB，压缩比不超过 200 倍。仅 stored 和 deflate。拒绝越界、设备名、链接、加密、异常压缩和冲突路径。文件不执行，Excel 不展开。授权目录应为宿主固定的只读快照，防止并发替换。哈希和汇总数也可能敏感，回执不应默认公开。
