#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 gongwen-writer 的输出落成 GB/T 9704 风格的 DOCX。"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gw_polish import extract_date, polish


# Use fonts available on macOS/Linux render hosts. They preserve the GB/T
# hierarchy and sizing while avoiding blank CJK glyphs when FangSong/FZXiaoBiao
# fonts are not installed (users may replace them with mandated local fonts).
TITLE_FONT = "PingFang SC"
BODY_FONT = "PingFang SC"
PAGE_FONT = "PingFang SC"
HEADER_FONT = "PingFang SC"
BODY_SIZE_PT = 16
TITLE_SIZE_PT = 22
HEADER_SIZE_PT = 22
PAGE_SIZE_PT = 14
LINE_SPACING_PT = 28
LEFT_MARGIN_CM = 2.8
RIGHT_MARGIN_CM = 2.6
TOP_MARGIN_CM = 3.7
BOTTOM_MARGIN_CM = 3.5
FIRST_LINE_INDENT_PT = 32
RED = "C00000"
BLACK = "000000"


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


def _normalize_issue_org(issue_org: str | None, fallback: str = "通知发布单位") -> str:
    org = (issue_org or "").strip()
    if not org:
        return fallback
    return re.sub(r"\s+", "", org)


def _derive_doc_number(issue_org: str, issue_date: str | None, serial: int = 1) -> str:
    year = datetime.date.today().year
    if issue_date:
        m = re.search(r"(\d{4})\s*年", issue_date)
        if m:
            year = int(m.group(1))
    return f"{issue_org}〔{year}〕{serial}号"


def _derive_imprint_org(issue_org: str) -> str:
    if issue_org.endswith("办公室"):
        return issue_org
    return f"{issue_org}办公室"


def _replace_issue_org_placeholders(text: str, issue_org: str) -> str:
    if not text or not issue_org:
        return text
    patterns = [
        r'^[　\s]*[（(]\s*通知发布单位\s*[）)]\s*$',
        r'^[　\s]*通知发布单位\s*$',
        r'^[　\s]*[（(]\s*发文单位\s*[）)]\s*$',
        r'^[　\s]*发文单位\s*$',
    ]
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        replaced = False
        for pat in patterns:
            if re.fullmatch(pat, line) or re.fullmatch(pat, stripped):
                lines.append(issue_org)
                replaced = True
                break
        if not replaced:
            lines.append(line)
    return "\n".join(lines)


def _append_imprint_block(lines: list[str], imprint_org: str, imprint_date: str) -> list[str]:
    block = ["", f"印发机关：{imprint_org}", f"印发日期：{imprint_date}"]
    while lines and not lines[-1].strip():
        lines.pop()
    return lines + block


def _ensure_issue_org_signature(text: str, issue_org: str, issue_date: str) -> str:
    """用发文机关补齐正文落款，避免模型只写日期不写署名。"""
    if not text or not issue_org:
        return text
    lines = text.splitlines()
    nonblank = [i for i, line in enumerate(lines) if line.strip()]
    if not nonblank:
        return text

    org_suffix = r"(局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|支部|委员会|办公室|单位)\s*$"
    date_pat = re.compile(r"^\s*\d{2,4}\s*[xX×]?\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$")
    date_index = None
    org_candidate = None
    for idx in nonblank[-6:]:
        s = lines[idx].strip().lstrip("　").strip()
        if date_pat.match(s) or (issue_date and s == issue_date):
            date_index = idx
        elif s == issue_org or re.search(org_suffix, s):
            org_candidate = idx

    if org_candidate is not None:
        lines[org_candidate] = issue_org
        if date_index is not None and issue_date:
            lines[date_index] = issue_date
        return "\n".join(lines)

    if date_index is not None:
        if issue_date:
            lines[date_index] = issue_date
        lines.insert(date_index, issue_org)
        return "\n".join(lines)

    lines.extend(["", issue_org, issue_date])
    return "\n".join(lines)


def _build_docx_local(
    *,
    polished_text: str,
    output_path: Path,
    title: str,
    author: str,
    issue_org: str,
    doc_number: str,
    imprint_org: str,
    issue_date: str,
) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    def apply_border(paragraph, *, top: dict[str, str | int] | None = None, bottom: dict[str, str | int] | None = None) -> None:
        p_pr = paragraph._p.get_or_add_pPr()
        p_bdr = p_pr.find(qn("w:pBdr"))
        if p_bdr is None:
            p_bdr = OxmlElement("w:pBdr")
            p_pr.append(p_bdr)

        def _make_border(tag: str, spec: dict[str, str | int]) -> None:
            el = p_bdr.find(qn(f"w:{tag}"))
            if el is None:
                el = OxmlElement(f"w:{tag}")
                p_bdr.append(el)
            el.set(qn("w:val"), str(spec.get("val", "single")))
            el.set(qn("w:sz"), str(spec.get("sz", 8)))
            el.set(qn("w:space"), str(spec.get("space", 0)))
            el.set(qn("w:color"), str(spec.get("color", BLACK)))

        if top:
            _make_border("top", top)
        if bottom:
            _make_border("bottom", bottom)

    def add_field(paragraph, field_code: str) -> None:
        run = paragraph.add_run()
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = field_code
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        run._r.append(begin)
        run._r.append(instr)
        run._r.append(separate)
        run._r.append(end)

    def apply_font(
        run,
        *,
        font: str,
        size_pt: int | None = None,
        bold: bool | None = None,
        color: str | None = None,
    ) -> None:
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
        if color is not None:
            run.font.color.rgb = RGBColor.from_string(color)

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
    doc.settings.odd_and_even_pages_header_footer = True
    for section in doc.sections:
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(TOP_MARGIN_CM)
        section.bottom_margin = Cm(BOTTOM_MARGIN_CM)
        section.left_margin = Cm(LEFT_MARGIN_CM)
        section.right_margin = Cm(RIGHT_MARGIN_CM)
        section.header_distance = Cm(1.0)
        section.footer_distance = Cm(1.2)
        section.different_first_page_header_footer = True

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

    first_section = doc.sections[0]
    first_header = first_section.first_page_header
    header_title = first_header.add_paragraph()
    header_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    header_title.paragraph_format.space_before = Pt(0)
    header_title.paragraph_format.space_after = Pt(0)
    header_title.paragraph_format.line_spacing = Pt(24)
    header_title.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    header_title_run = header_title.add_run(f"{issue_org}文件")
    apply_font(header_title_run, font=HEADER_FONT, size_pt=HEADER_SIZE_PT, color=RED)

    header_no = first_header.add_paragraph()
    header_no.alignment = WD_ALIGN_PARAGRAPH.CENTER
    header_no.paragraph_format.space_before = Pt(0)
    header_no.paragraph_format.space_after = Pt(0)
    header_no.paragraph_format.line_spacing = Pt(20)
    header_no.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    header_no_run = header_no.add_run(doc_number)
    apply_font(header_no_run, font=BODY_FONT, size_pt=BODY_SIZE_PT)

    header_rule = first_header.add_paragraph()
    header_rule.alignment = WD_ALIGN_PARAGRAPH.CENTER
    header_rule.paragraph_format.space_before = Pt(0)
    header_rule.paragraph_format.space_after = Pt(0)
    header_rule.paragraph_format.line_spacing = Pt(1)
    header_rule.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    header_rule.add_run(" ")
    apply_border(header_rule, bottom={"color": RED, "sz": 10, "space": 1})

    def add_footer(section_footer, align):
        p = section_footer.add_paragraph()
        p.alignment = align
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = Pt(18)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.add_run(" ")
        add_field(p, "PAGE")
        for run in p.runs:
            apply_font(run, font=PAGE_FONT, size_pt=PAGE_SIZE_PT)
        return p

    add_footer(first_section.first_page_footer, WD_ALIGN_PARAGRAPH.RIGHT)
    add_footer(first_section.footer, WD_ALIGN_PARAGRAPH.RIGHT)
    add_footer(first_section.even_page_footer, WD_ALIGN_PARAGRAPH.LEFT)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_before = Pt(12)
    title_p.paragraph_format.space_after = Pt(12)
    title_p.paragraph_format.line_spacing = Pt(LINE_SPACING_PT)
    title_p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    title_run = title_p.add_run(title)
    apply_font(title_run, font=TITLE_FONT, size_pt=TITLE_SIZE_PT, color=BLACK)

    polished_text = _replace_issue_org_placeholders(polished_text, issue_org)
    polished_text = _ensure_issue_org_signature(polished_text, issue_org, issue_date)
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

    imprint_block = _append_imprint_block([], imprint_org, issue_date)
    for raw_line in imprint_block:
        if not raw_line.strip():
            spacer = make_paragraph(doc)
            spacer.paragraph_format.space_after = Pt(0)
            continue
        p = make_paragraph(doc, raw_line, align=WD_ALIGN_PARAGRAPH.LEFT)
        if raw_line.startswith("印发机关："):
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(0)
            apply_border(p, top={"color": BLACK, "sz": 8, "space": 0})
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
    issue_org: str,
    doc_number: str,
    imprint_org: str,
    issue_date: str,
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
            "issue_org": issue_org,
            "doc_number": doc_number,
            "imprint_org": imprint_org,
            "issue_date": issue_date,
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
    issue_org: str | None = None,
    doc_number: str | None = None,
    imprint_org: str | None = None,
    issue_date: str | None = None,
    polish_text: bool = True,
) -> Path:
    output = Path(output_path).expanduser().resolve()
    normalized_issue_org = _normalize_issue_org(issue_org, fallback="")
    polished = polish(text, instruction, material, issue_org=normalized_issue_org) if polish_text else text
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

    issue_org = normalized_issue_org or "通知发布单位"
    issue_date = issue_date or extract_date(instruction, material)
    doc_number = (doc_number or "").strip() or _derive_doc_number(issue_org, issue_date)
    imprint_org = (imprint_org or "").strip() or _derive_imprint_org(issue_org)

    try:
        return _build_docx_local(
            polished_text=polished,
            output_path=output,
            title=title,
            author=author,
            issue_org=issue_org,
            doc_number=doc_number,
            imprint_org=imprint_org,
            issue_date=issue_date,
        )
    except ModuleNotFoundError:
        return _build_docx_via_docx_env(
            raw_text=text,
            instruction=instruction,
            material=material,
            title=title,
            author=author,
            issue_org=issue_org,
            doc_number=doc_number,
            imprint_org=imprint_org,
            issue_date=issue_date,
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
    parser.add_argument("--issue-org", default=None, help="发文机关名称；默认用“通知发布单位”占位")
    parser.add_argument("--doc-no", default=None, help="发文字号；默认按“发文机关〔年份〕1号”生成")
    parser.add_argument("--imprint-org", default=None, help="版记中的印发机关；默认用“发文机关办公室”")
    parser.add_argument("--issue-date", default=None, help="成文/印发日期；默认从输入抽取，抽不到则用当天")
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
            polished_text = polish(
                polished_text,
                spec.get("instruction", ""),
                spec.get("material", ""),
                issue_org=spec.get("issue_org", "") or "",
            )
        title = spec.get("title") or _derive_title(spec.get("instruction", ""), "公文")
        issue_org = _normalize_issue_org(spec.get("issue_org"), fallback="通知发布单位")
        issue_date = spec.get("issue_date") or extract_date(spec.get("instruction", ""), spec.get("material", ""))
        doc_number = (spec.get("doc_number") or "").strip() or _derive_doc_number(issue_org, issue_date)
        imprint_org = (spec.get("imprint_org") or "").strip() or _derive_imprint_org(issue_org)
        return_code_path = _build_docx_local(
            polished_text=polished_text,
            output_path=Path(spec["output_path"]).expanduser().resolve(),
            title=title,
            author=spec.get("author", "PilotDeck"),
            issue_org=issue_org,
            doc_number=doc_number,
            imprint_org=imprint_org,
            issue_date=issue_date,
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
        issue_org=args.issue_org,
        doc_number=args.doc_no,
        imprint_org=args.imprint_org,
        issue_date=args.issue_date,
        polish_text=not args.no_polish,
    )
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
