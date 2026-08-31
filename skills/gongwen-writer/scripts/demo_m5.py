#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 M5 本机演示 gongwen 模式的端到端流程。

流程：
1. 把一段公文草稿发给本地 OpenAI 兼容模型服务
2. 经过 gongwen-writer 做内容/体例后处理
3. 直接导出为 .docx
4. 可选渲染为 PDF 预览
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import os as _os

sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from gongwen_docx import build_gongwen_docx
from pipeline import write_gongwen


DEFAULT_INSTRUCTION = "请起草一份关于在统信OS信创环境下开展本地化智能公文写作能力验证的情况说明。"
DEFAULT_MATERIAL = """一、环境说明
兆芯 KX7000、海光 4 号 3450、飞腾 D3000 等机型默认搭载 16G 内存，通常不带 NPU；部分特殊 AIPC 机型例外。

二、方案目标
在无 NPU 环境下，提供本地化智能公文写作能力，输出符合 GB/T 9704-2012 的 Word 文档。

三、技术路线
以 PilotDeck + G9v3 作为主推组合；必要时使用文体后处理、结构化补全和 Word 落盘。

四、验证结果
已在海光虚拟机和本机 M5 上完成部署与复现验证，能够形成可交付的公文文档。
"""


def _read_text(value: str | None, *, default: str = "") -> str:
    if value is None:
        return default
    candidate = Path(value).expanduser()
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return value


def _render_docx(docx_path: Path, out_dir: Path) -> dict[str, object]:
    docx_script = Path(__file__).resolve().parents[2] / "docx" / "scripts" / "docx.sh"
    render_dir = out_dir / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            "bash",
            str(docx_script),
            "render",
            "--input",
            str(docx_path),
            "--out-dir",
            str(render_dir),
            "--emit-pdf",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return {
        "render_dir": str(render_dir),
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }


def _inspect_docx(docx_path: Path, out_dir: Path) -> dict[str, object]:
    docx_script = Path(__file__).resolve().parents[2] / "docx" / "scripts" / "docx.sh"
    inspect_path = out_dir / "docx-inspect.json"
    audit_path = out_dir / "docx-audit.json"
    inspect_run = subprocess.run(
        [
            "bash",
            str(docx_script),
            "inspect",
            "--input",
            str(docx_path),
            "--out",
            str(inspect_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    audit_run = subprocess.run(
        [
            "bash",
            str(docx_script),
            "audit",
            "--input",
            str(docx_path),
            "--out",
            str(audit_path),
            "--profile",
            "accessible",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    inspect = json.loads(inspect_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))

    preview_lines: list[str] = []
    preview_lines.append(f"标题: {inspect.get('metadata', {}).get('title', '')}")
    preview_lines.append(f"作者: {inspect.get('metadata', {}).get('author', '')}")
    preview_lines.append("")
    preview_lines.append("段落预览:")
    for item in inspect.get("paragraphs", [])[:30]:
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        location = item.get("location", "")
        preview_lines.append(f"- [{location}] {text}")
    preview_text = "\n".join(preview_lines).rstrip() + "\n"
    preview_path = out_dir / "gongwen-preview.txt"
    preview_path.write_text(preview_text, encoding="utf-8")

    return {
        "inspect": inspect,
        "audit": audit,
        "preview_text": str(preview_path),
        "inspect_stdout": inspect_run.stdout.strip(),
        "inspect_stderr": inspect_run.stderr.strip(),
        "audit_stdout": audit_run.stdout.strip(),
        "audit_stderr": audit_run.stderr.strip(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a gongwen end-to-end demo on M5.")
    parser.add_argument("--endpoint", default=os.environ.get("GONGWEN_BASE_URL", "http://127.0.0.1:8080"))
    parser.add_argument("--model", default=os.environ.get("GONGWEN_MODEL"))
    parser.add_argument("--instruction", default=DEFAULT_INSTRUCTION)
    parser.add_argument("--material", default=DEFAULT_MATERIAL)
    parser.add_argument("--instruction-file")
    parser.add_argument("--material-file")
    parser.add_argument("--output-dir", default="./gongwen-demo-out")
    parser.add_argument("--author", default="PilotDeck")
    parser.add_argument("--render", action="store_true", help="Also render PNG/PDF for manual visual review")
    args = parser.parse_args(argv)

    instruction = _read_text(args.instruction_file, default=args.instruction)
    material = _read_text(args.material_file, default=args.material)

    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    polished, issues, retries = write_gongwen(
        args.endpoint,
        instruction,
        material,
        max_retry=1,
        model=args.model,
    )
    if not polished:
        print(json.dumps({"status": "error", "issues": issues}, ensure_ascii=False, indent=2))
        return 3

    text_path = out_dir / "gongwen-polished.txt"
    text_path.write_text(polished, encoding="utf-8")
    report_path = out_dir / "gongwen-report.json"
    report = {
        "status": "ok",
        "endpoint": args.endpoint,
        "model": args.model,
        "retries": retries,
        "issues": issues,
        "text": str(text_path),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    docx_path = build_gongwen_docx(
        polished,
        out_dir / "gongwen-demo.docx",
        instruction=instruction,
        material=material,
        author=args.author,
        polish_text=False,
    )
    report["docx"] = str(docx_path)
    report["verification"] = _inspect_docx(docx_path, out_dir)

    if args.render:
        report["render"] = _render_docx(docx_path, out_dir)

    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
