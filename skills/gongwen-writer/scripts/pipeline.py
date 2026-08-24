#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文生成完整管线：生成 → 检查 → 定向重写 → 体例规范化

polish 只能修体例；内容问题（身份错位、缺标题、文体错位）需要带着
具体反馈让模型重写。实测闭环价值：独立评审指出「县委书记致辞写成
我代表主办方」，本管线可自动检出并触发重写。

与 llama-server 通过 OpenAI 兼容接口通信，端点由环境变量配置：
    GONGWEN_LLM_URL   默认 http://127.0.0.1:8080/v1
    GONGWEN_LLM_MODEL 默认 gongwen-3b
"""
import json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gw_polish import polish, detect_genre
from content_check import audit, build_fix_prompt

LLM_URL = os.environ.get("GONGWEN_LLM_URL", "http://127.0.0.1:8080/v1").rstrip("/")
LLM_MODEL = os.environ.get("GONGWEN_LLM_MODEL", "gongwen-3b")


def gen(messages, n=3000, timeout=900, url=None, model=None):
    """调用 llama-server 的 /chat/completions，返回 (文本, 错误)。"""
    endpoint = f"{(url or LLM_URL).rstrip('/')}/chat/completions"
    body = json.dumps({
        "model": model or LLM_MODEL,
        "messages": messages, "max_tokens": n,
        "temperature": 0.7, "top_p": 0.95, "repeat_penalty": 1.1,
        "chat_template_kwargs": {"enable_thinking": False},
    }).encode()
    req = urllib.request.Request(endpoint, data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        return "", str(e)
    ch = (d.get("choices") or [{}])[0]
    return ch.get("message", {}).get("content", "").strip(), None


def write_gongwen(instruction, material="", max_retry=1, url=None, model=None):
    """完整管线：生成 → 检查 → 定向重写 → 体例规范化

    返回 (公文正文, 剩余问题列表, 重写次数)。
    """
    prompt = f"{instruction}\n\n【材料】\n{material}" if material else instruction
    msgs = [{"role": "user", "content": prompt}]
    raw, err = gen(msgs, url=url, model=model)
    if err:
        return "", [f"生成失败: {err}"], 0
    genre = detect_genre(instruction, raw)
    out = polish(raw, instruction, material)
    issues = audit(out, instruction, genre)
    retries = 0
    while issues and retries < max_retry:
        fix = build_fix_prompt(issues, instruction)
        msgs2 = msgs + [{"role": "assistant", "content": raw},
                        {"role": "user", "content": fix}]
        raw2, err2 = gen(msgs2, url=url, model=model)
        retries += 1
        if err2 or not raw2:
            break
        out2 = polish(raw2, instruction, material)
        iss2 = audit(out2, instruction, genre)
        # 只在问题真的减少时采纳
        if len(iss2) < len(issues):
            raw, out, issues = raw2, out2, iss2
        else:
            break
    return out, issues, retries


def main():
    import argparse
    ap = argparse.ArgumentParser(description="公文生成管线（生成→检查→重写→规范化）")
    ap.add_argument("instruction", nargs="?", help="写作要求；省略则从 stdin 读取")
    ap.add_argument("-m", "--material", default="", help="参考材料")
    ap.add_argument("--material-file", help="从文件读取参考材料")
    ap.add_argument("--url", default=None, help=f"llama-server 地址（默认 {LLM_URL}）")
    ap.add_argument("--model", default=None, help=f"模型名（默认 {LLM_MODEL}）")
    ap.add_argument("--max-retry", type=int, default=1, help="内容问题最大重写次数")
    ap.add_argument("--json", action="store_true", help="输出 JSON（含问题列表）")
    a = ap.parse_args()

    instruction = a.instruction or sys.stdin.read().strip()
    if not instruction:
        ap.error("缺少写作要求")
    material = a.material
    if a.material_file:
        with open(a.material_file, encoding="utf-8") as f:
            material = f.read()

    out, issues, retries = write_gongwen(instruction, material,
                                         max_retry=a.max_retry,
                                         url=a.url, model=a.model)
    if a.json:
        json.dump({"text": out, "issues": issues, "retries": retries},
                  sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    else:
        print(out)
        if issues:
            print(f"\n[剩余问题] {'；'.join(issues)}", file=sys.stderr)
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
