<p align="center">
  <img src="assets/logo.svg" alt="OpenSkyRUA" width="640">
</p>

<p align="center">
  <b>让任何模型，通过同一道安全闸门，控制真实或仿真机器人。</b><br/>
  一个轻量、离线可跑、可审计的开源 Robot-Use Agent（RUA）harness。
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+"></a>
  <img src="https://img.shields.io/badge/runtime%20dependencies-0-2ea44f.svg" alt="Zero runtime dependencies">
</p>

<p align="center">
  中文 · <a href="README.md">English</a> ·
  <a href="#demo-展示">Demo</a> ·
  <a href="#效果与实验结果">效果</a> ·
  <a href="docs/architecture.md">架构</a> ·
  <a href="docs/live.md">Live 模式</a> ·
  <a href="docs/safety.md">安全</a> ·
  <a href="docs/mcp.md">MCP</a>
</p>

RUA（Robot-Use Agent）让机器人像 CUA 使用电脑一样被使用。**OpenSkyRUA** 是一个刻意做小的
harness：你用一句任务、一个机器人适配器和任意流式聊天模型，得到一个完整的
`观察 → 规划 → 安全检查 → 执行 → 再观察` 闭环。

它受 [Freefall](https://github.com/walidboulanouar/freefall) 的模型无关 CUA harness
设计启发，并借用 [OpenRUA](https://github.com/terminalworld/OpenRUA) 的 Robot-Use Agent
视角。它的取舍是：**不要代码工作区、不要容器编排、不要模型工具调用 API**，只保留一条
可审计的动作通路。核心仅使用 Python 标准库（Python 3.10+），没有运行时依赖。

除同步回合引擎外，`rualite live` 还提供参考 Freefall Live mode 的**全双工 Live 会话**：
后台持续采样机器人、模型流式输出时异步执行命令，并允许操作员在会话中输入新指令打断
当前计划。当前模型提供方仍是请求/响应式聊天接口，因此全双工在 agent 运行时层实现；
详细边界见 [Live 模式](docs/live.md)。

> **当前状态：** v0.1.0 预览版。核心测试全部离线通过，内置仿真、全双工 Live 和 LIBERO
> 仿真验证都已有可复现入口。项目不是安全认证系统，真实硬件执行前必须先接入硬件急停。

> **兼容性说明：** 项目品牌由 **RUA Lite** 更名为 **OpenSkyRUA**。为不破坏已有脚本，
> Python 导入仍为 `rua_lite`，发行包仍为 `rua-lite`，CLI 仍为 `rualite`（别名
> `rua-lite`），环境变量前缀仍为 `RUA_LITE_*`，MCP 标识和 benchmark schema 也保持兼容。
> 历史 benchmark 归档、图表及 schema 保留原名称。

## 目录

- [项目简介](#项目简介)
- [核心特性](#核心特性)
- [快速开始](#快速开始)
- [Demo 展示](#demo-展示)
- [全双工 Live 模式](#全双工-live-模式)
- [效果与实验结果](#效果与实验结果)
- [使用指南](#使用指南)
- [安全模型](#安全模型)
- [项目结构](#项目结构)
- [开发与测试](#开发与测试)
- [限制与路线图](#限制与路线图)
- [文档](#文档)
- [与 Freefall 和 OpenRUA 的关系](#与-freefall-和-openrua-的关系)
- [许可与致谢](#许可与致谢)

## 项目简介

OpenSkyRUA 的目标不是重新实现一个机器人中间件，而是把**模型如何控制机器人**这条链路
做得足够简单、足够安全、足够可审计：

- 模型只输出一行一条的文本命令，不调用工具、不执行代码、不获得 shell；
- harness 用固定解析器把命令变成结构化动作，再用确定性安全闸门逐条检查；
- 机器人或仿真器通过统一的 `RobotAdapter` 接口接入；
- 每个模型回合、每行命令、每次闸门判决、动作结果和观察都写入本地日志；
- 同一个核心同时服务同步回合（`Engine`）、全双工 Live（`DuplexEngine`）、CLI 和 MCP。

它适合研究原型、教学、受监督的机器人和仿真验证；不建议直接把它当作无人监督的工业
控制系统。

### 两种运行时

| 运行时 | 入口 | 行为 |
|---|---|---|
| 同步 `Engine` | `rualite run`、`rualite mcp`、`benchmarks/libero/run.py --runtime engine` | 观察 → 流式规划 → 行解析 → 安全闸门 → 执行 → 再观察 |
| 全双工 `DuplexEngine` | `rualite live`、`benchmarks/libero/run.py --runtime live` | 持续观察、模型生成与动作执行并行，操作员可在任意时刻打断并重新指令 |

两种运行时共享同一套命令语法、安全闸门、模型提供方接口、机器人适配器和遥测格式；Live
模式只增加了并发与控制交互语义。

### 工作方式

```mermaid
flowchart LR
    T["任务 / 操作员 / MCP"] --> E["Engine 或 DuplexEngine"]
    E --> P["ChatProvider<br/>流式文本"]
    P --> L["逐行命令解析"]
    L --> G["确定性 SafetyGate"]
    G --> A["RobotAdapter"]
    A --> R["机器人 / 仿真器"]
    R -->|"Observation / ActionResult"| E
    E --> O["RunRecorder<br/>JSONL / frames / summary"]
    O --> Y["rualite replay"]
```

一次执行的核心步骤：

1. **观察。** 调用 `robot.observe()`，得到位姿、夹爪状态、手持物体、适配器自定义状态、
   可选相机图像和文本视图。
2. **规划。** 系统提示词说明机器人规格、可用命令、上限和输出格式，模型逐行输出命令。
3. **流式检查与执行。** 每个完整换行到达后立即解析；合法命令通过 `SafetyGate` 后交给
   `robot.act()`。不需要等待整段回复结束。
4. **反馈。** 执行结果、失败/拒绝原因和新观察写入历史，供下一轮模型使用。
5. **审计。** 全过程写入本地运行目录，可用 `rualite replay` 查看时间线和耗时拆分。

Live 模式额外引入后台 Sensor thread、操作员输入队列、Model reader 和唯一的串行执行
worker；完整架构图与流程图见 [实现架构图](docs/diagrams/README.md) 和
[架构文档](docs/architecture.md)。

## 核心特性

- **0 个运行时依赖。** 解析、HTTP 流式请求、MCP stdio、仿真、PNG 相机渲染和事件日志都只
  依赖 Python 标准库。只有可选开发工具和 LIBERO 集成需要额外安装依赖。
- **模型无关。** 只需要模型支持流式文本输出。支持 OpenAI-compatible 接口（OpenAI、
  OpenRouter、DeepSeek、Ollama、LM Studio、vLLM、任意兼容服务）、Anthropic、Gemini，
  以及不需要网络和 API key 的离线 `demo` 规划器；不要求工具调用能力。
- **同步 + 全双工。** 同步 `Engine` 适合稳定回合；`DuplexEngine` 支持后台采样、流式执行、
  操作员插话、丢弃过时排队命令和重新规划。
- **流式命令执行。** 模型还在生成时，完整命令行已经进入解析、检查和执行路径。
- **确定性安全闸门。** 能力、步长、旋转/等待上限、工作区、当前位姿都由代码检查，模型
  不能放宽限制；需要人工确认的动作也不会绕过硬上限。
- **内置离线仿真器。** 平面世界、夹爪、投放区、相机帧和 JSON 场景都可离线运行；也支持
  通过 JSONL 协议接入外部机器人进程。
- **本地可审计。** 每次运行保存模型输入输出、命令、闸门判决、动作、观察和耗时；API key
  和常见凭据形状在日志与错误信息中会被脱敏。
- **为其他 agent 提供 MCP。** `rualite mcp` 通过 stdio 暴露观察、执行、后台任务和停止
  工具，可被 Claude Code、Codex、Cursor 等客户端使用。
- **可选的 LIBERO 验证。** 在真实 LIBERO 仿真环境中提供高层抓放适配器、benchmark
  runner、DeepSeek/脚本对照结果和全双工 Live 演示；核心包不因此增加依赖。

## 快速开始

环境要求：**Python 3.10+**。核心无需第三方运行时依赖；做开发和可选 LIBERO 验证时再安装
对应工具。

在仓库根目录执行：

```bash
python -m pip install -e .

# 不需要 API key、网络或第三方依赖
rualite demo
rualite demo "Pick up the blue cube and place it in the drop zone."
rualite demo --scene examples/worlds/warehouse.json
```

`rualite demo` 使用内置的离线脚本规划器（不是语言模型）和平面仿真器，完整走一遍流式
命令、安全闸门、夹爪、投放区和本地日志。核心输出类似：

```text
[  0.11s] > move_to 0.4427 0.2214
[  0.11s]   ok: moved to (0.443, 0.221)
[  0.11s] > move_to 0.8 0.4
[  0.11s]   ok: moved to (0.800, 0.400)
[  0.11s] > gripper close
[  0.11s]   ok: grasped red_cube
[  0.14s] observation 1: robot at (0.80, 0.40), yaw 0.0°, gripper closed, holding red_cube
[  0.14s] turn 2: planning
...
result: done
summary: Placed red cube in drop zone.
turns: 2  commands: 7  refused: 0  errors: 0
```

运行目录包含完整的逐事件日志、相机帧、提示词和摘要：

```text
runs/20261215-234337-pick-up-the-red-cube-and-place-it-in/
├── task.txt
├── system_prompt.txt
├── events.jsonl
├── summary.json
└── frames/
    ├── frame-0000.png
    ├── frame-0001.png
    └── frame-0002.png
```

查看可读时间线、模型回合延迟、命令结果和闸门耗时：

```bash
rualite replay
```

### 试一个真实模型

`run` 默认是 **dry-run**：模型会收到机器人说明、安全规则和当前观察并输出命令，但命令
不会发给执行器。确认预览后，再加 `--live`：

```bash
# 先预览计划
export OPENAI_API_KEY=...
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL

# 确认后再真正驱动仿真器
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL --live
```

在 PowerShell 中，环境变量写作 `$env:OPENAI_API_KEY = "..."`。完整 provider 列表、配置
和排错见 [模型提供方](docs/providers.md)。

## Demo 展示

| Demo | 仿真环境 | 模型 / 规划器 | 展示重点 |
|---|---|---|---|
| 内置平面仿真 | 内置 `SimAdapter` | 离线 `demo` 规划器 | 完成一次抓放闭环，无需网络或 API key |
| 全双工离线 Showcase | 内置仿真 | 离线 `demo` + 脚本化操作员 | 生成与执行重叠、后台采样、插话和丢弃排队命令 |
| LIBERO Live | 真实 LIBERO-Object task 0 | 离线 `demo:auto`（可切换真实模型） | 动作执行期间操作员更改任务，由 LIBERO 判定成功，并连续逐步录制动作画面 |

### 1. 内置平面仿真

![OpenSkyRUA 离线演示：左边是任务开始时的仿真场景，右边是红色方块被放入投放区后的场景](assets/demo-before-after.png)

```bash
python -m pip install -e .
rualite demo
```

这条路径完全离线：不使用 API key、不联网，也不依赖第三方图像库；像素、相机帧和日志
都由标准库生成。

### 2. 全双工离线 Showcase

这个脚本会故意放慢第一次 `move_to`，让以下事件同时发生：

- 模型仍在生成；
- 机器人已经开始执行第一个动作；
- Sensor thread 继续采样；
- 操作员在动作执行期间发出新任务；
- 当前计划被中断，尚未开始的排队命令被丢弃；
- 新计划完成目标。

```bash
python -m pip install -e .
python examples/duplex_demo.py
```

实际运行摘要：

```text
final status: done
final summary: Placed blue cube in drop zone.
operator directives accepted: 1
queued commands dropped when steering arrived: 1
background sensor samples: 10
sensor samples while an actuator call was in flight: 9
blue cube in drop zone: True
```

完整源码与可复现事件见 [examples/duplex_demo.py](examples/duplex_demo.py)。

### 3. LIBERO 真实仿真 Live

![OpenSkyRUA 在 LIBERO 仿真环境中的全双工 Live 演示（连续逐步录制）](benchmarks/libero/results/live-demo/demo.gif)

运行场景为 LIBERO-Object task 0、初始状态 0：

1. 初始任务是不完整的 `Pick up the alphabet soup.`。
2. 第一个 `move_to` 执行期间，脚本化操作员调用 `submit_user_text()`，改为官方任务：
   `pick up the alphabet soup and place it in the basket`。
3. 旧计划中尚未开始的 `gripper close` 被丢弃，正在执行的 `move_to` 继续完成。
4. 重新规划后放下 alphabet soup，`env.check_success()` 返回 `True`。

实际运行摘要：

```text
engine status: done
engine summary: Placed alphabet soup in basket.
LIBERO task_success: True
operator directives: 1  queued commands dropped on steering: 1
background observation samples: 3
turns: 3  commands: 4  denied: 0  errors: 0
```

运行方式（WSL/Linux，需按 [LIBERO README](benchmarks/libero/README.md) 配置环境）：

```bash
export LIBERO_ROOT="$HOME/rua-bench/LIBERO"
export MUJOCO_GL=osmesa
"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/live_demo.py \
  --suite libero_object --task-id 0 --init-state 0 \
  --gif benchmarks/libero/results/live-demo/demo.gif \
  --mp4 benchmarks/libero/results/live-demo/demo.mp4
```

默认使用离线 `demo:auto` 规划器和脚本化操作员，所以不需要 API key；通过 `--provider`
可以切换到真实模型。首个动作被故意放慢 1.5 秒，以便稳定制造插话窗口；该 Demo 展示的
是功能语义，不是性能测量。

GIF 和 MP4 是逐步采集的连续录制：每个仿真步之后取一帧（另加初始和最终帧），
取帧使用独立的线程本地 MuJoCo renderer。内嵌 GIF 每两帧取样一次（64 帧、12 fps、
384 px、64 色）；[完整帧率 MP4](benchmarks/libero/results/live-demo/demo.mp4) 保留全部
127 帧、20 fps。
播放按仿真帧而非墙钟时间，因此刻意加入的 1.5 秒延迟和模型等待不会显示为画面冻结。
录制会让本次 Demo 运行更慢；agent 后台 observation 仍然只有状态、没有相机帧。

完整示例源码见 [benchmarks/libero/live_demo.py](benchmarks/libero/live_demo.py)；环境、
运行选项和限制见 [LIBERO README](benchmarks/libero/README.md)。

## 全双工 Live 模式

`rualite live`（别名 `rualite duplex`）把一次任务运行成持续的双向会话：

- 后台 Sensor thread 按 `--observe-interval` 持续调用 `observe()`，记录观察事件；
- 模型还在生成时，完整命令行进入**唯一的串行执行队列**；执行 worker 在每次
  `robot.act()` 前用当时最新的位姿重新通过安全闸门；
- 终端输入新指令（或从 Python 调用 `engine.submit_user_text()`）会放弃当前生成、
  丢弃尚未开始的排队命令，等正在执行的动作结束后，用执行报告、新指令和最新观察重新
  请求模型；
- 默认仍为 dry-run；只有 `--live` 才会驱动执行器；
- 已开始执行的动作不会被抢占，系统会等它结束后再进入新计划。

```bash
# 在仿真器上启动全双工会话；会话进行中可直接输入新指令
rualite live "Pick up the red cube." --provider demo --live --no-render
```

输入 `/stop`（或 `:stop`）与 Ctrl+C 会请求停止；`--no-stdin` 关闭终端插话。Live 会话
默认占用 stdin，所以需要人工确认的动作在没有 `--yes` 时可能被拒绝；若要交互式确认，
请使用 `--no-stdin` 或改用普通 `rualite run`。

**Python 调用：** 在已有 `provider` 和 `robot` 的情况下，可以构造 Live 引擎；在
`engine.run()` 运行期间，可从任意线程提交新指令（同步 Engine 的完整构造示例见下文
[Python API](#python-api)）：

```python
from rua_lite.duplex import DuplexConfig, DuplexEngine

engine = DuplexEngine(
    provider=provider,
    robot=robot,
    config=DuplexConfig(task="Pick up the red cube.", dry_run=False),
)
# 在另一个线程中、engine.run() 尚在运行时：
engine.submit_user_text("Wait, use the blue cube instead.")
```

完整并发模型、事件、适配器契约和操作员输入语义见 [Live 模式](docs/live.md)，流程见
[Live 运行流程图](docs/diagrams/rua-lite-live-flow.png)。

**模型层边界：** 本仓库内置的 OpenAI-compatible、DeepSeek、Anthropic、Gemini 和离线
`demo` 提供方都是请求/响应式聊天接口。一次 HTTP 生成期间，模型收不到新的观察或动作
结果；操作员插话的实现是**中断并重新请求**。因此这里的“全双工”指 agent 运行时同时
感知、执行命令和接收指令，而不是模型 token 级实时输入。原生实时模型连接器（如
OpenAI Realtime / Gemini Live）和语音栈尚未内置。

**适配器并发契约：** 适配器可以声明 `supports_concurrent_io = True`，允许感知与动作
重叠；未声明的适配器会被串行化。LIBERO 适配器仍是同步的：高层 skill 执行期间感知线程
会等待，且离屏相机帧只在环境所属线程渲染。Live 会话的 MCP 入口也尚未提供。

## 效果与实验结果

以下实验都使用 LIBERO 官方 `env.check_success()`，不是排行榜成绩。除特别说明外：

- 任务是 LIBERO-Object / Spatial 的固定任务和固定初始状态，每个 case 运行一次；
- 模型为 DeepSeek-V4.1-Flash（`deepseek:deepseek-flash`），对照是离线脚本规划器
  `demo:auto`；两者使用同一适配器、命令语法和安全闸门；
- 预算为 `max_turns=8`、`max_commands=30`、`max_seconds=120`、`max_tokens=2048`，
  温度 0、`env_seed=0`、vision 关闭；
- 实测机器为 WSL2 Ubuntu、Python 3.10.22、MuJoCo 2.3.7、robosuite 1.4.0、OSMesa。

### LIBERO-Object 30 case

10 个任务 × 初始状态 0、1、2；DeepSeek 和脚本控制各 30 个 case（共 60 个 episode）。

| 指标 | DeepSeek-V4.1-Flash | 脚本控制 |
|---|---:|---:|
| 任务成功 | **27/30（90.0%）** | **27/30（90.0%）** |
| 95% Wilson CI | 74.4%–96.5% | 74.4%–96.5% |
| 平均 turns / case | 5.27 | 2.00 |
| 平均命令数 / case | 5.00 | 4.00 |
| 平均引擎时间 / case | 6.515 s | 1.542 s |
| 平均 tokens / case | 19,136 | 0 |
| 总 tokens | 574,090 | 0 |
| 基础设施 / provider / robot 错误 | 0 | 0 |
| SafetyGate 拒绝 / 检查 | 0 / 150 | 0 / 120 |
| 适配器失败动作 | 4 | 0 |

- 两个 provider 的逐 case 结果 **30/30 一致**；三个失败 case 完全相同：task 2 state 2、
  task 4 states 1 和 2。脚本控制也失败，说明瓶颈在释放/放置技能层，不在模型规划或安全
  闸门。
- 平均 observation 捕获 46 ms，安全闸门检查约 0.012 ms；LIBERO 环境准备约 3.2 s/case，
  与引擎时间分开统计。
- 4 个适配器失败动作是 DeepSeek 在共享失败 case 上的重试抓取，不是安全闸门拒绝。

![LIBERO-Object 30 case 评估总览：任务成功、时间分布、逐案例结果与成本散点](benchmarks/libero/results/evaluation-overview.png)

完整报告：[30-case evaluation](benchmarks/libero/results/evaluation.md)。相关产物还包括
[DeepSeek 30-case demo GIF](benchmarks/libero/results/demo.gif) 和
[分镜图](benchmarks/libero/results/demo-storyboard.png)。

### 跨基准 106 case

覆盖 7 个 suite / variant，每 provider 106 个 case：

| Benchmark | Cases | DeepSeek-V4.1-Flash | 脚本控制 | 逐 case 一致 |
|---|---:|---:|---:|---:|
| LIBERO-Object | 30 | 27/30（90.0%） | 27/30（90.0%） | 30/30 |
| LIBERO-Spatial | 30 | 23/30（76.7%） | 25/30（83.3%） | 26/30 |
| LIBERO-Goal（可执行子集） | 6 | 6/6（100.0%） | 6/6（100.0%） | 6/6 |
| LIBERO-PRO Object-LAN | 10 | 10/10（100.0%） | 10/10（100.0%） | 10/10 |
| LIBERO-PRO Object-Object | 10 | 9/10（90.0%） | 9/10（90.0%） | 10/10 |
| LIBERO-PRO Object-Swap | 10 | 10/10（100.0%） | 10/10（100.0%） | 10/10 |
| LIBERO-PRO Object-Task | 10 | 9/10（90.0%） | 9/10（90.0%） | 10/10 |
| **合计** | **106** | **94/106（88.7%）** | **96/106（90.6%）** | **102/106** |

- 95% Wilson CI：DeepSeek 总成功率 81.3–93.4%，脚本控制 83.5–94.8%。
- 7 行中有 6 行成功数相同；唯一差异是 LIBERO-Spatial，DeepSeek 低 2 个 case。4 个
  case 级分歧全部出现在 Spatial。
- DeepSeek 共使用 **1,827,808 tokens**，平均 17,243/case；平均 5.00 turns/case，对照
  为 2.24。5 个 DeepSeek 失败 case 触及 2,048-token 输出上限。
- 共 **974 次 SafetyGate 检查、0 次拒绝**。DeepSeek 无基础设施错误；脚本控制有 2 个
  仿真器 `robot_error` case。
- 合计是 7 个异构子集的描述性汇总，Object 与其 PRO 变体存在任务重叠，**不是官方
  leaderboard 排名**。Goal 行只覆盖支持单目标 `In`/`On` 任务的 2/10 个任务；LIBERO-PRO
  只覆盖 Object 扰动变体。

完整表格、覆盖说明和原始报告：[cross-benchmark summary](benchmarks/libero/results/cross-benchmark/benchmark-summary.md)。

### Engine vs 全双工 Live：30 case A/B

同一批 LIBERO-Object 30 个 case，使用**离线 `demo:auto` 控制组**和**无操作员插话**的
配置分别运行同步 Engine 与全双工 Live，用来隔离运行时自身的开销：

| 指标 | 同步 Engine | 全双工 Live | Live − Engine |
|---|---:|---:|---:|
| 任务成功 | 27/30（90.0%） | 27/30（90.0%） | 0 |
| 平均引擎时间 / case | 1.551 s | 1.547 s | -0.004 s |
| 平均环境准备时间 / case | 3.197 s | 3.232 s | +0.035 s |
| 30-case 总运行时间 | 144.54 s | 145.56 s | +1.02 s |
| 平均 turns / commands | 2.00 / 4.00 | 2.00 / 4.00 | 0 |
| 平均 observations / case | 3.00 | 4.27 | +1.27 |
| SafetyGate 检查 / 拒绝 | 120 / 0 | 120 / 0 | 相同 |

- 逐 case 结果 30/30 一致；Live 多产生 38 次后台观察。
- 每 case 的 `Live − Engine` 时间差中位数为 +0.001 s，范围为 -0.146 s 到 +0.180 s；
  Live 在 14/30 个 case 更快、15/30 更慢、1 个持平。
- 这组 A/B 的结论是：**在无插话的静态任务上，Live 的运行时开销很小，但没有带来更快的
  全局吞吐或更高的成功率**。它的价值在交互能力，而不是纯静态 benchmark 加速。
- 该 A/B 使用离线脚本控制组和 `demo:auto`；当前仓库尚未包含真实 LLM 的 Live-DeepSeek
  A/B 结果。

完整逐 case 时间、协议和原始报告：[Engine vs Live comparison](benchmarks/libero/results/live-vs-engine/comparison.md)。

## 使用指南

### 命令行

| 命令 | 用途 |
|---|---|
| `rualite demo` | 内置仿真器上的离线演示；不需要 API key |
| `rualite run "TASK" --provider PROVIDER` | 用一个模型跑一个任务；默认 dry-run |
| `rualite run "TASK" --provider PROVIDER --live` | 确认预览后驱动执行器 |
| `rualite live "TASK" --provider PROVIDER` | 启动全双工 Live 会话；同样默认 dry-run，`--live` 才执行 |
| `rualite duplex` | `live` 的别名 |
| `rualite doctor` | 检查 Python、机器人适配器和模型配置 |
| `rualite replay [RUN_DIR]` | 打印指定运行目录（或最近一次运行）的时间线 |
| `rualite mcp` | 启动 stdio MCP server |

常用参数：

- `--provider openai:MODEL`、`--provider deepseek:deepseek-flash` 等用于选择模型；
- `--scene tabletop|corridor|PATH` 选择内置场景或自定义 JSON；
- `--robot-cmd "..."` 使用外部 JSONL 机器人进程；
- `--live` 才允许实际驱动执行器；`--yes` 仅用于自动批准需要确认的动作；
- `--vision` 把最新相机帧附给模型；
- `--max-turns`、`--max-commands`、`--max-seconds`、`--max-tokens` 控制预算；
- `--runs-dir`、`--run-dir` 控制本地日志位置；
- `--observe-interval SECONDS`、`--no-stdin` 是 Live 模式选项。

可选的 LIBERO runner 支持 `--runtime engine|live` 和 `--provider`；环境、运行方式、报告
格式和结果限制见 [LIBERO README](benchmarks/libero/README.md)。同一批 case 的 A/B 表可
用 [compare_runtimes.py](benchmarks/libero/compare_runtimes.py) 生成。

### 接入模型

OpenSkyRUA 只依赖 ChatProvider 的**流式文本**接口。内置提供方：

| 提供方字符串 | 默认地址 | 读取的 key 环境变量 |
|---|---|---|
| `openai:MODEL` | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| `openrouter:MODEL` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `deepseek:deepseek-flash` | `https://api.deepseek.com` | `DEEPSEEK_API_KEY` |
| `anthropic:MODEL` | `https://api.anthropic.com/v1` | `ANTHROPIC_API_KEY` |
| `gemini:MODEL` | `https://generativelanguage.googleapis.com/v1beta` | `GEMINI_API_KEY` 或 `GOOGLE_API_KEY` |
| `ollama:MODEL` | `http://127.0.0.1:11434/v1` | 可选 `OLLAMA_API_KEY` |
| `lmstudio:MODEL` | `http://127.0.0.1:1234/v1` | 不需要 |
| `vllm:MODEL` | `http://127.0.0.1:8000/v1` | 可选 `VLLM_API_KEY` |
| `openai-compatible:MODEL` | `--base-url` 或 `RUA_LITE_BASE_URL` | 可选 `RUA_LITE_API_KEY` |
| `demo`（`demo:auto`） | 离线脚本规划器 | 不需要 |

```bash
# 任意 OpenAI-compatible 服务
rualite run "..." --provider openai-compatible:my-model \
  --base-url http://127.0.0.1:8000/v1

# DeepSeek-V4.1-Flash（API 模型 id 是 deepseek-flash）
export DEEPSEEK_API_KEY=...
rualite run "..." --provider deepseek:deepseek-flash
```

- 用 `--api-key-env NAME` 从其它环境变量读取 key；用 `--http-timeout` 设置 HTTP 读超时；
  `--base-url` 必须包含版本路径（如 `/v1`）。
- **不会自动重试**模型请求：重试可能重复执行已经产生的命令。
- API key 只在请求时从环境读取，不写入磁盘；日志和错误中的常见凭据形状会被脱敏。
- `deepseek:DeepSeek-V4.1-Flash` 这类显示名会规范化为 API 模型 id `deepseek-flash`。

更多细节和排错：[模型提供方](docs/providers.md)。

### 命令语法

| 命令 | 含义 |
|---|---|
| `move_to X Y` | 在工作平面内移动到绝对坐标（米）；单次不超过 `limits.max_step_m` |
| `rotate DEG` | 原地旋转相对角度（度，逆时针为正） |
| `gripper open\|close` | 打开或闭合夹爪 |
| `wait MS` | 等待毫秒 |
| `home` | 回到适配器声明的原点 |
| `stop` | 请求立即停止；live 模式下成功时会结束当前运行 |
| `observe` | 请求一份新的观察（只读） |
| `say "TEXT"` | 给人类显示一条短消息，不动机器人 |
| `done "SUMMARY"` | 结束任务并给出总结 |

```text
move_to 0.4419 0.2209
move_to 0.8 0.4
gripper close
```

解析器宽松地接受列表符号、编号、代码围栏、内联代码、函数式写法
（`move_to(0.5, 0.2)`）、智能引号和命令别名（例如 `move`、`turn`、`sleep`、`finish`）。
不认识的第一个词会被当作旁白忽略；已知命令但参数非法会成为 `RejectedLine`，并停止当前
回复的剩余部分。完整语法和错误语义见 [命令语法](docs/command-grammar.md)。

### 机器人适配器与外部桥接

适配器只需实现 `describe`、`observe`、`act`、`close`。`describe` 返回 `RobotSpec`，声明
能力和安全边界；如果声明了 `move_to`，就必须给出 `max_step_m`、`workspace`，且观察中
必须有 `pose`，否则安全闸门会 fail closed。详细字段见
[机器人适配器](docs/robot-adapters.md)。

外部机器人进程通过每行一个 JSON 对象的协议与 harness 通信：

```json
{"id": 1, "method": "describe", "params": {}}
{"id": 2, "method": "observe", "params": {}}
{"id": 3, "method": "act", "params": {"command": "move_to", "args": {"x": 0.2, "y": 0.0}}}
```

成功回复 `{"id": N, "result": ...}`，失败回复 `{"id": N, "error": "..."}`；stdout 只写
协议，日志写 stderr。`examples/sim_bridge.py` 是完整参考实现。

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider demo --robot-cmd "python examples/sim_bridge.py --no-render" --live
```

ROS 2 / Nav2 的示例桥接在 [examples/ros2_bridge.py](examples/ros2_bridge.py)，用法和已知
限制见 [ROS 2 示例](docs/ros2.md)。示例桥接**没有在 CI 中用真实 ROS 2 环境验证**。

### Python API

除了命令行，也可以直接构造同步 `Engine`：

```python
from rua_lite.adapters import SimAdapter
from rua_lite.engine import Engine, RunConfig
from rua_lite.providers import build_provider
from rua_lite.sim import get_scene
from rua_lite.telemetry import RunRecorder

task = "Pick up the red cube and place it in the drop zone."
provider = build_provider("demo")
robot = SimAdapter(get_scene("tabletop"), render=False)
recorder = RunRecorder(task=task)
engine = Engine(
    provider=provider,
    robot=robot,
    config=RunConfig(task=task, dry_run=False),  # 示例中驱动仿真器；真实硬件请先 dry-run
    recorder=recorder,
    printer=print,
)
try:
    result = engine.run()
    print(result.status, "|", result.summary)
finally:
    robot.close()
    provider.close()
    recorder.close()
```

输出示例：

```text
done | Placed red cube in drop zone.
```

Live 运行时使用 `DuplexEngine` 和 `DuplexConfig`，接口与同步引擎类似；操作员输入 API
见 [Live 模式](docs/live.md)。`RunConfig` 的 dry-run 默认值和 CLI 一样，只有显式设为
`False` 或传 `--live` 才会驱动执行器。

### MCP

`rualite mcp` 通过 stdio 提供 MCP 工具，复用同一套安全闸门和引擎：

```bash
claude mcp add rua-lite -- rualite mcp --scene tabletop
```

| 工具 | 作用 |
|---|---|
| `rua_observe` | 获取机器人规格、最新观察和相机图像 |
| `rua_act` | 按行执行命令，返回每行结果和新观察；默认 dry-run |
| `rua_run_task` | 用服务器配置的模型运行后台任务，立即返回任务 id |
| `rua_task_status` / `rua_tasks` | 查询任务状态或列表 |
| `rua_stop` | 请求停止正在运行的任务；live 且空闲时发送机器人 `stop` |

MCP 服务器始终通过 stdio 通信，日志只写 stderr；默认 dry-run，只有 `--live` 才允许
驱动执行器，且不提供 Live 会话。本仓库用手写协议测试和官方 Python MCP SDK 2.3.0 都做过
验证。客户端配置、工具参数和并发语义见 [MCP](docs/mcp.md)。

### 遥测、回放与隐私

- 每次运行：`events.jsonl`（模型请求/响应、解析行、闸门、动作、观察、耗时）、
  `summary.json`、`system_prompt.txt`、`task.txt` 和 `frames/`。
- `rualite replay` 打印模型回合表、机器人命令时间线、各项时钟和最终观察。
- provider key 和常见凭据形状在写入前脱敏；不自动上传任何数据；模拟器和 demo 规划器
  完全离线。
- 事件日志是应用日志，不是防篡改审计记录。详情见 [遥测与回放](docs/telemetry.md)。

## 安全模型

OpenSkyRUA 是给研究、原型和有人监督的机器人任务用的 harness，**不是认证过的安全系统**。
碰撞、物体滑落、地图/定位误差和驱动故障不可能靠一个模型输出解析器消除。机器人本身的
安全控制器和物理急停永远应是最后一道防线。

内置防线：

- **代码里的确定性检查。** 能力、步长、旋转/等待上限、工作区、当前位姿；缺失所需声明
  会拒绝命令。人工确认只适用于适配器显式声明的动作，绝不放宽硬上限。
- **默认 dry-run。** `run`、`live` 和 `mcp` 不加 `--live` 不会驱动执行器。dry-run 在第一个
  包含执行命令的模型回合后结束（除非模型先调用 `done`），不会假装机器人状态已经改变。
- **人工确认。** 适配器可通过 `confirm_actions` 指定需要确认的动作；无交互终端或 MCP
  会话默认拒绝这些动作；`--yes` 才会自动批准，仍然不能绕过硬上限。
- **停止路径。** 第一次 Ctrl+C 请求优雅停止；`--estop-file PATH` 监听文件存在；MCP
  `rua_stop`；模型输出 `stop`；异常结束时引擎尽力发送一次 `stop`。
- **不要把观察当成指令。** 提示词明确把机器人观察视为不可信传感器数据；安全不依赖模型
  是否遵守这一点。
- **本地数据。** key 和常见凭据形状会从日志/错误中脱敏；没有遥测上传；图像只发给你选择
  的模型提供方。

已知边界：适配器调用是同步阻塞的，正在执行的长动作无法被另一个请求立刻抢占；
`BridgeAdapter` 在阻塞等待时收不到新的 `stop` 请求。Live 会话的操作员插话可以丢弃尚未
开始的排队命令，但同样不能打断已在执行的动作；并且 Live 默认占用 stdin，所以需要确认
的动作在没有 `--yes` 时可能被拒绝。需要异步取消的硬件必须自己提供取消接口和硬件急停。
完整威胁模型见 [安全模型](docs/safety.md)。

## 项目结构

```text
.
├── src/rua_lite/
│   ├── cli.py                 # rualite 命令行
│   ├── engine.py              # 同步回合引擎
│   ├── duplex.py              # 全双工 Live 运行时
│   ├── commands.py            # 命令语法和行解析
│   ├── safety.py              # 确定性安全闸门
│   ├── providers/             # OpenAI-compatible、DeepSeek、Anthropic、Gemini、demo 等
│   ├── adapters/              # SimAdapter、BridgeAdapter、基础接口
│   ├── sim/                   # 内置平面仿真器和相机渲染
│   ├── mcp/                   # stdio MCP server
│   └── telemetry.py           # 运行日志和 replay 数据
├── examples/
│   ├── duplex_demo.py         # 全双工离线 showcase
│   ├── sim_bridge.py          # 外部机器人 JSONL 桥接示例
│   └── ros2_bridge.py         # ROS 2 / Nav2 示例（未在真实 ROS 2 CI 验证）
├── benchmarks/libero/         # 可选 LIBERO 集成、runner、结果和 Live 演示
├── docs/                      # 架构、Live、安全、提供方、MCP 等文档
├── docs/diagrams/             # 架构图、Live 流程图及其 Mermaid 源文件
├── assets/                    # Logo 和内置仿真截图
├── tests/                     # 208 项离线测试
├── README.md                  # 英文主 README
└── README_cn.md               # 中文 README
```

## 开发与测试

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -t . -v
python -m ruff check src tests examples benchmarks/libero
```

- 测试套件共 **208 项**，完全离线：不联网、不驱动真实输入或硬件。
- CI 矩阵：Linux Python 3.10 / 3.12 / 3.13，Windows Python 3.12，macOS Python 3.12。
- GitHub Actions 定义见 [.github/workflows/ci.yml](.github/workflows/ci.yml)。

可选 LIBERO 环境依赖独立，安装和运行步骤见 [benchmarks/libero/README.md](benchmarks/libero/README.md)；
它不在核心测试套件中，也不影响核心包的零依赖。

## 限制与路线图

- 核心只支持平面动作词汇（`move_to`、`rotate`、`gripper` 等）；没有代码生成、技能库、
  力控或运动学规划。LIBERO 示例增加了高层抓放技能，但没有向模型暴露 3D 末端控制、侧向
  抓取或旋转。
- 内置仿真器是确定性的运动学世界，没有碰撞和动力学真实性；不要把它当作物理真实性
  测试平台。
- `--yes` 会预先批准所有被适配器标记为需要确认的动作；只在受控环境使用。
- 动作不可抢占；Live 可以丢弃排队命令，但不能打断正在执行的动作。桥接进程阻塞期间的
  `stop` 也无法送达。硬件急停仍然必要。
- Live 的全双工在运行时层实现；内置模型提供方仍是请求/响应式聊天接口，不支持在一次
  生成中接收实时观察，也没有语音/屏幕采集。原生 realtime provider 连接器尚未内置；后台
  采样和帧保存会带来额外开销。MCP 目前不提供 Live 会话。
- 观察图像只发送最新一份；视觉模型可以收到可选的相机帧，但文本提示词里不会出现历史
  图像。
- ROS 2 示例需要真实的 ROS 2 / Nav2 环境才能运行，CI 只做静态检查。
- LIBERO 示例需要 Linux/WSL、Python 3.10 和较大的可选依赖；它只运行简单的单目标抓放
  任务，结果不是排行榜成绩，也不在核心测试套件中。当前 Live 的定量 A/B 只有离线脚本
  控制组，真实 LLM 的 Live A/B 尚未纳入仓库结果。
- 不是安全认证、医疗或工业控制系统。

路线图（探索性问题，不是承诺）：更丰富的仿真任务、可声明的安全策略文件、取消/超时
感知的桥接、并发感知适配器、原生 realtime provider 和更完整的 benchmark 适配。

## 文档

- [架构](docs/architecture.md) — 组件、回合生命周期、事件与模式，含当前架构图和 Live 流程图
- [全双工 Live 模式](docs/live.md) — 持续采样、串行执行、操作员插话、并发适配器契约与边界
- [命令语法](docs/command-grammar.md) — 语法、别名、流式解析与错误语义
- [机器人适配器与桥接协议](docs/robot-adapters.md) — Python 接口、`RobotSpec`、JSONL 协议
- [仿真器与自定义场景](docs/simulator.md) — 场景 JSON、动作语义、相机渲染
- [安全模型](docs/safety.md) — 检查规则、确认、停止与威胁模型
- [模型提供方](docs/providers.md) — 提供方、key、流式细节和排错
- [MCP](docs/mcp.md) — 客户端配置、工具和协议行为
- [ROS 2 示例](docs/ros2.md) — Nav2 桥接的用法和限制
- [实现图与源文件](docs/diagrams/README.md) — 架构图、Live 流程图和重新渲染命令
- [LIBERO 示例](benchmarks/libero/README.md) — 可选仿真 benchmark、安装、结果与限制
- [遥测与回放](docs/telemetry.md) — 运行目录、事件、计时和隐私
- [贡献指南](CONTRIBUTING.md) · [安全漏洞](SECURITY.md)

## 与 Freefall 和 OpenRUA 的关系

| | OpenSkyRUA | Freefall | OpenRUA |
|---|---|---|---|
| 领域 | 动作级 Robot-Use Agent harness（可选全双工 Live 会话） | macOS 上的 CUA harness（屏幕 + 语音） | 让 coding agent 通过 ROS 2 使用机器人 |
| 模型接口 | 固定行命令语法 + 流式文本；Live 下操作员可中断并重新请求 | 屏幕/语音 + 多提供方，含实时/计算机使用模型 | 原生 coding agent（Claude Code、Codex 等） |
| 并发与交互 | Live：传感器线程 + 操作员插话 + 串行动作 worker；chat provider 为请求/响应式 | 常驻实时模型、屏幕/语音持续双流 | 由 coding agent 驱动 ROS 2 工具 |
| 运行时 | 单进程、纯标准库 | Python brain + Swift macOS app | Docker 环境、ROS 2、沙箱和 benchmark |
| 安全思路 | 确定性闸门 + dry-run + 仿真 + 确认 | 安全闸门 + 模式 + macOS 权限 | 沙箱/容器、环境与人工设置流程 |
| 擅长 | 小型任务、教学、原型、自定义机器人 | macOS 桌面自动化 | 长时程机器人项目、复杂环境、benchmark |

这些项目是**互补**的，不是直接替代：OpenSkyRUA 不提供代码工作区和容器编排；它用固定命令
语法换取很小的攻击面和更好的可审计性。设计思想受上述项目启发，但本仓库不包含它们的
代码，也与其维护者无隶属关系。对比只描述撰写时的公开定位，详见各项目自己的文档。

## 许可与致谢

OpenSkyRUA 使用 MIT 许可证，见 [LICENSE](LICENSE)。

感谢 [Freefall](https://github.com/walidboulanouar/freefall) 展示了一个以流式命令、
安全闸门和模型无关适配器为核心的 CUA harness；感谢
[OpenRUA](https://github.com/terminalworld/OpenRUA) 推动并明确了 robot-use agent
这一方向。两者均为独立维护的开源项目，具体许可见各自仓库。
