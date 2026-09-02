#!/usr/bin/env python3
"""Focused regression checks for gongwen post-processing."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gw_polish import normalize_signature_org, polish


def main() -> int:
    raw = "关于开展安全检查的通知\n\n正文。\n\n上完成部\n2026年9月2日"
    polished = polish(raw, "请起草一份市教育局的通知", "", issue_org="市教育局")
    assert "上完成部" not in polished
    assert "市教育局" in polished
    assert "特此通知。" in polished

    replaced = normalize_signature_org(raw, "市教育局")
    assert "上完成部" not in replaced
    assert replaced.rstrip().endswith("2026年9月2日")
    print("gongwen post-processing checks: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
