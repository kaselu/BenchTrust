# 运行依赖与许可

本源码发行版使用 Apache-2.0 许可。仓库中的样例均为合成数据，历史轨迹按原始结果保留。第三方运行环境与模型服务需自行安装或开通。

| 组件 | 用途和范围 | 许可 |
|---|---|---|
| [CPython](https://www.python.org/) 3.11–3.13 | 工作台与独立技能。离线示例仅用标准库 | PSF License |
| [openJiuwen](https://pypi.org/project/openjiuwen/0.1.22/) 0.1.22 | 可选实时调查使用 ReActAgent、配套工具与 Runner | Apache-2.0 |
| [pywin32](https://pypi.org/project/pywin32/312/) 312 | Windows 本机凭据管理 | PSF License |
| [WorkSwarm](https://pypi.org/project/workswarm/0.2.10/) 0.2.10 | 独立技能导入验证环境。直接运行脚本时无需安装 | Apache-2.0 |
| [PyYAML](https://pypi.org/project/PyYAML/) 与 [PyArrow](https://pypi.org/project/pyarrow/) | 仅用于扩展输入格式，版本见 requirements-formats.txt | MIT、Apache-2.0 |

DeepSeek Flash 是可选的外部推理服务。使用者自行确认服务条款、输入授权和费用。仓库不包含模型权重、密钥、二进制解释器或外部依赖包。
