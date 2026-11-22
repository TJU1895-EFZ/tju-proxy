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
| `archive/` | 旧实现（tju_proxy.py / watchdog / 计划任务安装脚本等）归档，仅备查 |

## 一次性配置

两个密钥都放在**用户环境变量**里，配置文件不含密钥（换 TJU key 不用改文件）：

```bat
setx TJU_API_KEY "tk-你的学校key"
setx DEEPSEEK_API_KEY "sk-你的deepseek key"
```

`setx` 只对之后新开的窗口生效，所以设完要**重新双击 `start.bat`**。

`~/.claude/settings.json` 已指向网关：

```json
{
  "model": "sonnet",
  "env": {
    "ANTHROPIC_BASE_URL": "http://127.0.0.1:4000",
    "ANTHROPIC_AUTH_TOKEN": "sk-tju-local",
    "ANTHROPIC_MODEL": "tju-llm",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "deepseek-v4-pro",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "tju-llm",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "tju-llm",
    "CLAUDE_CODE_SUBAGENT_MODEL": "tju-llm",
    "CLAUDE_CODE_EFFORT_LEVEL": "max"
  }
}
```

`"model": "sonnet"` 是 Claude Code 的内置别名，经 `ANTHROPIC_DEFAULT_SONNET_MODEL`
映射到 `tju-llm`；直接写 `"model": "tju-llm"` 效果一样，只是可能多一条
“不认识该模型”的提示（仅是提示）。`CLAUDE_CODE_EFFORT_LEVEL` 是 Claude Code 自身的
参数，与网关无关。

`sk-tju-local` 只是本机网关的通行证（`config.yaml` 里的 `master_key`），不是任何上游的密钥。
网关只监听 `127.0.0.1`，不对外网开放。

## 日常使用

> Windows 11 若「智能应用控制」拦截了 `start.bat`（未签名脚本、无信誉即被拦，且它没有白名单），
> 改用桌面快捷方式 `启动网关.lnk` 启动——它直接调 `cmd /c start.bat`，绕过信誉检查；
> 或到「Windows 安全中心 → 应用和浏览器控制 → 智能应用控制」关闭（关闭不可逆，需重装 Windows 才能重新开启）。

1. **双击 `start.bat`**，等窗口出现 `Uvicorn running on http://127.0.0.1:4000`。
   这个窗口就是网关本身，**别关**；关了 Claude Code 就连不上。
2. 另开一个终端跑 `claude`。
3. 会话里 `/model` 切换（生效于下一轮）：

| 模型名 | 后端 | 用途 |
|---|---|---|
| `tju-llm` | 学校 TJU（免费） | 默认主力 |
| `deepseek-v4-pro` | DeepSeek 强档 | 高强度任务 |
| `deepseek-flash` | DeepSeek 便宜档 | 轻任务 |

子代理默认跟主模型走 `tju-llm`（免费）；想要便宜档的 DeepSeek 子代理就把
`CLAUDE_CODE_SUBAGENT_MODEL` 设成 `deepseek-flash`（需重开会话）。

> ⚠️ 改 `settings.json` 或换 key 之后，**已经开着的 Claude Code 会话不会自动生效**，
> 要退出重开。

## 验证

```bat
REM 1) 模型表：应看到 3 个模型，空列表说明配置没被读到
curl http://127.0.0.1:4000/v1/models -H "Authorization: Bearer sk-tju-local"

REM 2) 协议级自检（文本流 / 工具流 / 工具往返 / DeepSeek 直通）
.\.venv-litellm\Scripts\python.exe .\selftest.py
```

自检看到 `RESULT: all checks passed` 就说明整条链路是通的。

## 每月换 TJU key

```bat
setx TJU_API_KEY "tk-新的key"
```

然后关掉 `start.bat` 的窗口重新双击。（密钥只在网关进程启动时读取一次。）

## 三个坑（这正是以前"改很多次都没用"的根源）

1. **配置带 UTF-8 BOM 可能让模型表为空。** 症状是 LiteLLM 照常启动、`/health` 正常，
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
| 每个请求都 400 `Invalid model name` | `/v1/models` 是空的 → `config.yaml` 没被读到：确认文件存在、完整、编码正确（建议 UTF-8 无 BOM 纯 ASCII） |
| 400 `System message must be at the beginning` | 少了 `use_chat_completions_url_for_anthropic_messages: true` |
| 429 `服务器繁忙，请稍后再试` | 学校网关高峰限流。网关已自动重试 4 次（`router_settings`）；仍失败就 `/model deepseek-v4-pro` 换过去 |
| 401 / `invalid api key` | 对应的 `TJU_API_KEY` / `DEEPSEEK_API_KEY` 失效，重新 `setx` 并重启网关 |
| `start.bat` 一闪而过 | 窗口里会留错误信息；最常见是上面两个环境变量没设 |
| 双击 `start.bat` 被「智能应用控制」拦截 | Windows 11 智能应用控制只放行有信誉的应用且无白名单。改用桌面快捷方式 `启动网关.lnk`（调 `cmd /c start.bat` 绕过信誉检查），或到 Windows 安全中心关闭智能应用控制（关闭不可逆，需重装 Windows 才能重新开启） |
| Claude Code 提示 `doesn't recognize the model "tju-llm"` | 仅提示性警告，Claude Code 按 200k 上下文处理（学校模型实际更大，保守假设不会出错）。参考[官方说明](https://code.claude.com/docs/en/model-config#correct-the-window-for-a-gateway-or-custom-model-id) |
| 改完配置没变化 | 网关要重启（重新双击 `start.bat`），Claude Code 会话也要退出重开 |

## 回滚

```bat
copy "%USERPROFILE%\.claude\settings.json.bak-2026-11-17" "%USERPROFILE%\.claude\settings.json"
```

即回到「Claude Code 直连 DeepSeek」，不用本网关。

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
已卸载，旧 `.venv`、旧脚本已删除（源码在 `archive/` 里）。

最后两个无害残留也已删除：0 字节的 `%USERPROFILE%\ds-cc-proxy.log`、空的
`%USERPROFILE%\.local\bin` 目录。用户 PATH 里仍保留 `%USERPROFILE%\.local\bin` 这一项，
目录不存在不影响使用；以后若重装 pipx，会自动重建该目录。
