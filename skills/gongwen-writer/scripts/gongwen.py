#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文模式独立命令。

子命令：
  run     草稿 -> 模型 -> gongwen 后处理 -> DOCX -> 结构验证
  verify  已有 DOCX -> 结构验证 -> 文字预览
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


def _docx_script() -> Path:
    return Path(__file__).resolve().parents[2] / "docx" / "scripts" / "docx.sh"


def _render_docx(docx_path: Path, out_dir: Path) -> dict[str, object]:
    render_dir = out_dir / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            "bash",
            str(_docx_script()),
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


def _verify_docx(docx_path: Path, out_dir: Path) -> dict[str, object]:
    inspect_path = out_dir / "docx-inspect.json"
    audit_path = out_dir / "docx-audit.json"
    inspect_run = subprocess.run(
        [
            "bash",
            str(_docx_script()),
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
            str(_docx_script()),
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
    for item in inspect.get("paragraphs", [])[:40]:
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        location = item.get("location", "")
        preview_lines.append(f"- [{location}] {text}")
    preview_path = out_dir / "gongwen-preview.txt"
    preview_path.write_text("\n".join(preview_lines).rstrip() + "\n", encoding="utf-8")

    return {
        "inspect": inspect,
        "audit": audit,
        "preview_text": str(preview_path),
        "inspect_stdout": inspect_run.stdout.strip(),
        "inspect_stderr": inspect_run.stderr.strip(),
        "audit_stdout": audit_run.stdout.strip(),
        "audit_stderr": audit_run.stderr.strip(),
    }


def _run_workflow(args: argparse.Namespace) -> dict[str, object]:
    instruction = _read_text(args.instruction_file, default=args.instruction)
    if not instruction:
        raise SystemExit("--instruction or --instruction-file is required")
    material = _read_text(args.material_file, default=args.material or "")

    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    polished, issues, retries = write_gongwen(
        args.endpoint,
        instruction,
        material,
        max_retry=args.max_retry,
        model=args.model,
        issue_org=args.issue_org,
    )
    if not polished:
        return {"status": "error", "issues": issues}

    text_path = out_dir / "gongwen-polished.txt"
    text_path.write_text(polished, encoding="utf-8")
    docx_path = build_gongwen_docx(
        polished,
        out_dir / "gongwen-demo.docx",
        instruction=instruction,
        material=material,
        author=args.author,
        issue_org=args.issue_org,
        doc_number=args.doc_no,
        imprint_org=args.imprint_org,
        issue_date=args.issue_date,
        polish_text=False,
    )

    report: dict[str, object] = {
        "status": "ok",
        "endpoint": args.endpoint,
        "model": args.model,
        "retries": retries,
        "issues": issues,
        "text": str(text_path),
        "docx": str(docx_path),
        "verification": _verify_docx(docx_path, out_dir),
    }
    if args.render:
        report["render"] = _render_docx(docx_path, out_dir)

    report_path = out_dir / "gongwen-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["report"] = str(report_path)
    return report


def _verify_only(args: argparse.Namespace) -> dict[str, object]:
    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    docx_path = Path(args.input).expanduser().resolve()
    report: dict[str, object] = {
        "status": "ok",
        "docx": str(docx_path),
        "verification": _verify_docx(docx_path, out_dir),
    }
    if args.render:
        report["render"] = _render_docx(docx_path, out_dir)
    report_path = out_dir / "gongwen-verify-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["report"] = str(report_path)
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Standalone gongwen workflow command.")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Generate, export, and verify a gongwen DOCX")
    run.add_argument("--endpoint", default=os.environ.get("GONGWEN_BASE_URL", "http://127.0.0.1:8080"))
    run.add_argument("--model", default=os.environ.get("GONGWEN_MODEL"))
    run.add_argument("--instruction", default=DEFAULT_INSTRUCTION)
    run.add_argument("--material", default=DEFAULT_MATERIAL)
    run.add_argument("--instruction-file")
    run.add_argument("--material-file")
    run.add_argument("--output-dir", default="./gongwen-demo-out")
    run.add_argument("--author", default="PilotDeck")
    run.add_argument("--issue-org", default=None, help="发文机关名称；默认用“通知发布单位”占位")
    run.add_argument("--doc-no", default=None, help="发文字号；默认按“发文机关〔年份〕1号”生成")
    run.add_argument("--imprint-org", default=None, help="版记中的印发机关；默认用“发文机关办公室”")
    run.add_argument("--issue-date", default=None, help="成文/印发日期；默认从输入抽取，抽不到则用当天")
    run.add_argument("--max-retry", type=int, default=1)
    run.add_argument("--render", action="store_true", help="Also render PNG/PDF for manual visual review")

    verify = sub.add_parser("verify", help="Verify an existing gongwen DOCX")
    verify.add_argument("--input", required=True, help="Input .docx path")
    verify.add_argument("--output-dir", default="./gongwen-verify-out")
    verify.add_argument("--render", action="store_true", help="Also render PNG/PDF for manual visual review")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "run":
        report = _run_workflow(args)
    elif args.command == "verify":
        report = _verify_only(args)
    else:
        raise AssertionError("unreachable")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("status") == "ok" else 3


if __name__ == "__main__":
    raise SystemExit(main())
