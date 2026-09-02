#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文生成完整管线：生成 → 检查 → 定向重写 → 体例规范化

这个模块保留为可复用的库：它只关心「拿到模型回复以后怎么修」，
不再绑定某个特定实验 harness。这样 M5 本机、llama.cpp、Ollama、
或任何 OpenAI 兼容接口都能直接接进来。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import os as _os

sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from gw_polish import detect_genre, polish
from content_check import audit, build_fix_prompt


DEFAULT_MAX_TOKENS = 3000
DEFAULT_TIMEOUT = 900


def resolve_chat_completion_url(endpoint: object) -> str:
    """把端点对象/URL 归一成 chat completions 地址。"""
    if hasattr(endpoint, "port"):
        return f"http://127.0.0.1:{int(getattr(endpoint, 'port'))}/v1/chat/completions"
    if hasattr(endpoint, "base_url"):
        return _normalize_chat_url(str(getattr(endpoint, "base_url")))
    if isinstance(endpoint, int):
        return f"http://127.0.0.1:{endpoint}/v1/chat/completions"
    if isinstance(endpoint, str):
        return _normalize_chat_url(endpoint)
    raise TypeError(f"Unsupported endpoint type: {type(endpoint)!r}")


def _normalize_chat_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if url.endswith("/v1/chat/completions"):
        return url
    if url.endswith("/v1"):
        return f"{url}/chat/completions"
    return f"{url}/v1/chat/completions"


def gen(
    endpoint: object,
    messages: list[dict[str, str]],
    n: int = DEFAULT_MAX_TOKENS,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    model: str | None = None,
    temperature: float = 0.7,
    top_p: float = 0.95,
    repeat_penalty: float = 1.1,
) -> tuple[str, str | None]:
    body: dict[str, Any] = {
        "messages": messages,
        "max_tokens": n,
        "temperature": temperature,
        "top_p": top_p,
        "repeat_penalty": repeat_penalty,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if model:
        body["model"] = model
    req = urllib.request.Request(
        resolve_chat_completion_url(endpoint),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8")
        except Exception:
            detail = ""
        message = detail.strip() or exc.reason
        return "", f"HTTP {exc.code}: {message}"
    except Exception as exc:
        return "", str(exc)

    choice = (payload.get("choices") or [{}])[0]
    content = choice.get("message", {}).get("content", "")
    return str(content).strip(), None


def write_gongwen(
    endpoint: object,
    instruction: str,
    material: str = "",
    max_retry: int = 1,
    *,
    model: str | None = None,
    issue_org: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[str, list[str], int]:
    """完整管线：生成 → 检查 → 定向重写 → 体例规范化。"""
    prompt = f"{instruction}\n\n【材料】\n{material}" if material else instruction
    messages = [{"role": "user", "content": prompt}]
    raw, err = gen(endpoint, messages, n=max_tokens, timeout=timeout, model=model)
    if err:
        return "", [f"生成失败: {err}"], 0

    genre = detect_genre(instruction, raw)
    out = polish(raw, instruction, material, issue_org=issue_org or "")
    issues = audit(out, instruction, genre)
    retries = 0

    while issues and retries < max_retry:
        fix = build_fix_prompt(issues, instruction)
        retry_messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": fix},
        ]
        raw2, err2 = gen(endpoint, retry_messages, n=max_tokens, timeout=timeout, model=model)
        retries += 1
        if err2 or not raw2:
            break
        out2 = polish(raw2, instruction, material, issue_org=issue_org or "")
        issues2 = audit(out2, instruction, genre)
        if len(issues2) < len(issues):
            raw, out, issues = raw2, out2, issues2
        else:
            break
    return out, issues, retries


def _load_text(path_or_text: str | None, *, default: str = "") -> str:
    if path_or_text is None:
        return default
    candidate = Path(path_or_text).expanduser()
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return path_or_text


def _cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run the gongwen writing pipeline.")
    sub = parser.add_subparsers(dest="command", required=True)

    write = sub.add_parser("write", help="Generate and polish gongwen text")
    write.add_argument("--endpoint", required=True, help="OpenAI-compatible base URL or localhost port")
    write.add_argument("--model", help="Model name passed to the backend when required")
    write.add_argument("--issue-org", help="Explicit issuer used to normalize the signature")
    write.add_argument("--instruction", default="", help="Draft instruction or prompt")
    write.add_argument("--material", help="Optional reference material or notes")
    write.add_argument("--instruction-file", help="Read the instruction from a UTF-8 file")
    write.add_argument("--material-file", help="Read the material from a UTF-8 file")
    write.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    write.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    write.add_argument("--max-retry", type=int, default=1)
    write.add_argument("--output", help="Optional output text file")

    args = parser.parse_args(argv)

    if args.command == "write":
        instruction = _load_text(args.instruction_file, default=args.instruction)
        if not instruction:
            parser.error("--instruction or --instruction-file is required")
        material = _load_text(args.material_file, default=args.material or "")
        text, issues, retries = write_gongwen(
            args.endpoint,
            instruction,
            material,
            max_retry=args.max_retry,
            model=args.model,
            issue_org=args.issue_org,
            max_tokens=args.max_tokens,
            timeout=args.timeout,
        )
        result = {
            "status": "ok" if text else "error",
            "retries": retries,
            "issues": issues,
            "text": text,
        }
        if args.output:
            Path(args.output).expanduser().write_text(text, encoding="utf-8")
            result["output"] = str(Path(args.output).expanduser().resolve())
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if text else 3

    raise AssertionError("unreachable")


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
