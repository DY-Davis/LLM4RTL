# LLM4RTL

**Verification-guided, budget-aware RTL optimization.**

LLM4RTL 使用大语言模型提出 Verilog 改写，通过仿真与综合反馈筛选候选，在有限预算内保存最佳可行版本。

**当前版本：v0.1.0。** CLI、LangGraph 多轮流程及真实 EDA 工具链已实现；组合与单时钟样例已使用预置候选完成离线模型集成验证。DeepSeek 适配器已通过模拟 HTTP 测试，尚未进行真实收费模型实验。

## 工作流

```mermaid
flowchart TD
    A["RTL + JSON 配置"] --> B["工具检查、结构分析与基线自检"]
    B --> C["Agent 策略与完整 RTL 生成"]
    C --> D["接口及有效仿真检查"]
    D -->|候选错误且有预算| R["有限修复"]
    R --> D
    D -->|通过| E["Yosys 综合：面积与组合深度"]
    E --> F["记录结果与最佳版本"]
    F --> G{"继续搜索？"}
    G -->|是| C
    G -->|否| H["最终复验与报告"]
```

## 快速运行（Linux / WSL）

需要 Python 3.11+、Yosys/ABC、Icarus Verilog/vvp。已验证环境为 Ubuntu 24.04、Python 3.12.3、Yosys 0.33、Icarus 12.0。

```bash
sudo apt-get update
sudo apt-get install -y yosys iverilog python3-venv
python3 -m venv "$HOME/.venvs/llm4rtl"
source "$HOME/.venvs/llm4rtl/bin/activate"
python -m pip install -r requirements.lock.txt
python -m pip install --no-build-isolation --no-deps -e .
python scripts/fetch_library.py
python -m rtl_opt doctor --config configs/smoke_comb.json
python -m rtl_opt baseline --config configs/smoke_seq.json
python -m rtl_opt batch --configs configs/smoke_comb.json configs/smoke_seq.json
python -m pytest -q
```

以上命令在仓库根目录执行。库获取脚本下载固定提交的 Nangate45 typical Liberty 并核对 SHA-256，文件保留原始版权声明，存放在未提交的 `third_party/`。依赖快照为测试过的 Python 3.12 Linux 环境，其他平台需重新验证。

默认两个配置都使用 **MOCK 预置候选**，不会调用在线模型。坏候选和修复候选用于验证流程，不能据此推断 LLM 的优化效果。

## 接入真实模型

复制 `configs/deepseek.example.json` 为 `configs/local.deepseek.json`，填写实际端点及模型 ID、输入设计和预算。配置路径相对 JSON 文件所在目录解析。

```bash
export LLM4RTL_API_KEY='your-secret-key'
python -m rtl_opt optimize --config configs/local.deepseek.json
```

`.env` 不会自动加载。密钥只从配置指定的环境变量读取，不写入配置快照。真实模式需要显式型号和 HTTPS 端点；未配置密钥会在生成候选前失败。

默认每例最多 8 个新候选、每候选 1 次修复、18 次模型请求；连续 3 个无收益候选可停止。可配置 Token、墙钟及可选费用上限。费用上限需填写有生效日期的输入/输出单价和币种；未知 usage 按保守预留量计入限制，但报告不会称为精确用量。

## 命令

| 命令 | 作用 |
|---|---|
| `doctor --config FILE` | 检查工具与模型配置，不发 API 请求 |
| `baseline --config FILE` | 原始自比较、错误输出变异拒绝、综合与复验 |
| `optimize --config FILE` | 完整多轮优化 |
| `batch --configs FILE ... --output FILE` | 顺序运行多个配置，单例失败隔离，输出汇总 |

退出码：成功完成为 0，运行/批量失败为 1，配置或入口错误为 2。无优化收益仍是合法完成，状态为 `NO_IMPROVEMENT`。

## 输入与输出

- 首个源文件必须包含可编辑 top；其他源文件作为固定依赖。
- 支持整数参数、宏、include 目录、组合逻辑和显式单时钟/复位契约。
- 不支持的多时钟、派生时钟、inout、latch 或不明确初态会被拒绝或要求补充配置。
- 外部 TB 需适配 [采样契约](docs/architecture.md#external-testbench-contract)，失败不会静默退回较弱激励。
- 默认保持接口、signed 属性、复位和逐周期行为。

```text
runs/<run_id>/
  manifest.json            # 输入哈希、源码快照映射、软件版本
  config.json
  doctor.json
  checkpoint.json          # 阶段快照，不代表支持任意节点自动恢复
  events.jsonl
  usage.jsonl              # 有模型请求时创建
  inputs/
  baseline/
  candidates/<id>/rN/
  final/optimized.v
  final/recheck-N/
  summary.json
  report.md
```

原始与候选始终使用相同有效评估器；失败候选不会覆盖最佳版本。最终候选重新仿真和综合，自动激励使用额外随机种子；外部固定 TB 则重跑原 TB。

## 结果解释

**SIM_PASS 是有限激励通过，不是形式等价证明。** 面积来自完整映射单元的库面积之和；深度是寄存器边界切断后的组合单元级数，不是时间延时。未映射单元、缺失报告、X/Z 样本及无效激励不会被当作成功。

首版接受策略为面积严格下降且深度不增加；无可行改进则复验并保留原始版本。完整形式验证、STA、复杂协议与通用多时钟支持留作后续扩展。

## 文档

- [架构与验证契约](docs/architecture.md)
- [版本、项目树与开发记录](docs/development.md)
- [实验结果与质量指标](docs/experiments.md)

运行产物、密钥、本地配置和私有输入默认不提交。本项目不声称任何未经测量的收益或质量分数。
