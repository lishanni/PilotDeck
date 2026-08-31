#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文生成完整管线：生成 → 检查 → 定向重写 → 体例规范化

这是把「内容维度」也提上来的关键 —— polish 只能修体例，
内容问题（身份错位、缺标题、文体错位）需要带着具体反馈让模型重写。

实测闭环价值：独立评审指出 gongwen_200「县委书记致辞写成我代表主办方」，
本管线可自动检出并触发重写。
"""
import json, os, sys, time, urllib.request

import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
exec(open("/Users/lishanni/model/howto/run_eval.py").read().split("def main()")[0])
from gw_polish import polish, detect_genre
from content_check import audit, build_fix_prompt

MODEL = "/Users/lishanni/model/G9v3-3B-gguf/model.gguf"

def gen(srv, messages, n=3000, timeout=900):
    body = json.dumps({
        "messages": messages, "max_tokens": n,
        "temperature": 0.7, "top_p": 0.95, "repeat_penalty": 1.1,
        "chat_template_kwargs": {"enable_thinking": False},
    }).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{srv.port}/v1/chat/completions",
                                 data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        return "", str(e)
    ch = (d.get("choices") or [{}])[0]
    return ch.get("message", {}).get("content", "").strip(), None

def write_gongwen(srv, instruction, material="", max_retry=1):
    """完整管线：生成 → 检查 → 定向重写 → 体例规范化"""
    prompt = f"{instruction}\n\n【材料】\n{material}" if material else instruction
    msgs = [{"role": "user", "content": prompt}]
    raw, err = gen(srv, msgs)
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
        raw2, err2 = gen(srv, msgs2)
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

if __name__ == "__main__":
    from compare_format import load_src, format_metrics, DIMS
    src = load_src()
    d = json.load(open("/Users/lishanni/model/howto/eval/holdout50.json"))
    # 只对检出问题的题目跑闭环（省时间）
    targets = []
    for r in d:
        s = src.get(r["bench_id"], {})
        ins = s.get("basic_instruction", "") or ""
        p = polish(r["text_base"], ins, s.get("information", "") or "")
        if audit(p, ins, r["genre"]):
            targets.append(r)
    print(f"检出问题的题目 {len(targets)} 篇，跑重写闭环", file=sys.stderr)
    if not targets:
        sys.exit(0)
    srv = Server(MODEL)
    fixed = 0
    try:
        for r in targets:
            s = src.get(r["bench_id"], {})
            ins = s.get("basic_instruction", "") or ""
            mat = s.get("information", "") or ""
            before = audit(polish(r["text_base"], ins, mat), ins, r["genre"])
            out, issues, retries = write_gongwen(srv, ins, mat)
            ok = len(issues) < len(before)
            fixed += ok
            print(f"  {r['bench_id']:20s} 重写{retries}次 "
                  f"问题 {len(before)}→{len(issues)} {'✓修复' if ok else '未改善'}",
                  file=sys.stderr)
            if issues:
                print(f"      剩余: {issues}", file=sys.stderr)
    finally:
        srv.stop()
    print(f"\n闭环修复 {fixed}/{len(targets)} 篇", file=sys.stderr)
