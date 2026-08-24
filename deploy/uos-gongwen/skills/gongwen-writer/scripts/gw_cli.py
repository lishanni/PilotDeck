#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""确定性后处理 CLI —— 把模型原始输出规范化为公文纯文本。

不需要模型，纯规则，可离线管道调用：

    # 从文件
    python3 gw_cli.py -i raw.txt -r "请起草一份关于开展安全生产检查的通知"

    # 从管道
    cat raw.txt | python3 gw_cli.py -r "请起草…" > final.txt

    # 同时做内容体检（身份错位/缺标题/文体错位）
    python3 gw_cli.py -i raw.txt -r "请起草…" --check
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gw_polish import polish, detect_genre
from content_check import audit


def main():
    ap = argparse.ArgumentParser(description="公文体例后处理（确定性，无需模型）")
    ap.add_argument("-i", "--input", help="模型原始输出文件；省略则读 stdin")
    ap.add_argument("-o", "--output", help="输出文件；省略则写 stdout")
    ap.add_argument("-r", "--instruction", default="", help="原始写作要求（用于判定文种）")
    ap.add_argument("-m", "--material", default="", help="参考材料")
    ap.add_argument("--material-file", help="从文件读取参考材料")
    ap.add_argument("--no-signature", action="store_true", help="不补落款和结束语")
    ap.add_argument("--no-indent", action="store_true", help="不做首行缩进")
    ap.add_argument("--check", action="store_true", help="同时输出内容问题体检结果")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出")
    a = ap.parse_args()

    raw = open(a.input, encoding="utf-8").read() if a.input else sys.stdin.read()
    if not raw.strip():
        print("错误：输入为空", file=sys.stderr)
        return 1

    material = a.material
    if a.material_file:
        with open(a.material_file, encoding="utf-8") as f:
            material = f.read()

    genre = detect_genre(a.instruction, raw)
    out = polish(raw, a.instruction, material,
                 add_signature=not a.no_signature,
                 do_indent=not a.no_indent)
    issues = audit(out, a.instruction, genre) if a.check else []

    if a.json:
        payload = json.dumps({"genre": genre, "text": out, "issues": issues},
                             ensure_ascii=False, indent=2)
        (open(a.output, "w", encoding="utf-8") if a.output else sys.stdout).write(payload + "\n")
    else:
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(out + "\n")
            print(f"已写入 {a.output}（文种：{genre}）", file=sys.stderr)
        else:
            print(out)
        if a.check:
            if issues:
                print(f"\n[内容体检] {'；'.join(issues)}", file=sys.stderr)
            else:
                print("\n[内容体检] 未检出问题", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
