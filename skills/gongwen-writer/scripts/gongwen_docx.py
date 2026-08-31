#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 gongwen-writer 的输出落成 GB/T 9704 风格的 DOCX。"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gw_polish import polish


TITLE_FONT = "Heiti SC"
BODY_FONT = "Heiti SC"
BODY_SIZE_PT = 16
TITLE_SIZE_PT = 22
LINE_SPACING_PT = 28
LEFT_MARGIN_CM = 2.8
RIGHT_MARGIN_CM = 2.6
TOP_MARGIN_CM = 3.7
BOTTOM_MARGIN_CM = 3.5
FIRST_LINE_INDENT_PT = 32


def _docx_skill_script() -> Path:
    return Path(__file__).resolve().parents[2] / "docx" / "scripts" / "docx.sh"


def _ensure_docx_python() -> str:
    """确保 docx skill 依赖可用，并返回其 venv python。"""
    script = _docx_skill_script()
    check = subprocess.run(
        ["bash", str(script), "check"],
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        payload = json.loads(check.stdout)
        python_path = payload.get("python_path") or ""
        if python_path:
            return str(python_path)

    fix = subprocess.run(
        ["bash", str(script), "fix"],
        capture_output=True,
        text=True,
    )
    if fix.returncode != 0:
        raise RuntimeError(
            "DOCX dependencies are missing and could not be installed.\n"
            f"check stdout: {check.stdout}\ncheck stderr: {check.stderr}\n"
            f"fix stdout: {fix.stdout}\nfix stderr: {fix.stderr}"
        )
    after = subprocess.run(
        ["bash", str(script), "check"],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(after.stdout)
    python_path = payload.get("python_path") or ""
    if not python_path:
        raise RuntimeError("docx skill did not report a usable python_path")
    return str(python_path)


def _is_blank(line: str) -> bool:
    return not line.strip()


def _is_title_candidate(line: str) -> bool:
    s = line.strip().lstrip("　").strip()
    if not s or len(s) > 80:
        return False
    if re.search(r"[。！？；:：]$", s):
        return False
    if re.match(r"^(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十\d]+[）)]|\d+[.．、])", s):
        return False
    if s.startswith("附件"):
        return False
    return True


def _derive_title(instruction: str | None, fallback: str = "公文") -> str:
    if not instruction:
        return fallback
    text = re.sub(r"^\s*(请|帮我|麻烦|需要)?(?:起草|撰写|生成|写|拟定)\s*(?:一[份篇个])?", "", instruction.strip())
    text = re.sub(r"[“”\"'（）()<>《》\[\]【】]", "", text)
    text = text.split("。")[0].split("；")[0].split("，")[0].strip()
    text = re.sub(r"\s+", "", text)
    if not text:
        return fallback
    return text[:30]


def _detect_signature_start(lines: list[str]) -> int | None:
    org_pat = r"(局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|支部|委员会|办公室)\s*$"
    date_pat = r"\d{2,4}\s*[xX×]?\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$"
    for idx in range(len(lines) - 1, -1, -1):
        s = lines[idx].strip().lstrip("　").strip()
        if not s:
            continue
        if len(s) <= 30 and not re.search(r"[。；！？]", s) and (re.search(org_pat, s) or re.search(date_pat, s)):
            continue
        return idx + 1
    return None


def _strip_leading_fullwidth_spaces(line: str) -> tuple[str, bool]:
    if line.startswith("　　"):
        return line.lstrip("　"), True
    if line.startswith("　"):
        return line.lstrip("　"), True
    return line, False


def _load_text(path_or_text: str) -> str:
    candidate = Path(path_or_text).expanduser()
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return path_or_text


def _build_docx_local(
    *,
    polished_text: str,
    output_path: Path,
    title: str,
    author: str,
) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    def apply_font(run, *, font: str, size_pt: int | None = None, bold: bool | None = None) -> None:
        run.font.name = font
        r_pr = run._element.get_or_add_rPr()
        r_fonts = r_pr.rFonts
        if r_fonts is None:
            r_fonts = OxmlElement("w:rFonts")
            r_pr.insert(0, r_fonts)
        r_fonts.set(qn("w:ascii"), font)
        r_fonts.set(qn("w:hAnsi"), font)
        r_fonts.set(qn("w:eastAsia"), font)
        r_fonts.set(qn("w:cs"), font)
        r_fonts.set(qn("w:hint"), "eastAsia")
        lang = r_pr.find(qn("w:lang"))
        if lang is None:
            lang = OxmlElement("w:lang")
            r_pr.append(lang)
        lang.set(qn("w:val"), "zh-CN")
        lang.set(qn("w:eastAsia"), "zh-CN")
        if size_pt is not None:
            run.font.size = Pt(size_pt)
        if bold is not None:
            run.bold = bold

    def make_paragraph(doc: Document, text: str = "", *, align=WD_ALIGN_PARAGRAPH.LEFT):
        p = doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.line_spacing = Pt(LINE_SPACING_PT)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.space_after = Pt(0)
        if text:
            p.add_run(text)
        return p

    doc = Document()
    for section in doc.sections:
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(TOP_MARGIN_CM)
        section.bottom_margin = Cm(BOTTOM_MARGIN_CM)
        section.left_margin = Cm(LEFT_MARGIN_CM)
        section.right_margin = Cm(RIGHT_MARGIN_CM)

    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(BODY_SIZE_PT)
    normal.paragraph_format.line_spacing = Pt(LINE_SPACING_PT)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    normal.paragraph_format.space_after = Pt(0)

    props = doc.core_properties
    props.title = title
    props.author = author
    props.subject = "GB/T 9704-2012 公文"
    props.comments = "Generated by gongwen-writer"

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_after = Pt(12)
    title_p.paragraph_format.line_spacing = Pt(LINE_SPACING_PT)
    title_p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    title_run = title_p.add_run(title)
    apply_font(title_run, font=TITLE_FONT, size_pt=TITLE_SIZE_PT, bold=True)

    lines = polished_text.splitlines()
    if lines and title and _is_title_candidate(lines[0]) and lines[0].strip().lstrip("　").strip() == title:
        lines = lines[1:]
    signature_start = _detect_signature_start(lines) if lines else None
    for idx, raw_line in enumerate(lines):
        if _is_blank(raw_line):
            blank = make_paragraph(doc)
            blank.paragraph_format.space_after = Pt(6)
            continue

        line, had_indent = _strip_leading_fullwidth_spaces(raw_line.rstrip())
        stripped = line.strip()
        if not stripped:
            continue

        if signature_start is not None and idx >= signature_start:
            p = make_paragraph(doc, stripped, align=WD_ALIGN_PARAGRAPH.RIGHT)
            for run in p.runs:
                apply_font(run, font=BODY_FONT, size_pt=BODY_SIZE_PT)
            continue

        if stripped.startswith("附件"):
            p = make_paragraph(doc, stripped, align=WD_ALIGN_PARAGRAPH.LEFT)
            for run in p.runs:
                apply_font(run, font=BODY_FONT, size_pt=BODY_SIZE_PT)
            continue

        p = make_paragraph(doc, stripped, align=WD_ALIGN_PARAGRAPH.LEFT)
        if had_indent:
            p.paragraph_format.first_line_indent = Pt(FIRST_LINE_INDENT_PT)
        for run in p.runs:
            apply_font(run, font=BODY_FONT, size_pt=BODY_SIZE_PT)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


def _build_docx_via_docx_env(
    *,
    raw_text: str,
    instruction: str,
    material: str,
    title: str | None,
    author: str,
    output_path: Path,
    polish_text: bool,
) -> Path:
    python_path = _ensure_docx_python()
    with tempfile.TemporaryDirectory(prefix="gongwen_docx_") as temp_dir:
        spec_path = Path(temp_dir) / "spec.json"
        spec = {
            "raw_text": raw_text,
            "instruction": instruction,
            "material": material,
            "title": title,
            "author": author,
            "output_path": str(output_path),
            "polish_text": polish_text,
        }
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        completed = subprocess.run(
            [python_path, str(Path(__file__).resolve()), "--internal-build", "--spec", str(spec_path)],
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "DOCX export failed.\n"
                f"stdout: {completed.stdout}\n"
                f"stderr: {completed.stderr}"
            )
    return output_path


def build_gongwen_docx(
    text: str,
    output_path: str | Path,
    *,
    instruction: str = "",
    material: str = "",
    title: str | None = None,
    author: str = "PilotDeck",
    polish_text: bool = True,
) -> Path:
    output = Path(output_path).expanduser().resolve()
    polished = polish(text, instruction, material) if polish_text else text
    lines = polished.splitlines()
    nonempty = [line for line in lines if line.strip()]
    if not nonempty:
        raise ValueError("Empty gongwen text")

    if title is None:
        first = nonempty[0].strip().lstrip("　").strip()
        if _is_title_candidate(first):
            title = first
        else:
            title = _derive_title(instruction, fallback="公文")

    try:
        return _build_docx_local(
            polished_text=polished,
            output_path=output,
            title=title,
            author=author,
        )
    except ModuleNotFoundError:
        return _build_docx_via_docx_env(
            raw_text=text,
            instruction=instruction,
            material=material,
            title=title,
            author=author,
            output_path=output,
            polish_text=polish_text,
        )


def _cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Export gongwen text to a DOCX file.")
    parser.add_argument("--input", help="Input text file or literal text")
    parser.add_argument("--output", help="Output .docx path")
    parser.add_argument("--instruction", default="", help="Optional prompt used for polishing")
    parser.add_argument("--material", default="", help="Optional supporting material")
    parser.add_argument("--title", default=None, help="Force the document title")
    parser.add_argument("--author", default="PilotDeck")
    parser.add_argument("--no-polish", action="store_true", help="Skip gongwen post-processing")
    parser.add_argument("--internal-build", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--spec", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.internal_build:
        if not args.spec:
            raise SystemExit("--spec is required with --internal-build")
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        polished_text = spec["raw_text"]
        if spec.get("polish_text", True):
            polished_text = polish(polished_text, spec.get("instruction", ""), spec.get("material", ""))
        title = spec.get("title") or _derive_title(spec.get("instruction", ""), "公文")
        return_code_path = _build_docx_local(
            polished_text=polished_text,
            output_path=Path(spec["output_path"]).expanduser().resolve(),
            title=title,
            author=spec.get("author", "PilotDeck"),
        )
        print(str(return_code_path))
        return 0

    if not args.input or not args.output:
        parser.error("--input and --output are required")

    text = _load_text(args.input)
    material = _load_text(args.material) if args.material else ""
    path = build_gongwen_docx(
        text,
        args.output,
        instruction=args.instruction,
        material=material,
        title=args.title,
        author=args.author,
        polish_text=not args.no_polish,
    )
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
