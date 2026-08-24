#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文体例后处理器 —— 把模型输出的 Markdown 转为规范公文纯文本

设计依据（来自 12 篇 G9v3-3B 输出的实测统计）：
  粗体 **     282 处 (58%)  → 纯噪声，直接剥离
  有序 1.      84 处 (17%)  → 需按层级转中文序号，不能简单删
  列表 -       56 处 (12%)  → 转中文序号或合并入段
  标题 #       39 处 ( 8%)  → 转「一、」「（一）」
  分隔线 ---   11 处 ( 2%)  → 删除

公文层次规范（GB/T 9704 惯例）：
  第一层  一、二、三、
  第二层  （一）（二）（三）
  第三层  1. 2. 3.
  第四层  （1）（2）（3）
"""
import re, sys

CN = "一二三四五六七八九十"


def cn_num(n):
    """1->一, 10->十, 11->十一, 21->二十一; 大于 99 使用阿拉伯数字兜底。"""
    if n <= 0:
        return str(n)
    if n < 10:
        return CN[n - 1]
    if n < 20:
        return "十" + (CN[n - 11] if n > 10 else "")
    if n < 100:
        tens, ones = divmod(n, 10)
        return CN[tens - 1] + "十" + (CN[ones - 1] if ones else "")
    return str(n)


def parse_cn_num(value):
    """解析本工具支持范围内的中文序号，无法解析时返回 None。"""
    if not value:
        return None
    if value.isdigit():
        return int(value)
    if value == "十":
        return 10
    if value.startswith("十"):
        return 10 + (CN.find(value[1:]) + 1 if value[1:] in CN else 0)
    if "十" in value:
        tens, ones = value.split("十", 1)
        if tens in CN:
            return (CN.index(tens) + 1) * 10 + (CN.index(ones) + 1 if ones else 0)
    if value in CN:
        return CN.index(value) + 1
    return None

def strip_inline(s):
    """剥离行内 Markdown 标记，保留文字"""
    s = re.sub(r'\*\*\*(.+?)\*\*\*', r'\1', s)      # 粗斜体
    s = re.sub(r'\*\*(.+?)\*\*', r'\1', s)          # 粗体
    s = re.sub(r'(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)', r'\1', s)  # 斜体
    s = re.sub(r'__(.+?)__', r'\1', s)
    s = re.sub(r'`([^`]+)`', r'\1', s)              # 行内代码
    s = re.sub(r'~~(.+?)~~', r'\1', s)
    s = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', s)  # 链接
    # 残留的孤立标记
    s = s.replace('**', '').replace('##', '')
    return s

def convert(text, style="gov"):
    """转换为规范公文格式

    style="gov"  党政机关公文（一、（一）1.（1））
    """
    if not text:
        return text
    lines = text.split("\n")
    out = []
    # 各层级计数器
    cnt = {1: 0, 2: 0, 3: 0, 4: 0}
    last_level = 0
    min_head_depth = None   # 文档实际使用的最浅标题层级（有的模型从 ## 开始，有的从 ###）

    def reset_below(lv):
        for k in range(lv + 1, 5):
            cnt[k] = 0

    for raw in lines:
        line = raw.rstrip()

        # 分隔线：删除
        if re.match(r'^\s*([-*_])\s*\1\s*\1[\s\-*_]*$', line):
            continue

        # 代码围栏：删除标记保留内容
        if re.match(r'^\s*```', line):
            continue

        # ATX 标题 → 中文序号
        m = re.match(r'^(#{1,6})\s+(.*)$', line)
        if m:
            depth = len(m.group(1))
            body = strip_inline(m.group(2)).strip()
            if not body:
                continue
            # h1 视作标题行（不编号）
            if depth == 1:
                out.append(body)
                last_level = 0
                continue
            # ⚠ 标题本身已含规范编号体系时，只剥标记不再叠加序号。
            #   法律文书/章程用「第一章」「第一条」，制度用「第X部分」——
            #   若强行加「一、」会产生「一、第一章 总则」这类荒谬编号（实测 bug）。
            if re.match(r'^第[一二三四五六七八九十百零\d]+[章条节编部分]', body) or \
               re.match(r'^[（(][一二三四五六七八九十\d]+[）)]', body) or \
               re.match(r'^[一二三四五六七八九十]+、', body):
                # 已有编号：进入新章节须重置下级序号，否则 1./2. 会跨章节连编
                m3 = re.match(r'^([一二三四五六七八九十]+)、', body)
                if m3:
                    parsed = parse_cn_num(m3.group(1))
                    if parsed is not None:
                        cnt[1] = max(cnt[1], parsed)
                    reset_below(1)
                elif re.match(r'^第[一二三四五六七八九十百零\d]+[章节编]', body):
                    reset_below(1)
                else:
                    reset_below(2)
                out.append(body)
                last_level = 1
                continue
            body = re.sub(r'^[（(]?[一二三四五六七八九十\d]+[)）、.．]\s*', '', body)
            if not body:
                continue
            # h2 起始映射到一级「一、」。若文档从 h3 开始（无 h2），
            # 也归到一级，避免正文直接出现「（一）」而缺失「一、」层。
            if min_head_depth is None:
                min_head_depth = depth
            lv = min(depth - min_head_depth + 1, 3)
            cnt[lv] += 1
            reset_below(lv)
            last_level = lv
            if lv == 1:
                out.append(f"{cn_num(cnt[1])}、{body}")
            elif lv == 2:
                out.append(f"（{cn_num(cnt[2])}）{body}")
            else:
                out.append(f"{cnt[3]}.{body}")
            continue

        # 无序列表 → 按缩进定层级
        m = re.match(r'^(\s*)[-*+]\s+(.*)$', line)
        if m:
            indent = len(m.group(1).replace("\t", "    "))
            body = strip_inline(m.group(2)).strip()
            if not body:
                continue
            # 已自带序号的，剥掉重编
            body = re.sub(r'^[（(]?[一二三四五六七八九十\d]+[)）、.．]\s*', '', body)
            lv = 3 if indent < 2 else 4
            cnt[lv] += 1
            reset_below(lv)
            last_level = lv
            if lv == 3:
                out.append(f"{cnt[3]}.{body}")
            else:
                out.append(f"（{cnt[4]}）{body}")
            continue

        # 有序列表 → 保留层级语义
        m = re.match(r'^(\s*)(\d+)[.、．)]\s+(.*)$', line)
        if m:
            indent = len(m.group(1).replace("\t", "    "))
            body = strip_inline(m.group(3)).strip()
            if not body:
                continue
            lv = 3 if indent < 2 else 4
            cnt[lv] += 1
            reset_below(lv)
            last_level = lv
            if lv == 3:
                out.append(f"{cnt[3]}.{body}")
            else:
                out.append(f"（{cnt[4]}）{body}")
            continue

        # 引用块：剥标记
        line = re.sub(r'^\s*>\s?', '', line)

        # 普通行：剥行内标记
        s = strip_inline(line)

        # 「一、xxx」这类模型自己写对的，同步计数器并重置下级
        # ⚠ 关键：进入新章节必须让 1./2./3. 重新起算，否则会出现
        #   「一、…1.2.  二、…3.4.」跨章节连编（独立评审实测指出的体例错误）
        m2 = re.match(r'^[　\s]*([一二三四五六七八九十]+)、', s)
        if m2:
            parsed = parse_cn_num(m2.group(1))
            if parsed is not None:
                cnt[1] = max(cnt[1], parsed)
            reset_below(1)
            last_level = 1
        # 「（一）」同理，重置其下级
        elif re.match(r'^[　\s]*[（(][一二三四五六七八九十]+[）)]', s):
            reset_below(2)
            last_level = 2

        out.append(s)

    # 合并多余空行（公文段落间最多一个空行）
    res = []
    blank = 0
    for l in out:
        if not l.strip():
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        res.append(l)
    txt = "\n".join(res).strip()
    # 行尾多余空格
    txt = re.sub(r'[ \t]+$', '', txt, flags=re.M)
    return txt

if __name__ == "__main__":
    src = sys.stdin.read() if not sys.argv[1:] else open(sys.argv[1]).read()
    print(convert(src))
