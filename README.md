# tju-proxy — Claude Code 的本地网关

把学校 TJU 大模型（OpenAI 格式，免费）和 DeepSeek（原生 Anthropic 格式，付费）接到同一个
Claude Code 会话里，用 `/model` 随时切换。

```
Claude Code ──► http://127.0.0.1:4000  (LiteLLM)
                  ├─ tju-llm         → ai.tju.edu.cn（OpenAI 格式，LiteLLM 负责翻译成 Anthropic）
                  ├─ deepseek-v4-pro → api.deepseek.com/anthropic（原生格式，原样直通）
                  └─ deepseek-flash  → 同上
```

**格式翻译、流式 SSE、工具调用增量全部交给 LiteLLM**，本仓库不再手写转换逻辑。
这里只保留：一份配置、一个启动脚本、一个自检脚本。

## 文件

| 文件 | 作用 |
|---|---|
| `config.yaml` | 模型路由配置（纯 ASCII、无 BOM，原因见下方「三个坑」） |
| `start.bat` | **双击启动网关**。重复双击 = 用最新配置重启；关闭窗口 = 停止 |
| `启动网关.lnk`（桌面） | Windows 11「智能应用控制」拦截 `start.bat` 时的替代启动入口，不在本仓库内 |
| `selftest.py` | 协议级自检：模型表、文本流、工具流、tool_result 往返、DeepSeek 直通 |
| `.venv-litellm/` | 隔离环境（Python 3.12 + litellm[proxy]），不要删 |

`~/.claude/settings.json` 在仓库外，是本网关的**另一半配置**，见下节；改动前先备份，
`%USERPROFILE%\.claude\settings.json.bak-*` 已有多份快照（见「回滚」）。

## 一次性配置

两个密钥都放在**用户环境变量**里，配置文件不含密钥（换 TJU key 不用改文件）：

```bat
setx TJU_API_KEY "tk-你的学校key"
setx DEEPSEEK_API_KEY "sk-你的deepseek key"
```

`setx` 只对之后新开的窗口生效，所以设完要**重新双击 `start.bat`**。

`~/.claude/settings.json` 当前完整内容（2026-12-20 实测）：

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "http://127.0.0.1:4000",
    "ANTHROPIC_AUTH_TOKEN": "sk-tju-local",
    "ANTHROPIC_MODEL": "tju-llm",
    "ANTHROPIC_DEFAULT_MODEL": "tju-llm",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "deepseek-v4-pro",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "deepseek-flash",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "tju-llm",
    "CLAUDE_CODE_SUBAGENT_MODEL": "tju-llm",
    "CLAUDE_CODE_EFFORT_LEVEL": "max"
  },
  "model": "tju-llm",
  "modelPicker": {
    "options": [
      { "model": "tju-llm", "label": "TJU（免费主力）" },
      { "model": "deepseek-v4-pro", "label": "DeepSeek 强档" },
      { "model": "deepseek-flash", "label": "DeepSeek 便宜档" }
    ],
    "replaceBuiltInOptions": true
  }
}
```

- `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN` 把 Claude Code 全部请求导向本机网关，
  不再直连 Anthropic 官方模型。`sk-tju-local` 只是本机通行证（`config.yaml` 的 `master_key`），
  不是任何上游的密钥；网关只监听 `127.0.0.1`。
- `ANTHROPIC_MODEL` 决定会话启动模型，`model` 字段由 `/model` 选择写回，两者当前都是 `tju-llm`。
- `ANTHROPIC_DEFAULT_MODEL` 单独把 `/model` 里的 `Default` 行解析到 `tju-llm`，
  避免它跟着账户默认（Opus 类）跑到付费的 `deepseek-v4-pro[1m]`。
- `ANTHROPIC_DEFAULT_*_MODEL` 把四档家族别名重定向到网关的自定义 ID，详见下节。
- `CLAUDE_CODE_SUBAGENT_MODEL` 把子代理钉在免费模型上，不随主模型切换。
- `CLAUDE_CODE_EFFORT_LEVEL` 是 Claude Code 自身的参数，与网关无关。
- `modelPicker` 用三行中文标签替换掉 Claude Code 内置的别名列表，详见「/model 选择器」。

## Claude Code 的模型家族与别名映射

关键区分：**Claude Code 的「模型家族」不是模型清单，而是能力档位 + 别名体系**；
真正能连的模型只有网关 `config.yaml` 里那 3 个 ID。两套命名靠环境变量对接。

官方按用途分四档，每档有一个别名：

| 别名 | 定位 | 官方默认解析 |
|---|---|---|
| `fable` | 最困难、最长时长的自主任务 | Fable 5.2 |
| `opus` | 复杂、多步编码任务的推荐起点 | Opus 5.5 |
| `sonnet` | 轻量、范围明确的任务 | Sonnet 5.5 |
| `haiku` | 简单任务的快速高效模型 | Haiku 5.5 |

派生别名：`default`（账户运行时默认）、`best`（同 opus）、`sonnet[1m]` / `opus[1m]`（1M 上下文）、
`opusplan`（计划阶段用 opus、执行阶段用 sonnet）。这些别名**始终在内部生效**，
只是被 `modelPicker` 从界面隐藏了；手打 `/model opus` 一样能落到 DeepSeek 强档。

`ANTHROPIC_DEFAULT_*_MODEL` 的作用是把某个家族别名**重定向**到自定义 ID
（同时替换该家族在 picker 里的行），不是往列表里加行。当前映射：

| 别名 / 入口 | 落到 | 费用 |
|---|---|---|
| `default`、`model`、`ANTHROPIC_MODEL`、`haiku`、子代理 | `tju-llm` | 免费 |
| `opus`、`best`、`opusplan` 计划阶段 | `deepseek-v4-pro` | 付费强档 |
| `sonnet`、`sonnet[1m]`、`opusplan` 执行阶段 | `deepseek-flash` | 付费便宜档 |
| `fable` | 未 pin → `claude-fable-5-2` | 网关无此模型，选了会 400（已隐藏） |

于是 `opusplan` 变成「DeepSeek 强档规划 → DeepSeek 便宜档执行」，
`deepseek-flash` 从「只能手打」变成占住了 sonnet 档。
`sonnet[1m]` / `opus[1m]` 的 1M 后缀在发送前剥离（实测 `deepseek-v4-pro[1m]` 返回 200）。

完整链路是 **家族别名 → `ANTHROPIC_DEFAULT_*_MODEL` 重定向 → 网关 `model_name` → 上游端点**。
Claude Code 只负责把别名解析成一个字符串；LiteLLM 只认 `model_list` 的三个名字，其他一律 400。
模型选择的优先级为 `/model` > `--model` > `ANTHROPIC_MODEL` > settings 的 `model` 字段 >
`ANTHROPIC_DEFAULT_MODEL`，其中 `ANTHROPIC_DEFAULT_MODEL` 单独决定 `Default` 行，不改变启动模型。

> 9 个内置别名/派生形态只对应 3 个真实模型：免费模型承担启动模型、`default` 和 `haiku`，
> `opus` / `best` 单独映射到付费强档，`sonnet` 映射到付费便宜档，`fable` 是唯一断链的
> （且已从界面隐藏）。

## /model 选择器

**`/model` 的选择列表不是从网关 `/v1/models` 生成的。** `ANTHROPIC_BASE_URL` 只改变请求发到
哪里，不改变 Claude Code 内置的别名 lineup。官方的「网关模型发现」
（`CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1`，启动时 `GET /v1/models?limit=1000`）
默认关闭，且只保留 `id` 含 `claude` / `anthropic` 的条目——本网关三个 ID 全都不含，
**即使打开发现也一个都进不来**。

早期列表显得乱，原因如下：

| 现象 | 成因 |
|---|---|
| 一堆看不懂的别名行 | 9 个内置别名全在：`best` 与 `opus` 同模型、`[1m]` 行在已 pin 时无效、`opusplan` 是特殊模式 |
| 有个选了会报错的行 | `fable` → `claude-fable-5-2`，网关不提供，实测 400；且本机 Claude Code 2.1.318 低于 Fable 5.2 要求的 2.1.321 |
| 两行其实是同一个模型 | `sonnet` 与 `haiku` 曾同时 pin 到 `tju-llm` |
| 行名是生硬的 ID | Claude Code 不认识自定义 ID，会显示原始字符串 |
| `Default` 行指向付费强档 | 账户默认属 Opus 类，跟随 `ANTHROPIC_DEFAULT_OPUS_MODEL` 解析成 `deepseek-v4-pro[1m]` |

现在的解法是 `modelPicker` + `replaceBuiltInOptions: true`：隐藏内置 lineup、
`availableModels` 行、网关发现行和 `ANTHROPIC_CUSTOM_MODEL_OPTION`，
**只显示 `options` 里 3 行 + `Default` + 当前会话已用模型的那一行**。
三行用 `label` 显示中文名，`deepseek-flash` 因此成为可直接选的一行。

注意事项：

- 要求 Claude Code **v2.1.242+**（`ANTHROPIC_DEFAULT_MODEL` 要求 v2.1.236+，本机 2.1.318 满足）。
- `modelPicker` 只从 **user / managed / `--settings`** 读取，忽略项目级与 local 设置，
  所以必须放在 `~/.claude/settings.json`。
- 设置与环境变量都在**启动时**读取，改完要退出重开 Claude Code 会话；网关不用重启。
- 想只补一行而保留内置行，可用 `ANTHROPIC_CUSTOM_MODEL_OPTION=deepseek-flash`；
  但会被 `replaceBuiltInOptions` 一起隐藏，两者不要混用。
- 顶部黄字 `Model "tju-llm" isn't recognized · context assumed to be 200k tokens` 无害，
  见「故障排查」。

## 日常使用

> Windows 11 若「智能应用控制」拦截了 `start.bat`（未签名脚本、无信誉即被拦，且它没有白名单），
> 改用桌面快捷方式 `启动网关.lnk` 启动——它直接调 `cmd /c start.bat`，绕过信誉检查；
> 或到「Windows 安全中心 → 应用和浏览器控制 → 智能应用控制」关闭（关闭不可逆，需重装 Windows 才能重新开启）。

1. **双击 `start.bat`**，等窗口出现 `Uvicorn running on http://127.0.0.1:4000`。
   这个窗口就是网关本身，**别关**；关了 Claude Code 就连不上。
2. 另开一个终端跑 `claude`。
3. 会话里 `/model` 切换（生效于下一轮），列表只有 4 行：

| 选择器里的行 | 实际模型 | 上游 | 费用 |
|---|---|---|---|
| `Default (recommended)` | `tju-llm` | 学校 TJU（OpenAI → LiteLLM 翻译） | 免费 |
| `TJU（免费主力）` | `tju-llm` | 同上 | 免费 |
| `DeepSeek 强档` | `deepseek-v4-pro` | DeepSeek 原生 Anthropic，直通 | 付费 |
| `DeepSeek 便宜档` | `deepseek-flash` | 同上 | 付费 |

后两个 DeepSeek 模型在 `/v1/models` 里声明 1M 输入 / 393216 输出 token 窗口；
`tju-llm` 无此声明，Claude Code 按 200k 保守处理。

也可以手打别名绕过选择器：`/model opus` → DeepSeek 强档，`/model sonnet` → DeepSeek 便宜档，
`/model haiku` → 免费 TJU。**不要 `/model fable`**，会 400。

`CLAUDE_CODE_SUBAGENT_MODEL` 把子代理钉在 `tju-llm`（免费），不随主模型切换；
想要便宜档的 DeepSeek 子代理就把它设成 `deepseek-flash`（需重开会话）。

> ⚠️ 改 `settings.json` 或换 key 之后，**已经开着的 Claude Code 会话不会自动生效**，
> 要退出重开。

## 验证

```bat
REM 1) 模型表：应看到 3 个模型，空列表说明配置没被读到
curl http://127.0.0.1:4000/v1/models -H "Authorization: Bearer sk-tju-local"

REM 2) 健康接口（必须带 key，不带返回 401 属正常鉴权）
curl http://127.0.0.1:4000/health -H "Authorization: Bearer sk-tju-local"

REM 3) 协议级自检（文本流 / 工具流 / 工具往返 / DeepSeek 直通）
.\.venv-litellm\Scripts\python.exe .\selftest.py
```

自检看到 `RESULT: all checks passed` 就说明整条链路是通的。
注意自检会向 TJU 和 DeepSeek 发**真实请求**（消耗额度、可能触发 429），
只想看网关是否活着就用前两条只读探测。
2026-12-20 的本地最小请求探测中，`tju-llm`、`deepseek-flash`、
`deepseek-v4-pro[1m]` 均返回 200 与合法 Anthropic `message` 对象，
`claude-fable-5-2` 返回 400 `Invalid model name`（LiteLLM 本地拒绝，不打上游）。

## 每月换 TJU key

```bat
setx TJU_API_KEY "tk-新的key"
```

然后关掉 `start.bat` 的窗口重新双击。（密钥只在网关进程启动时读取一次。）

## 三个坑（这正是以前"改很多次都没用"的根源）

1. **配置带 UTF-8 BOM 可能让模型表为空。** 症状是 LiteLLM 照常启动、带 key 的 `/health` 正常，
   但 `/v1/models` 返回 `[]`，每个请求都报 `Invalid model name passed in model=...`。
   注意 `start.bat` 里的 `findstr` 只检查文件里存在 `model_list:` 行，**并不检测 BOM**；
   带 BOM 的配置在当前 LiteLLM 1.109.1 + `PYTHONUTF8=1` 下实测仍能加载出 3 个模型，
   但换版本或换工具后未必如此，所以 **`config.yaml` 仍建议保持无 BOM 的纯 ASCII**。
2. **配置里有中文 → 启动即崩。** LiteLLM 用系统默认编码（中文 Windows 是 GBK）读
   `config.yaml`，UTF-8 中文会触发 `UnicodeDecodeError: 'gbk' codec can't decode`。
   `start.bat` 额外设了 `PYTHONUTF8=1` 兜底，但配置仍建议保持纯 ASCII。
3. **默认会走 OpenAI Responses API，vLLM 不认。** 不加
   `use_chat_completions_url_for_anthropic_messages: true` 时，LiteLLM 把
   `/v1/messages` 桥接到 Responses API（`instructions` + `input`）；而 Claude Code 的
   系统提示由多个 block 组成，桥接后会有 system 消息排在 user 消息之后，学校网关直接
   返回 `System message must be at the beginning.`。该开关强制走 chat/completions，
   系统提示会合并成一条开头处的 system 消息。

另外两条历史遗留问题也一并清掉了：旧启动脚本把 tju-proxy 的日志写进了
`ds-cc-proxy.log`（两个进程共用 `PROXY_LOG_FILE`），导致一直在看错日志；
`start-litellm.bat` 用 `python -m litellm.proxy` 启动（不是可执行入口），
且缺少 `litellm[proxy]` 依赖，实际从未启动过——当时"启动成功"看到的
`{"status":"ok","upstream":...}` 是老 tju_proxy 的 `/health`。

## 故障排查

| 现象 | 原因 / 处理 |
|---|---|
| Claude Code 报 `Connection refused` | 网关没跑。双击 `start.bat` |
| 每个请求都 400 `Invalid model name` | `/v1/models` 是空的 → `config.yaml` 没被读到：确认文件存在、完整、编码正确（建议 UTF-8 无 BOM 纯 ASCII）。也可能是选了网关没有的模型名（如 `fable`） |
| `/health` 返回 401 `No api key passed in` | 开了 `master_key` 后的正常鉴权，带 `-H "Authorization: Bearer sk-tju-local"` 重试 |
| 400 `System message must be at the beginning` | 少了 `use_chat_completions_url_for_anthropic_messages: true` |
| 429 `服务器繁忙，请稍后再试` | 学校网关高峰限流。网关已自动重试 4 次（`router_settings`）；仍失败就切 `DeepSeek 强档` |
| 401 / `invalid api key` | 对应的 `TJU_API_KEY` / `DEEPSEEK_API_KEY` 失效，重新 `setx` 并重启网关 |
| `start.bat` 一闪而过 | 窗口里会留错误信息；最常见是上面两个环境变量没设 |
| 双击 `start.bat` 被「智能应用控制」拦截 | Windows 11 智能应用控制只放行有信誉的应用且无白名单。改用桌面快捷方式 `启动网关.lnk`（调 `cmd /c start.bat` 绕过信誉检查），或到 Windows 安全中心关闭智能应用控制（关闭不可逆，需重装 Windows 才能重新开启） |
| Claude Code 提示 `doesn't recognize the model "tju-llm"` | 仅提示性警告，Claude Code 按 200k 上下文处理（学校模型实际更大，保守假设不会出错）。想消掉可用 `modelOverrides` 把某个 Claude 模型 ID 映射到 `tju-llm`、给 `modelPicker` 行加 `behavesAs`，或设 `CLAUDE_CODE_MAX_CONTEXT_TOKENS`（这三个 ID 不以 `claude-` 开头且无 `[1m]` 后缀，该变量可直接生效）。参考[官方说明](https://code.claude.com/docs/en/model-config#correct-the-window-for-a-gateway-or-custom-model-id) |
| `/model` 列表里有选了报 400 的 `fable` | 新版 Claude Code 的最强档别名，未 pin 时解析到 `claude-fable-5-2`，网关不提供。当前已被 `replaceBuiltInOptions` 隐藏；如需保留该行，设 `ANTHROPIC_DEFAULT_FABLE_MODEL` 指向已有模型 |
| `/model` 列表全是看不懂的别名 | `modelPicker` 没生效：确认放在用户级 `settings.json`、版本 ≥ 2.1.242、且已退出重开会话 |
| `Default` 行指向 `deepseek-v4-pro[1m]` | 缺 `ANTHROPIC_DEFAULT_MODEL`；该行跟随账户默认（Opus 类）走 `ANTHROPIC_DEFAULT_OPUS_MODEL` |
| 改完配置没变化 | 网关要重启（重新双击 `start.bat`），Claude Code 会话也要退出重开 |

## 回滚

```bat
copy "%USERPROFILE%\.claude\settings.json.bak-2026-11-17" "%USERPROFILE%\.claude\settings.json"
```

即回到「Claude Code 直连 DeepSeek」，不用本网关。

历次改动的快照（新→旧，均在同一目录），可按需回退到任一步：

| 备份 | 内容 |
|---|---|
| `settings.json.bak-2026-12-20-sonnet-flash` | 改 sonnet→deepseek-flash **之前**（已含 modelPicker / ANTHROPIC_DEFAULT_MODEL） |
| `settings.json.bak-2026-12-20-default-model` | 加 `ANTHROPIC_DEFAULT_MODEL` **之前** |
| `settings.json.bak-2026-12-20-modelpicker` | 加 `modelPicker` **之前**（原始 8 个 env，`model: fable`） |
| `settings.json.bak-2026-11-17` | 接入本网关之前的直连 DeepSeek 配置 |

## 清理记录（2026-11-17 已完成）

旧任务计划里有两个空壳任务，普通权限删不掉（任务文件在 `C:\Windows\System32\Tasks`，
ACL 只给管理员删除权限），已在**以管理员身份运行**的终端里删除：

```bat
schtasks /delete /tn "Start tju-proxy" /f
schtasks /delete /tn "Start ds-cc-proxy" /f
```

它们指向的 `.\start.cmd` 和 `%USERPROFILE%\.local\bin\ds-cc-proxy.exe`
早已不存在，留着只会让每次登录留下两条启动失败记录。其余清理也已完成：
`tju-proxy-start` / `tju-proxy-watchdog` 已注销，`ds-cc-proxy`（pipx 包、:16889）
已卸载，旧 `.venv`、旧脚本已删除。

最后两个无害残留也已删除：0 字节的 `%USERPROFILE%\ds-cc-proxy.log`、空的
`%USERPROFILE%\.local\bin` 目录。用户 PATH 里仍保留 `%USERPROFILE%\.local\bin` 这一项，
目录不存在不影响使用；以后若重装 pipx，会自动重建该目录。

## 变更记录（2026-12-20）

配置与脚本无需改动，本次只同步文档：

- `~/.claude/settings.json` 现为 `modelPicker` + `replaceBuiltInOptions: true` 的三行中文列表；
  新增 `ANTHROPIC_DEFAULT_MODEL=tju-llm` 让 `Default` 行走免费模型；
  `model` 由 `/model` 写回为 `tju-llm`；`ANTHROPIC_DEFAULT_SONNET_MODEL` 改为 `deepseek-flash`。
- README 补齐「模型家族与别名映射」「/model 选择器」两节，更新配置示例、使用表、
  故障排查、回滚备份清单；`/health` 需带 key 的措辞一并修正。
- `.gitignore` 忽略 `.workbuddy/`（本地工作日志，不属于项目组件）。

参考官方文档：[model-config](https://code.claude.com/docs/en/model-config)、
[llm-gateway](https://code.claude.com/docs/en/llm-gateway)、
[settings-reference](https://code.claude.com/docs/en/settings-reference)。
