# LLM4RTL

**Verification-guided, budget-aware RTL optimization.**

LLM4RTL 通过结构规则和大语言模型生成 Verilog 候选，结合仿真、等价检查和综合反馈，在有限预算内保存最佳可行版本。

**当前版本 v0.2.5** 支持离线结构优化、结构候选与模型联合搜索、历史复验和 OpenSTA 时序筛选。八个公开案例中，单候选结构模式改善 5 例，另外 3 例采用历史候选重新验证。组合结果的面积合计下降 11.22%，逐例平均下降 6.35%。[实验记录](docs/experiments.md)列出了输入、验证范围及真实模型表现。

## 工作流

```mermaid
flowchart TD
    A["RTL + JSON 配置"] --> B["工具检查、结构分析与基线自检"]
    B --> C["历史候选、结构规则或模型生成 RTL"]
    C --> D["接口、仿真及适用的 SAT 或协议验证"]
    D -->|模型候选出错且有预算| R["有限修复"]
    R --> D
    D -->|通过| E["Yosys 映射与面积、深度、NLDM 初筛"]
    E -->|初筛通过且启用 STA| S["OpenSTA 对比原版建立时间"]
    S --> F["记录结果，仅合格候选可更新最佳版本"]
    E -->|初筛淘汰或未启用 STA| F
    F --> G{"继续搜索？"}
    G -->|是| C
    G -->|否| H["独立复验、重映射、复核已启用的 STA 并输出报告"]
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
| `optimize --config FILE [--from-run DIR]` | 完整多轮优化，可先验证一份历史候选 |
| `structural --config FILE` | 按电路结构生成候选，零模型调用 |
| `replay --config FILE --from-run DIR` | 只复验指定历史候选，不发模型请求 |
| `batch --configs FILE ... --output FILE` | 顺序运行多个配置，单例失败隔离，输出汇总 |

退出码：成功完成为 0，运行/批量失败为 1，配置或入口错误为 2。无优化收益仍是合法完成，状态为 `NO_IMPROVEMENT`。

历史目录须包含之前成功改进的单次运行记录和对应 RTL。系统核对原始源文件哈希及历史终版与候选文件的一致性，再用当前配置重新执行功能检查、综合和已启用的时序检查。历史候选占一个候选名额，模型请求计数保持不变。继续搜索时请确保候选上限大于一。复验后查看 `summary.json` 中的 `status` 和 `best_id`，确认当前约束下是否再次选中。

### 结构优化和组合复验

将 opti_demo 检出到 `third_party/opti_demo` 的 `f6380d5996c515b34ae791de821a6c04987f6cec`，保持原始 case 目录干净。以下示例假定 `sta` 可从 PATH 调用。

```bash
python scripts/benchmark_demo.py structural --structural-candidates 1 --sta sta --out runs/struct
python scripts/benchmark_demo.py structural --structural-candidates 1 --sta sta --prior-map priors.json --out runs/portfolio
```

第一条命令从原始 RTL 开始。第二条需要自备历史记录，`priors.json` 形如 `{"case5":"saved/accu/runs/RUN_ID"}`。路径相对该 JSON 文件解析，键只能使用本批次的上游 case 编号。列出的案例进入 replay，其余案例从原版生成。汇总中的 `mode` 为 `portfolio`，`replay_cases` 说明哪些案例使用了历史记录。

普通 `optimize` 默认将 `structural_candidates` 设为 0。设为 1–8 时，先验证结构候选，模型再从当前最佳版本继续。结构候选占用候选数、时间和耐心预算，不消耗模型调用。纯 `structural` 命令中 0 表示使用可用候选名额。没有匹配规则时，纯结构模式以 `NO_STRUCTURAL_MATCH` 结束并复验原版。通过 `winner_origin`、`structural_planned` 和 `structural_tested` 区分胜出来源、计划数量与执行数量。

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

候选需要通过适用的功能检查、面积严格下降、逻辑深度不增加，并且满足配置的 NLDM 延时上限。组合逻辑使用 SAT 验证，时序电路依赖有限仿真和已配置的协议检查。没有合格改进时复验原版。

### 可选的 OpenSTA 与动态预算

在 JSON 顶层设置 `"sta": "sta"` 或指定可执行文件绝对路径，同时设置 `"sta_period_ns": 10.0`。在演示脚本中可使用 `--sta /path/to/sta --sta-period-ns 10`。启用后，候选还需要满足建立时间要求，且所需周期不高于基线。独立复验会重跑 OpenSTA。报告中 `setup_status` 与 NLDM 的 `timing_status` 分开记录。10 ns 是演示条件，实际设计需要按目标时钟和接口约束评估。当前覆盖 Nangate45 典型库、单上升沿或虚拟时钟的布局前检查。

启用策略和 OpenSTA 后，生成提示包含当前最佳版本的关键路径起止点、最大单门延时和路径上最大的单元输入引脚扇出。对于面积降低、深度不增加且 NLDM 延时超限不超过 5% 的候选，系统额外提取诊断路径。此类候选仍按超限处理。

在 `budget` 中设置 `"adaptive": true` 或在在线演示中指定 `--adaptive-budget`，可对连续无收益的探索提前停止。默认关闭。既有请求、Token 和时间硬上限仍有效。

## 文档

- [架构与验证契约](docs/architecture.md)
- [版本、项目树与开发记录](docs/development.md)
- [实验结果与质量指标](docs/experiments.md)

运行产物、密钥、本地配置和私有输入默认不提交。本项目不声称任何未经测量的收益或质量分数。
