# AI Review

AI Review 是一个命令行工具：读取一版 **unified diff / patch 文件**，调用外部 LLM 做文本级代码评审，输出一份可定位、可理解的 Markdown 报告（同时打印到 stdout 并保存为报告文件）。

## 项目定位

- 面向开发者：提交一版代码改动前，检查改动是否引入问题。
- 首版只做最小闭环：**本地 diff 文件 → LLM 评审 → 报告**。
- 不集成 GitHub API / PR、不做 Web UI / 常驻服务、不使用数据库、不做 AST 级分析与自动修复、不包含部署配置。

## 架构分层

| 层 | 模块 | 职责 |
| --- | --- | --- |
| 输入层 | `src/ai_review/diff_input.py` | 读取并解析 unified diff，校验可评审性，计算新增行在**新文件中的行号** |
| 输入层 | `src/ai_review/cli.py` | 命令行入口：参数解析、调用链编排、退出码与错误输出 |
| 交互层 | `src/ai_review/tui.py` | 无参数时的中文菜单：Git 改动采集、选择 diff 文件、内置示例、结果反馈与循环 |
| 评审层 | `src/ai_review/prompt.py` | 组装系统/用户消息，要求 LLM 输出严格 JSON 评审结果 |
| 评审层 | `src/ai_review/llm_client.py` | OpenAI 兼容 Chat Completions 调用（标准库 urllib）、超时、错误分类、JSON 解析 |
| 报告层 | `src/ai_review/report.py` | 渲染 Markdown 报告：结论 + 每条发现的文件/行号/片段/触发条件/影响 |
| 支撑 | `src/ai_review/errors.py` | 领域错误与稳定退出码 |
| 支撑 | `src/ai_review/dotenv.py` | 读取当前目录 `.env`（零依赖解析，进程环境变量优先） |

数据流：`diff 文件 → diff_input.parse_diff → prompt.build_messages → llm_client.LLMClient.review → report.render_report → stdout + 报告文件`。

详见 `docs/architecture.md`。

## 目录职责

```
ai-review/
├── README.md              # 本文档
├── docs/architecture.md   # 架构与数据流说明
├── pyproject.toml         # 打包、依赖与工具配置
├── .env.example           # 环境变量占位（真实密钥只放 .env，已忽略）
├── src/ai_review/
│   ├── cli.py             # CLI 入口与退出码
│   ├── tui.py             # 中文交互菜单（Git 采集 / 选择文件 / 内置示例）
│   ├── diff_input.py      # diff 解析与新行号计算
│   ├── prompt.py          # 评审提示词
│   ├── llm_client.py      # LLM HTTP 客户端与结果解析
│   ├── report.py          # 报告渲染
│   ├── errors.py          # 错误类型与退出码
│   ├── dotenv.py          # 当前目录 .env 的零依赖读取
│   └── data/
│       └── change.diff    # 随包分发的内置示例（菜单选项 4）
├── tests/                 # pytest 单元/集成测试（本地 stub LLM，无外网）
└── examples/              # 可复现示例 diff
    ├── change.diff        # 边界缺陷版：>=100 改成 >100，文档约定保留
    ├── fixed.diff         # 修正版：恢复 >=100，仅调整注释措辞
    └── empty.diff         # 空 diff（仅空白行，用于验证空输入提示）
```

## 环境变量

LLM 凭据由维护者提供，**仅经 `.env` 或环境变量注入，不要写入仓库**。复制 `.env.example` 为 `.env` 后填写即可：

- 工具启动时自动读取**当前工作目录**的 `.env`；不存在或不可读时直接忽略，不影响评审。
- 已存在的同名环境变量优先，`.env` 不会覆盖终端或 CI 中显式导出的值。
- `.env` 支持空行、`#` 注释、`export KEY=VALUE` 前缀和成对单/双引号包裹的值（引号后可跟行内注释）；不支持多行值与变量展开，无 `=` 的行会被跳过。
- 行内注释须以空白分隔（`A=value # 注释`）；未加引号且以 `#` 起始的值（如 `A=#hash`）会被解析为空串，需要保留时请使用引号。
- **信任边界**：请只在可信的工作目录中运行。`.env` 可覆盖 `AI_REVIEW_LLM_BASE_URL`，若 Key 来自环境变量，不受信的仓库可通过该文件把凭据发送到其他地址。

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `AI_REVIEW_LLM_API_KEY` | 是 | 网关 API Key |
| `AI_REVIEW_LLM_BASE_URL` | 是 | OpenAI 兼容地址，含版本段，如 `https://gateway.example.com/v1` |
| `AI_REVIEW_LLM_MODEL` | 是 | 模型名 |
| `AI_REVIEW_LLM_TIMEOUT` | 否 | 请求超时秒数，默认 60 |

在项目外运行时，请将 `.env` 放在启动命令的工作目录，或直接导出环境变量（例如 `set -a; . ./.env; set +a`）。

## 安装与构建（干净环境）

前置：Python 3.10+（开发验证环境为 Python 3.10.0）。安装依赖需要网络。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install --upgrade pip          # Windows
.venv/Scripts/python -m pip install -e ".[dev]"
# .venv/bin/python -m pip install --upgrade pip && .venv/bin/python -m pip install -e ".[dev]"   # macOS / Linux
```

静态检查与测试：

```bash
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m pytest -q
```

> 构建/检查/测试不需要网络与 LLM 密钥（测试使用本地 stub LLM）；**实际运行评审**需要网络与第 8 节的环境变量。

## 使用方式

### 交互菜单（无参数）

在待评审仓库中直接运行：

```bash
.venv/Scripts/python -m ai_review.cli
# 或安装后使用入口命令
.venv/Scripts/ai-review
```

```
请选择要评审的内容
  1  当前仓库的全部改动（已暂存 + 未暂存）
  2  仅已暂存的改动
  3  选择已有的 .diff / .patch 文件
  4  体验内置示例
  0  退出
```

- 选 `1` / `2`：输入仓库路径（回车使用当前目录，也可粘贴其他仓库路径）；工具列出涉及文件后，按回车开始评审。未跟踪的新文件需要先 `git add` 才会纳入。
- 选 `3`：输入已有 `.diff` / `.patch` 文件路径。
- 选 `4`：直接加载随包分发的内置示例，无需输入路径。
- 评审结束后显示结论与报告的完整（绝对）路径，并回到菜单，可连续评审；选 `0` 退出。
- 菜单模式报告写入所选仓库根目录的 `ai-review-report.md`（选项 3/4 为当前目录）；所选范围没有改动时提示并返回菜单，不调用 LLM、不生成报告。
- 无参数且 stdin 非交互（管道/CI）时打印用法并返回 2，不阻塞等待输入。

### 直接传入 diff 文件（非交互）

```bash
.venv/Scripts/python -m ai_review.cli examples/change.diff
# 或安装后使用入口命令
.venv/Scripts/ai-review examples/change.diff
```

- 报告打印到 stdout，同时保存到 `ai-review-report.md`（可用 `-o/--output` 指定路径）。
- 报告先给结论（发现数量或「本次未发现问题」），再逐条列出：文件、新文件行号（无法确定时给函数名/原样片段）、代码片段、触发条件、实际影响。
- 支持任意语言，按文本级评审；示例使用 Python。

## 退出码

| 退出码 | 含义 |
| --- | --- |
| 0 | 评审成功（含「本次未发现问题」） |
| 2 | 输入错误：文件缺失/不可读/非 UTF-8，或 diff 为空、无可评审改动（不调用 LLM） |
| 3 | 配置错误：LLM 环境变量缺失或取值非法 |
| 4 | LLM 调用失败：网关地址无效、鉴权失败、网络不可达、超时、响应不可解析 |
| 1 | 其他错误（如报告文件写入失败） |

失败时退出码非 0，stderr 打印明确原因，**不会**输出「本次未发现问题」这类误导性报告，也不会生成空白报告文件。

> 上述退出码对应带 diff 文件的非交互模式。交互菜单模式下，单次评审失败只提示并回到菜单；选 `0` 退出返回 0；无参数且 stdin 非交互时打印用法并返回 2。

## 复现示例（验收用例）

示例场景：`shipping_fee` 的业务约定是「金额 ≥ 100 免运费」。`examples/change.diff` 把判断从 `>= 100` 改为 `> 100`，文档约定仍保留；`examples/fixed.diff` 恢复 `>= 100`，仅调整注释措辞。

1. **F-1 检出边界缺陷**：配置环境变量后运行 `ai-review examples/change.diff`，报告指出金额恰好为 100 的订单会被收取运费（边界被破坏），并引用 `shipping.py` 与行号/片段。LLM 存在非确定性，验收口径为最多 3 次尝试内至少 1 次命中，建议留存每次运行的输入与输出。
2. **F-2 可定位**：报告中每条发现包含文件路径、行号（新文件行号）、函数名或改动片段、触发条件与实际影响。
3. **F-3 修正后不再误报**：运行 `ai-review examples/fixed.diff`，3 次内至少 1 次不再报告该边界错误；若无其他发现，报告明确写出「本次未发现问题」。
4. **F-4 空输入**：运行 `ai-review examples/empty.diff`，提示「没有可评审的代码改动，请提交包含修改内容的 unified diff/patch 文件后重试。」，退出码 2，且不调用 LLM、不需要环境变量。

## 安全边界与已知取舍

- 只读取命令行指定的 diff 文件，不执行被评审代码，不读取仓库其他文件。
- **diff 内容会发送给外部 LLM 服务**，这是本方案已接受的取舍，请勿提交包含机密信息的 diff。
- LLM 输出存在非确定性；工具以结构化 JSON 约束输出，并在报告中保留定位信息。

## 测试

- 单元测试覆盖：diff 解析与新行号、提示词组装、LLM 错误分类（缺配置/401/超时/断网/不可解析）、报告渲染与缺席字段回退、CLI 退出码矩阵与空输入不调用 LLM、`.env` 加载（注释/引号/优先级/缺失或不可读文件）。
- 集成测试通过本地 `http.server` stub LLM 验证完整链路，不访问外网。
- 菜单测试（`tests/test_tui.py`）以注入输入/输出驱动 `run_menu`，使用临时 Git 仓库覆盖暂存/未暂存/未跟踪文件、无改动回菜单、文件与示例选择、连续评审与非 Git 目录提示。
- 运行：`.venv/Scripts/python -m pytest -q`。
