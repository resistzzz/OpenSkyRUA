<p align="center">
  <img src="assets/logo.svg" alt="RUA Lite" width="640">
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
  中文 · <a href="README.en.md">English</a> ·
  <a href="docs/architecture.md">架构</a> ·
  <a href="docs/live.md">Live 模式</a> ·
  <a href="docs/safety.md">安全</a> ·
  <a href="docs/mcp.md">MCP</a>
</p>

RUA（Robot-Use Agent）让机器人像 CUA 使用电脑一样被使用。**RUA Lite** 是一个刻意做小的
harness：你用一句任务、一个机器人适配器和任意流式聊天模型，得到一个完整的
`观察 → 规划 → 安全检查 → 执行 → 再观察` 闭环。

它受 [Freefall](https://github.com/walidboulanouar/freefall) 的模型无关 CUA harness
设计启发，并借用 [OpenRUA](https://github.com/terminalworld/OpenRUA) 的 robot-use-agent
视角。它的取舍是：**不要代码工作区、不要容器编排、不要模型工具调用 API**，只保留一条
可审计的动作通路。核心仅使用 Python 标准库（Python 3.10+），没有任何运行时依赖。

除同步回合引擎外，`rualite live` 还提供参考 Freefall Live mode 的**全双工 Live 会话**：
后台持续采样机器人、模型流式输出时异步执行命令，并允许操作员在会话中输入新指令打断
当前计划。当前模型提供方仍是请求/响应式聊天接口，因此全双工在 agent 运行时层实现；
边界见下文与 [Live 模式](docs/live.md)。

![RUA Lite 离线演示：左边是任务开始时的仿真场景，右边是红色方块被放入投放区后的场景](assets/demo-before-after.png)

## 60 秒上手

不需要 API key，不需要联网，不需要安装第三方依赖：

```bash
python -m pip install -e .
rualite demo
rualite demo "Pick up the blue cube and place it in the drop zone."
rualite demo --scene examples/worlds/warehouse.json
```

`rualite demo` 使用内置的脚本化规划器（不是语言模型）和平面仿真器，完整走一遍
流式命令、安全闸门、夹爪、投放区和本地日志。核心输出像这样：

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
[  0.14s] done: Placed red cube in drop zone.
...
result: done
summary: Placed red cube in drop zone.
turns: 2  commands: 7  refused: 0  errors: 0
```

每次运行都会创建一个本地目录，包含逐事件 JSONL、相机帧、系统提示词和
`summary.json`：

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

用下面的命令查看可读的时间线、每个模型回合的延迟、每条命令的结果和安全闸门耗时：

```bash
rualite replay
```

## 接真实模型

默认是 **dry-run**：模型会收到机器人说明、安全规则和当前观察，然后输出一行行命令；
命令经过解析和安全检查，但**不会发给机器人**。确认预览后再加 `--live`。

```bash
# 先预览第一版计划
export OPENAI_API_KEY=...
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL

# 确认后，让仿真器真正执行
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL --live
```

用外部进程作为机器人桥接（内置仿真器也可以这样接）：

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider demo --robot-cmd "python examples/sim_bridge.py --no-render" --live
```

接了 ROS 2 / Nav2 的机器人可以看 [docs/ros2.md](docs/ros2.md)，但请先阅读它的
限制，**示例桥接并未在 CI 中用真实 ROS 2 环境验证**。真实硬件执行前必须先接好
硬件急停，并从小步动作开始。

## 全双工 Live 模式（预览）

`rualite live`（别名 `rualite duplex`）把一次任务运行成持续的双向会话：

- 后台传感器线程按 `--observe-interval` 持续调用 `observe()`，并记录观察；
- 模型还在生成时，完整命令行就进入**唯一的串行执行队列**；执行 worker 在每次
  `robot.act()` 前用当时最新的位姿重新过一遍安全闸门；
- 终端里直接输入新指令（或从 Python 调用 `engine.submit_user_text()`）会放弃当前
  生成、丢弃尚未开始的排队命令，等正在执行的动作结束后，用执行报告、新指令和最新
  观察重新请求模型；
- 默认仍为 dry-run，只有 `--live` 才会驱动执行器。stdin 默认留给操作员指令。

```bash
# 在仿真器上启动一个全双工会话；会话进行中可直接输入新指令
rualite live "Pick up the red cube." --provider demo --live --no-render
```

Live 会话使用与普通 `run` 相同的命令语法、安全闸门和预算。输入 `/stop`（或
`:stop`）与 Ctrl+C 会请求停止；`--no-stdin` 关闭终端插话。若要给需要确认的动作
提供交互式确认，请使用 `--no-stdin`（或改用普通 `run`），否则这些动作在没有
`--yes` 时会被拒绝。

**可复现的离线展示：**

```bash
python examples/duplex_demo.py
```

脚本故意放慢第一次动作，让“模型生成仍打开 → 执行已经开始 → 后台传感器持续采样 →
操作员切换到蓝方块 → 排队命令被丢弃 → 新计划完成”完整走一遍，并在末尾打印实际
结果、采样数和被丢弃命令数。源码见
[examples/duplex_demo.py](examples/duplex_demo.py)。

**在真实 LIBERO 仿真环境中：** [benchmarks/libero/live_demo.py](benchmarks/libero/live_demo.py)
使用官方 LIBERO-Object task 0 和已有的高层抓放适配器运行同一个 `DuplexEngine`。它先执行
不完整的请求 “Pick up the alphabet soup.”，在首个动作执行期间由操作员补全为 LIBERO
官方任务；首个计划中尚未开始的 `gripper close` 被丢弃，正在执行的动作继续完成，最终
`LIBERO task_success: True`。运行方式见
[benchmarks/libero/README.md](benchmarks/libero/README.md)。

![RUA Lite 在 LIBERO 仿真环境中的全双工 Live 演示](benchmarks/libero/results/live-demo/demo.gif)

**模型层边界：** 本仓库内置的 OpenAI-compatible、DeepSeek、Anthropic、Gemini 和
离线 demo 提供方都是请求/响应式聊天接口。一次 HTTP 生成期间，模型收不到新的观察或
动作结果；操作员插话的实现是**中断并重新请求**。因此这里的“全双工”指的是 agent
运行时同时持续感知、执行命令和接受指令，而不是模型 token 级实时输入。真正的实时
模型连接器（如 OpenAI Realtime / Gemini Live）和语音栈尚未内置。后台采样会持续
产生观察日志与可选的相机帧，请根据硬件和带宽调整采样间隔。完整语义、并发适配器
契约、事件和限制见 [Live 模式](docs/live.md)。

模拟器也接受[自定义场景 JSON 文件](docs/simulator.md)：

```bash
rualite demo --scene examples/worlds/warehouse.json
```

## 可选：LIBERO 仿真 benchmark 验证

[benchmarks/libero](benchmarks/libero/README.md) 用 [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO)
的真实环境和任务定义验证这条 harness：同一套引擎、安全闸门、流式命令和模型提供方接口，
由模型规划，由 LIBERO 适配器执行高层抓放技能。最新一轮扩展到 **7 个 suite/variant、每个
provider 106 个 case**：LIBERO-Object 与 LIBERO-Spatial（各 10 个任务 × 初始状态 0–2）、
LIBERO-Goal 的 2 个可执行任务（task 6/8 × 状态 0–2），以及 LIBERO-PRO 的 Object-LAN /
Object-Object / Object-Swap / Object-Task（各 10 个任务 × 状态 0）。DeepSeek-V4.1-Flash
为 **94/106（88.7%，95% CI 81.3–93.4%）**，离线脚本规划器对照为 **96/106（90.6%，95% CI 83.5–94.8%）**，逐 case 一致
**102/106**；模型在其中 6 行与对照成功数相同，仅在 LIBERO-Spatial 低 2 个 case
（23/30 vs 25/30）。提供方错误为 0；5 次 DeepSeek 失败触及 2,048-token 输出上限。
逐 bench 结果表、覆盖率说明和原始报告见
[cross-benchmark summary](benchmarks/libero/results/cross-benchmark/benchmark-summary.md)。

更早的 30-case LIBERO-Object 深度评估（**27/30，90.0%，95% Wilson CI 74.4%–96.5%**）
保留了 timing/wall-clock 分析、指标图和 Demo，见
[评估报告](benchmarks/libero/results/evaluation.md)、
[evaluation-overview.png](benchmarks/libero/results/evaluation-overview.png)、
[demo GIF](benchmarks/libero/results/demo.gif) 和
[分镜图](benchmarks/libero/results/demo-storyboard.png)。

![LIBERO-Object 30 case 深度评估总览：任务成功、时间分布、逐案例结果与成本散点](benchmarks/libero/results/evaluation-overview.png)

这不是排行榜结果：对象/区域坐标来自仿真观察（特权状态），
`move_to` / `gripper close` / `gripper open` 是高层抓放技能，只覆盖简单单目标的
`In`/`On` 任务；Goal 行是可执行子集，LIBERO-PRO 也只覆盖 Object 的扰动变体。
核心包仍是零依赖，LIBERO 的运行时依赖只用于这个可选示例。

同一个 LIBERO-Object task 0 还用于演示新的全双工 Live 运行时：
[benchmarks/libero/live_demo.py](benchmarks/libero/live_demo.py) 会在首个动作执行期间接受
操作员补全的官方任务并完成它，运行方式、结果和录屏见
[benchmarks/libero/README.md](benchmarks/libero/README.md)。

同一批 30 个 LIBERO-Object case 也做了同步 Engine 与全双工 Live 的离线控制 A/B（`demo:auto`、
无操作员插话）：两者都是 **27/30**，平均引擎时间 **1.551 s vs 1.547 s**，30-case runner wall
time **144.54 s vs 145.56 s**；Live 的平均观察次数从 3.00 增至 4.27/case。完整结论和逐 case
时间见 [运行时的 A/B 对比报告](benchmarks/libero/results/live-vs-engine/comparison.md)。

## 为什么是 RUA Lite

- **0 个运行时依赖。** 解析、HTTP 流式请求、MCP stdio、仿真、PNG 相机渲染、事件日志
  都只依赖 Python 标准库。装好就能在离线环境、CI 或边缘设备上跑。
- **模型无关。** 只需要模型能流式输出文本。支持 OpenAI 兼容接口（OpenAI、
  OpenRouter、DeepSeek、Ollama、LM Studio、vLLM、任意兼容服务）、Anthropic、Gemini，
  以及零网络、零 key 的离线 demo 规划器。不要求模型支持工具调用。
- **一行一条命令，流式执行。** 模型一边写，harness 一边在完整换行到达后解析、检查并
  执行当前行；不是等整段回复结束才动。
- **全双工 Live 会话（预览）。** 后台持续观察、流式执行、操作员新指令可打断当前计划；
  所有动作进入唯一的串行执行队列，并在执行时重新过安全闸门。操作员插话会丢弃排队中
  的命令，但不会中断已经在执行的动作。内置 chat provider 仍是请求/响应式；全双工
  在运行时层实现，细节与模型层边界见 [docs/live.md](docs/live.md)。
- **确定性的安全闸门。** 每条机器人指令都在代码里按适配器声明的能力、步长、
  旋转/等待上限、工作区和当前位姿检查。是否危险由代码决定，不交给语言模型判断。
  适配器还可以声明哪些动作需要人工确认；确认永远不会放宽硬上限。
- **内置离线仿真器和相机。** 俯视平面世界，无第三方图像库，支持 0.5 m 网格、工作区
  边框、物体/区域标签和逐帧 PNG；自定义 JSON 场景可直接加载。
- **明确的停止路径。** CLI 的 Ctrl+C（第一次请求停止，第二次立即退出）、
  `--estop-file`、MCP 的 `rua_stop`，以及模型输出的 `stop` 行。异常结束时引擎还会
  尽力向适配器发送一次 `stop`。这些都不能替代硬件急停，细节见
  [安全模型](docs/safety.md)。
- **外部机器人桥接。** 机器人驱动可以是一个独立进程，通过每行一个 JSON 对象的标准
  输入/输出与 harness 通信；不限制语言，不需要把 ROS 或硬件 SDK 装进 harness。
- **本地可审计。** 每次运行的模型输入输出、命令、闸门判决、动作结果、观察、耗时和
  相机帧都存在本地 `runs/` 下；模型 API key 和常见凭据形状在日志与错误信息中会被
  脱敏。
- **为其他 agent 提供 MCP。** `rualite mcp` 把观察、执行、后台任务、状态查询和停止
  作为 MCP 工具暴露给 Claude Code、Codex、Cursor 等支持 stdio MCP 的客户端。
- **可选的 LIBERO 仿真验证。** [benchmarks/libero](benchmarks/libero/README.md) 在
  真实 LIBERO 环境中用高层抓放技能运行 LIBERO-Object 及 LIBERO-PRO Object 扰动任务，
  含多初始状态、脚本对照和 Harness 指标；同一套引擎、安全闸门和模型接口，不向核心增加依赖。
- **完整的离线开发路径。** `rualite demo`、`rualite replay` 和整个离线测试套件都不需要
  网络、模型 key 或真实硬件。

## 工作方式

```mermaid
flowchart LR
    T[任务 / CLI / MCP] --> E[Engine]
    E --> P[聊天模型提供方<br/>OpenAI-compatible / DeepSeek / Anthropic / Gemini / demo]
    P -->|逐行文本| C[行命令解析器]
    C --> G[确定性安全闸门]
    G -->|允许 / 已确认| A[RobotAdapter]
    A --> R[机器人或仿真器]
    R -->|观察| E
    E --> L[RunRecorder<br/>JSONL + frames + summary]
    L --> Y[rualite replay]
```

1. **观察。** 引擎调用 `robot.observe()`，得到 `pose`、夹爪状态、手持物体、适配器自定义
   `state`，可能还有相机图像和一个文本视图。
2. **规划。** 系统提示词告诉模型机器人规格、可用命令、各项上限和回复格式。模型每轮
   输出一行行命令。
3. **流式检查与执行。** 每个完整换行到达后立即解析该行。合法执行命令逐个通过
   `SafetyGate`；live 模式下通过后立刻调用 `robot.act()`，并把最新位姿回填给下一条
   命令的步长检查。
4. **反馈。** 一行被拒绝、确认被拒绝、行格式错误或动作失败后，当前回复的剩余行全部
   跳过。下一轮收到 `EXECUTION_REPORT` 和新的观察，再重新规划。
5. **结束。** 模型调用 `done`、只说话不动作、或达到轮数/命令数/时间/连续问题预算时
   结束。

模式：

- `rualite run` 和 `rualite mcp` 默认是 **dry-run**。命令会走过同一套解析和安全检查，
  但不会调用执行器。dry-run 在第一个包含执行命令的模型回合后结束（除非该回合调用了
  `done`），不会假装机器人状态已经改变。
- 加 `--live` 才会真正向适配器发送通过检查的命令。
- `rualite live` / `rualite duplex` 是并发的全双工 Live 会话；它同样默认 dry-run，
  需要 `--live` 才会驱动执行器。见 [Live 模式](docs/live.md)。
- `rualite demo` 面向内置仿真器，使用 live 仿真执行；它没有人身或硬件风险，不需要
  API key 或网络。

更多内部细节见 [docs/architecture.md](docs/architecture.md)。

## 命令语法

| 命令 | 含义 |
|---|---|
| `move_to X Y` | 在工作平面内移动到绝对坐标（米）；每次不得超过 `limits.max_step_m` |
| `rotate DEG` | 原地旋转相对角度（度，逆时针为正） |
| `gripper open\|close` | 打开或闭合夹爪 |
| `wait MS` | 等待毫秒 |
| `home` | 回到适配器声明的原点 |
| `stop` | 请求立即停止；live 模式下成功的 `stop` 会结束当前运行 |
| `observe` | 请求一份新的观察（只读） |
| `say "TEXT"` | 给人类显示一条短消息，不动机器人 |
| `done "SUMMARY"` | 结束任务并给出总结 |

解析器宽松地接受列表符号、编号、行内反引号、代码围栏、函数式写法
（`move_to(0.5, 0.2)`）、智能引号和命令别名，例如 `move`、`turn`、`sleep`、
`finish`。不认识的第一个词会被当作旁白忽略；已知命令但参数非法会成为
`RejectedLine` 并停止当前回复的剩余部分。完整语法、别名和错误语义见
[docs/command-grammar.md](docs/command-grammar.md)。

```text
move_to 0.4419 0.2209
move_to 0.8 0.4
gripper close
```

## 模型提供方

```bash
# 兼容 OpenAI 的任意服务
rualite run "..." --provider openai-compatible:my-model --base-url http://127.0.0.1:8000/v1

# OpenAI / Anthropic / Gemini / OpenRouter / DeepSeek
export OPENAI_API_KEY=...
rualite run "..." --provider openai:YOUR_MODEL

# DeepSeek-V4.1-Flash（API 模型 id 是 deepseek-flash）
export DEEPSEEK_API_KEY=...
rualite run "..." --provider deepseek:deepseek-flash
```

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
| `demo` | 离线脚本化规划器 | 不需要 |

每个提供方都是标准库 HTTP 客户端，使用 SSE 流式响应。可以用 `--api-key-env NAME`
从别的环境变量读 key；用 `--http-timeout` 设置 HTTP 读超时；用 `--vision` 把最新
相机帧附给支持视觉的模型。**不会自动重试**模型请求，因为重试可能重复执行命令。
API key 在请求时从环境读取，不写入磁盘。`deepseek:DeepSeek-V4.1-Flash` 这类显示名
会被规范化为 API 模型 id `deepseek-flash`；也可以用 `--provider` 换任何其他提供方。
完整说明见 [docs/providers.md](docs/providers.md)。

## 安全

RUA Lite 是给研究、原型和有人监督的机器人任务用的 harness，**不是认证过的安全系统**。
碰撞、物体滑落、地图/定位误差、驱动故障都不可能靠一个模型输出解析器消除。机器人
本身的安全控制器和物理急停永远应是最后一道防线。

框架内置的防线：

- **代码里的确定性检查。** 能力、步长、旋转/等待上限、工作区、位姿；缺失任何所需声明
  都会拒绝命令。确认仅适用于适配器显式声明的动作，绝不放宽硬上限。
- **默认 dry-run。** `run`、`live` 和 `mcp` 不加 `--live` 不会驱动执行器。
- **人工确认。** 适配器可以用 `confirm_actions` 指定需要确认的动作。无交互终端或 MCP
  会话默认拒绝这些动作；`--yes` 才会自动批准（仍然不能绕过硬上限）。
- **停止路径。** CLI 第一次 Ctrl+C 请求优雅停止；`--estop-file PATH` 监听文件存在；
  MCP `rua_stop`；模型输出 `stop`；异常结束时引擎尽力发送 `stop`。
- **不要把观察当成指令。** 提示词明确把机器人观察视为不可信传感器数据。安全不依赖
  模型是否遵守这一点。
- **本地数据。** key 和常见凭据形状会从日志/错误中脱敏；没有遥测上传；图像只发给
  你选择的模型提供方。

已知边界：适配器调用是同步阻塞的，正在执行的长动作无法被另一个请求立刻抢占；
`BridgeAdapter` 在阻塞等待时收不到新的 `stop` 请求。Live 会话的操作员插话可以丢弃
尚未开始的排队命令，但同样不能打断已在执行的动作；并且默认占用 stdin，所以需要
确认的动作在没有 `--yes` 时会被拒绝。需要异步取消的硬件必须自己提供取消接口和
硬件急停。完整威胁模型见 [docs/safety.md](docs/safety.md)。

## 机器人适配器

适配器只需实现 `describe`、`observe`、`act`、`close`。`describe` 返回 `RobotSpec`：
能力和安全边界。声明了 `move_to` 就必须给 `max_step_m`、`workspace`，且观察里必须
有 `pose`；否则安全闸门会 fail closed。更详细的字段见
[docs/robot-adapters.md](docs/robot-adapters.md)。

外部进程桥接协议（每行一个 JSON 对象）：

```json
{"id": 1, "method": "describe", "params": {}}
{"id": 2, "method": "observe", "params": {}}
{"id": 3, "method": "act", "params": {"command": "move_to", "args": {"x": 0.2, "y": 0.0}}}
```

成功回复 `{"id": N, "result": ...}`；失败回复 `{"id": N, "error": "..."}`。stdout 只写
协议，日志写 stderr。`examples/sim_bridge.py` 是完整的参考实现。 

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
```

ROS 2 / Nav2 的示例桥接在 [examples/ros2_bridge.py](examples/ros2_bridge.py)，说明和
已知限制见 [docs/ros2.md](docs/ros2.md)。

## 给其他 agent 用：MCP

`rualite mcp` 通过 stdio 提供 MCP 工具，复用同一个安全闸门和引擎：

```bash
claude mcp add rua-lite -- rualite mcp --scene tabletop
```

- `rua_observe`：获取机器人规格、最新观察和相机图像。
- `rua_act`：按行执行命令，返回每行结果和新的观察；默认 dry-run。
- `rua_run_task`：用启动服务器时配置的模型运行一个后台任务，立即返回任务 id。
- `rua_task_status` / `rua_tasks`：查询任务状态或列表。
- `rua_stop`：请求停止正在运行的任务；live 且空闲时向机器人发送 `stop`。

服务器始终通过 stdio 通信，日志只写 stderr；默认 dry-run，`--live` 才允许驱动执行器。
Codex、Cursor 等客户端的配置示例、工具参数、并发和停止语义见 [docs/mcp.md](docs/mcp.md)。
本仓库用手写协议测试和官方 Python MCP SDK 2.3.0 都做过验证。

## 遥测、回放和隐私

- 每次运行：`events.jsonl`（模型请求/响应、每行命令、闸门、动作、观察、耗时）、
  `summary.json`、`system_prompt.txt`、`task.txt`、`frames/`。
- `rualite replay`：打印模型回合表、机器人命令时间线、各项时钟和最终观察。
- 提供方 key 和常见凭据形状会在写入前脱敏；不自动上传任何数据。模拟器和 demo 规划器
  完全离线。
- 事件日志是应用日志，不是防篡改审计记录。详情见 [docs/telemetry.md](docs/telemetry.md)。

## 和 Freefall、OpenRUA 的关系

| | RUA Lite | Freefall | OpenRUA |
|---|---|---|---|
| 领域 | 动作级 Robot-Use Agent harness（可选全双工 Live 会话） | macOS 上的 CUA harness（屏幕 + 语音） | 让 coding agent 通过 ROS 2 使用机器人 |
| 模型接口 | 固定行命令语法 + 流式文本；Live 模式下操作员可中断并重新请求 | 屏幕/语音 + 多提供方，含实时/计算机使用模型 | 原生 coding agent（Claude Code、Codex 等） |
| 并发与交互 | Live 会话：传感器线程 + 操作员插话 + 串行动作 worker；chat provider 为请求/响应式 | 常驻实时模型、屏幕/语音持续双流 | 由 coding agent 驱动 ROS 2 工具 |
| 运行时 | 单进程、纯标准库 | Python brain + Swift macOS app | Docker 环境、ROS 2、沙箱和 benchmark |
| 安全思路 | 确定性闸门 + dry-run + 仿真 + 确认 | 安全闸门 + 模式 + macOS 权限 | 沙箱/容器、环境与人工设置流程 |
| 擅长 | 小型任务、教学、原型、自定义机器人 | macOS 桌面自动化 | 长时程机器人项目、复杂环境、benchmark |

这些项目是**互补**的，不是直接替代：RUA Lite 不提供代码工作区和容器编排；它用固定命令
语法换取很小的攻击面与审计性。设计思想受上述项目启发，但本仓库不包含它们的代码，也
与其维护者无隶属关系。对比仅描述撰写时的公开定位，详见各项目自己的文档。

## 限制

- 核心只支持平面动作词汇（`move_to`、`rotate`、`gripper` 等）；没有代码生成、技能库、
  力控或运动学规划。可选的 LIBERO 示例在其上增加了高层抓放技能层，但没有向模型暴露
  3D 末端控制、侧向抓取或旋转。
- 仿真器是确定性的运动学世界：无碰撞、无动力学。不要把它当作物理真实性测试平台。
- `--yes` 会预先批准所有被适配器标记为需要确认的动作；只在受控环境使用。
- 动作不可抢占；Live 会话可以丢弃排队命令，但无法打断已经在执行的动作。桥接进程
  阻塞期间的 `stop` 无法到达。硬件急停仍是必要的。
- Live 会话的全双工在运行时层实现；内置模型提供方仍是请求/响应式聊天接口，不支持
  在一次生成中接收实时观察，也没有语音/屏幕采集。真正 token 级实时模型连接器尚未
  内置；后台观察采样和可选的帧保存也有额外开销。MCP 工具目前不提供 Live 会话。
- 观察图像只发送最新一份；视觉模型会收到可选的相机帧，但文本提示词里不会出现历史
  图像。
- ROS 2 示例需要真实的 ROS 2 / Nav2 环境才能运行，CI 只做静态检查。
- LIBERO 示例需要 Linux/WSL、Python 3.10 和较大的可选依赖；它只运行简单的单目标
  抓放任务，结果不是排行榜成绩，也不在核心测试套件中。
- 不是安全认证、医疗或工业控制系统。

路线图（探索性问题，不是承诺）包括：更丰富的仿真任务、可声明的安全策略文件、
取消/超时感知的桥接、更多机器人适配器和更完整的 benchmark 适配。

## 文档

- [架构](docs/architecture.md) — 组件、回合生命周期、事件与模式，含当前实现架构图与 Live 流程图
- [全双工 Live 模式](docs/live.md) — 持续采样、串行执行、操作员插话、并发适配器契约与边界
- [命令语法](docs/command-grammar.md) — 语法、别名、流式解析与错误语义
- [机器人适配器与桥接协议](docs/robot-adapters.md) — Python 接口、`RobotSpec`、JSONL 协议
- [仿真器与自定义场景](docs/simulator.md) — 场景 JSON、动作语义、相机渲染
- [安全模型](docs/safety.md) — 检查规则、确认、停止与威胁模型
- [模型提供方](docs/providers.md) — 提供方、key、流式细节和排错
- [MCP](docs/mcp.md) — 客户端配置、工具和协议行为
- [ROS 2 示例](docs/ros2.md) — Nav2 桥接的用法和限制
- [LIBERO 示例](benchmarks/libero/README.md) — 可选仿真 benchmark、安装、结果与限制
- [遥测与回放](docs/telemetry.md) — 运行目录、事件、计时和隐私
- 贡献指南：[CONTRIBUTING.md](CONTRIBUTING.md) · 安全漏洞：[SECURITY.md](SECURITY.md)

## 开发与测试

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -t . -v
python -m ruff check src tests examples benchmarks/libero
```

测试完全离线：不联网、不驱动真实输入或硬件。CI 在 Linux、Windows 和 macOS 上覆盖
Python 3.10、3.12、3.13，运行同一套测试。GitHub Actions 定义见
[.github/workflows/ci.yml](.github/workflows/ci.yml)。

## 许可与致谢

RUA Lite 使用 MIT 许可证，见 [LICENSE](LICENSE)。

感谢 [Freefall](https://github.com/walidboulanouar/freefall) 展示了一个以流式命令、
安全闸门和模型无关适配器为核心的 CUA harness；感谢
[OpenRUA](https://github.com/terminalworld/OpenRUA) 推动并明确了 robot-use agent
这一方向。两者均为独立维护的开源项目，具体许可见各自仓库。
