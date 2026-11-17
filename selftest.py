"""tju-proxy self-test: speak the Anthropic protocol to the local gateway and
validate the SSE event sequence, block indices and tool-call payloads.

Usage (start the gateway first, e.g. double-click start.bat):
    .venv-litellm\\Scripts\\python.exe selftest.py

Checks:
  1. /v1/models            - all three deployments registered (config not eaten by a BOM)
  2. tju-llm non-stream    - text response
  3. tju-llm stream        - valid event order, ends with message_stop
  4. tju-llm stream+tools  - tool_use block, partial_json concatenates to valid JSON
  5. tju-llm tool_result   - multi-turn round trip does not 400
  6. deepseek-flash        - native Anthropic passthrough

The school gateway answers 429 "server busy" under load. Those are reported as
SKIP, not FAIL, so a broken gateway is never confused with a busy upstream.
"""

from __future__ import annotations

import json
import sys
import time

import httpx

GATEWAY = "http://127.0.0.1:4000"
KEY = "sk-tju-local"
HEADERS = {
    "x-api-key": KEY,
    "anthropic-version": "2023-06-01",
    "content-type": "application/json",
}

TOOLS = [{
    "name": "get_weather",
    "description": "Get the weather for a city",
    "input_schema": {
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
    },
}]

failures: list[str] = []
skipped = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok or not detail else f"\n        {detail}"))
    if not ok:
        failures.append(name)


def skip(name: str) -> None:
    global skipped
    skipped += 1
    print(f"  SKIP  {name} (upstream busy, not a gateway fault)")


def is_busy(status: int, events: list[tuple[str, dict]]) -> bool:
    if status == 429:
        return True
    if events:
        payload = json.dumps(events[0][1], ensure_ascii=False)
        return "rate_limit" in payload or "429" in payload
    return False


def read_stream(body: dict) -> tuple[int, list[tuple[str, dict]]]:
    """Read one streaming response as [(event_name, data), ...] (ping frames dropped)."""
    events: list[tuple[str, dict]] = []
    with httpx.Client(timeout=300) as client:
        with client.stream("POST", GATEWAY + "/v1/messages", headers=HEADERS, json=body) as resp:
            if resp.status_code != 200:
                return resp.status_code, [("http_error", {"text": resp.read().decode("utf-8", "replace")[:400]})]
            current = ""
            for line in resp.iter_lines():
                if line.startswith("event:"):
                    current = line[6:].strip()
                elif line.startswith("data:"):
                    payload = line[5:].strip()
                    if not payload:
                        continue
                    try:
                        data = json.loads(payload)
                    except json.JSONDecodeError:
                        events.append((current, {"__unparsed__": payload[:200]}))
                        continue
                    if data.get("type") == "ping":
                        continue
                    events.append((current, data))
    return 200, events


def validate_sequence(events: list[tuple[str, dict]]) -> list[str]:
    """Check the invariants Claude Code relies on."""
    problems: list[str] = []
    names = [name for name, _ in events]
    if not names or names[0] != "message_start":
        problems.append(f"first event is {names[0] if names else 'missing'}, expected message_start")
    if "message_stop" not in names:
        problems.append("no message_stop (client would hang)")
    elif names[-1] != "message_stop":
        problems.append("events continue after message_stop")
    if names.count("message_start") != 1:
        problems.append(f"message_start appeared {names.count('message_start')} times")
    if names.count("message_stop") > 1:
        problems.append("message_stop repeated")
    if "message_delta" not in names:
        problems.append("no message_delta (stop_reason never delivered)")

    opened: set[int] = set()
    closed: set[int] = set()
    for name, data in events:
        idx = data.get("index")
        if name == "content_block_start":
            if idx in opened:
                problems.append(f"block {idx} started twice")
            opened.add(idx)
        elif name == "content_block_delta":
            if idx not in opened:
                problems.append(f"block {idx} has a delta before its start")
        elif name == "content_block_stop":
            closed.add(idx)
    for idx in sorted(opened - closed):
        problems.append(f"block {idx} never stopped")
    if len(opened) > 1 and sorted(opened) != list(range(min(opened), max(opened) + 1)):
        problems.append(f"block indices not contiguous: {sorted(opened)}")
    return problems


def collect_text(events) -> str:
    return "".join(
        data["delta"]["text"]
        for name, data in events
        if name == "content_block_delta" and data.get("delta", {}).get("type") == "text_delta"
    )


def main() -> int:
    print(f"gateway: {GATEWAY}\n")

    print("[1] /v1/models")
    try:
        resp = httpx.get(GATEWAY + "/v1/models", headers={"Authorization": f"Bearer {KEY}"}, timeout=30)
        ids = [m["id"] for m in resp.json().get("data", [])]
        check("all three deployments registered",
              set(ids) == {"tju-llm", "deepseek-v4-pro", "deepseek-flash"}, str(ids))
    except Exception as exc:
        check("/v1/models reachable", False, repr(exc))
        print("\nGateway is down. Double-click start.bat first.")
        return 1
    if failures:
        print("\nModel list is empty: config.yaml was probably saved with a BOM, or is not ASCII.")
        return 1

    print("\n[2] tju-llm non-stream text")
    try:
        resp = httpx.post(GATEWAY + "/v1/messages", headers=HEADERS, timeout=300, json={
            "model": "tju-llm", "max_tokens": 64,
            "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
        })
        if resp.status_code == 429:
            skip("HTTP 200")
        else:
            body = resp.json()
            check("HTTP 200", resp.status_code == 200, resp.text[:300])
            check("returns an Anthropic message object", body.get("type") == "message", str(body)[:300])
            check("has a text block", any(b.get("type") == "text" for b in body.get("content", [])), str(body)[:300])
            check("has stop_reason",
                  body.get("stop_reason") in {"end_turn", "max_tokens", "tool_use"}, str(body.get("stop_reason")))
    except Exception as exc:
        check("request completed", False, repr(exc))
    time.sleep(3)

    print("\n[3] tju-llm streaming text")
    status, events = read_stream({
        "model": "tju-llm", "max_tokens": 80, "stream": True,
        "messages": [{"role": "user", "content": "Count from 1 to 5, comma separated."}],
    })
    if is_busy(status, events):
        skip("HTTP 200 + valid SSE")
    else:
        check("HTTP 200", status == 200, str(events[:1])[:300])
        if status == 200:
            problems = validate_sequence(events)
            check("SSE event sequence valid", not problems, "; ".join(problems))
            check("received text deltas", bool(collect_text(events).strip()), repr(collect_text(events)[:120]))
    time.sleep(3)

    print("\n[4] tju-llm streaming tool call")
    status, events = read_stream({
        "model": "tju-llm", "max_tokens": 256, "stream": True, "tools": TOOLS,
        "messages": [{"role": "user", "content": "What's the weather in Tianjin? Use the tool."}],
    })
    if is_busy(status, events):
        skip("HTTP 200 + tool_use")
    else:
        check("HTTP 200", status == 200, str(events[:1])[:300])
        if status == 200:
            problems = validate_sequence(events)
            check("SSE event sequence valid", not problems, "; ".join(problems))
            starts = [d for name, d in events
                      if name == "content_block_start" and d["content_block"].get("type") == "tool_use"]
            check("tool_use block present", bool(starts),
                  str([d.get("content_block") for name, d in events if name == "content_block_start"])[:300])
            raw_json = "".join(
                d["delta"].get("partial_json", "")
                for name, d in events
                if name == "content_block_delta" and d.get("delta", {}).get("type") == "input_json_delta"
            )
            try:
                json.loads(raw_json or "{}")
                json_ok = True
            except Exception:
                json_ok = False
            check("partial_json concatenates to valid JSON", json_ok, raw_json[:200])
            stops = [d for name, d in events if name == "message_delta"]
            check("stop_reason == tool_use",
                  bool(stops) and stops[0].get("delta", {}).get("stop_reason") == "tool_use",
                  str(stops[:1])[:200])
    time.sleep(3)

    print("\n[5] tju-llm tool_result round trip")
    status, events = read_stream({
        "model": "tju-llm", "max_tokens": 256, "stream": True, "tools": TOOLS,
        "messages": [
            {"role": "user", "content": "What's the weather in Tianjin? Use the tool."},
            {"role": "assistant", "content": [
                {"type": "text", "text": "Let me check."},
                {"type": "tool_use", "id": "toolu_01", "name": "get_weather", "input": {"city": "Tianjin"}},
            ]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_01", "content": "22C sunny"},
            ]},
        ],
    })
    if is_busy(status, events):
        skip("HTTP 200")
    else:
        check("HTTP 200 (not 400)", status == 200, str(events[:1])[:400])
        if status == 200:
            problems = validate_sequence(events)
            check("SSE event sequence valid", not problems, "; ".join(problems))
    time.sleep(3)

    print("\n[6] deepseek-flash non-stream (native passthrough)")
    try:
        resp = httpx.post(GATEWAY + "/v1/messages", headers=HEADERS, timeout=300, json={
            "model": "deepseek-flash", "max_tokens": 32,
            "messages": [{"role": "user", "content": "Reply with exactly: DS-OK"}],
        })
        body = resp.json()
        check("HTTP 200", resp.status_code == 200, resp.text[:300])
        check("returns an Anthropic message object", body.get("type") == "message", str(body)[:300])
    except Exception as exc:
        check("request completed", False, repr(exc))

    print()
    if failures:
        print(f"RESULT: {len(failures)} failed -> {failures}" + (f", {skipped} skipped" if skipped else ""))
        return 1
    print(f"RESULT: all checks passed" + (f" ({skipped} skipped due to upstream load)" if skipped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
