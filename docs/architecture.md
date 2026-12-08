# 架构说明

## 1. 目标与边界

输入一版本地 unified diff/patch，调用外部 LLM 评审改动，输出可定位的报告。首版不接入 GitHub、无常驻服务、无数据库、不做部署；不执行被评审代码；diff 内容会发送给外部 LLM（已接受的取舍）。

## 2. 模块与数据流

```
CLI (cli.py)
  ├─ diff_input.read + parse_diff      读取文本，计算每个新增行在新文件中的行号
  ├─ 可评审性校验                       空/纯空白/无 hunk 的输入 → InputError（退出码 2，不调用 LLM）
  ├─ LLMClient.from_env()              环境变量契约校验 → ConfigError（退出码 3）
  ├─ prompt.build_messages(diff)       系统约束 + diff 原文 + 新增行号索引
  ├─ LLMClient.review(messages)        OpenAI 兼容 POST /chat/completions，temperature=0
  │     └─ parse_response_body         鉴权/网络/超时/解析错误 → LLMError 子类（退出码 4）
  └─ report.render_report(result)      结论 + 逐条发现；缺失行号/片段时从 diff 回退
        └─ stdout + 报告文件（默认 ai-review-report.md）
```

## 3. 输入如何传给评审模块

- `diff_input.parse_diff` 解析 `diff --git`、`---/+++`、`@@ -a,b +c,d @@` 头，逐行按 `+`/`-`/上下文累计新文件行号，仅保留实际有增删行的文件。
- `prompt.build_messages` 将原始 diff 放入用户消息，并附「新增行及新文件行号索引」（`文件:行号: 内容`），要求模型按该索引填写 `findings[].line`。
- 模型必须返回单个 JSON 对象：`summary` 与 `findings[]`（`title/file/line/symbol/snippet/condition/impact`）。

## 4. 评审结果如何形成报告

- `llm_client.parse_response_body` 解析网关信封与 content JSON（容忍 ```json 代码围栏），校验 `findings` 为数组，逐项规范化（行号字符串转整数，非法值置空）。
- `report.render_report` 将每条发现定位到解析后的 diff：路径去 `a/`/`b/` 前缀匹配；缺行号时取该文件首个新增行；缺片段时取对应新增行文本；缺函数名时用 hunk 段头（如 `def shipping_fee(amount):`）。
- 无发现时报告固定写「本次未发现问题」，退出码 0。

## 5. 失败语义

| 场景 | 错误类型 | 退出码 | 行为 |
| --- | --- | --- | --- |
| 文件不存在/不可读/非 UTF-8 | `InputError` | 2 | stderr 明确原因，不调用 LLM |
| diff 为空或无可评审改动 | `InputError` | 2 | 提示重新提交有效输入，不调用 LLM |
| 环境变量缺失/超时值非法 | `ConfigError` | 3 | 列出缺失变量名 |
| 401/403 | `LLMAuthError` | 4 | 提示检查 API Key |
| 网络不可达 | `LLMConnectionError` | 4 | 提示检查网络与网关地址 |
| 请求超时 | `LLMTimeoutError` | 4 | 提示超时与可调变量 |
| 其他 HTTP / 响应不可解析 | `LLMError`/`LLMParseError` | 4 | 打印状态码或解析失败原因 |

失败路径不写报告文件、不输出「未发现问题」。

## 6. 测试策略

- 单元：`tests/test_diff_input.py`、`test_prompt.py`、`test_llm_client.py`、`test_report.py`。
- 集成：`tests/test_cli.py` 使用本地 `http.server` stub LLM 验证「读取 → 调用 → 渲染 → 退出码」；`test_examples.py` 校验示例 diff 的解析结果。
- 真实 LLM 验收（F-1/F-3）需密钥与网络，按 3 次尝试内命中判定，并留存每次输入、原始响应与报告。
