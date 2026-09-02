#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文体例补全器 v2 —— 在 gw_format 清洗基础上，补全确定性的公文要素

实验发现（12题实测）：
  后处理清 Markdown：31.2 → 0.0 处，中文层级 8% → 92%   ✅ 完胜
  但结束语仅 8%、落款仅 17%     ← 长系统提示词无法改善（prompt 方案仅 17%/8%）

结论：结束语、落款、成文日期是**确定性模板要素**，不应指望模型生成。
      文种可从指令推断，发文单位可从材料抽取，日期用系统时间。
      本模块负责补全这三项。
"""
import re, sys, os, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gw_format import convert as base_convert

# 文种 → 规范结束语
CLOSING = {
    "通知": "特此通知。",
    "通报": "特此通报。",
    "公告": "特此公告。",
    "报告": "特此报告。",
    "请示": "妥否，请批示。",
    "批复": "此复。",
    "函":   "专此函达。",
    "意见": "请遵照执行。",
    "决定": "特此决定。",
    "纪要": "",           # 纪要无结束语
    "方案": "",
    "讲话": "",           # 讲话稿/发言稿无
    "发言": "",
    "主持词": "",
    "心得": "",
    "总结": "",
    "汇报": "特此汇报。",
    "调研报告": "特此报告。",
}

# 文种识别优先级（长词优先，避免"工作报告"误判为"报告"以外的）
GENRE_PATTERNS = [
    (r'主持词|主持稿', "主持词"),
    (r'心得体会|学习体会', "心得"),
    (r'讲话稿|讲话|致辞', "讲话"),
    (r'发言材料|发言稿|发言', "发言"),
    (r'会议纪要|纪要', "纪要"),
    (r'调研报告', "调研报告"),
    (r'工作方案|实施方案|方案', "方案"),
    (r'汇报材料|汇报', "汇报"),
    (r'规章制度|管理制度|制度', "制度"),
    (r'工作总结|总结', "总结"),
    (r'请示', "请示"),
    (r'批复', "批复"),
    (r'通报', "通报"),
    (r'公告', "公告"),
    (r'意见', "意见"),
    (r'决定', "决定"),
    (r'报告', "报告"),
    (r'通知', "通知"),
    (r'函', "函"),
]

def detect_genre(instruction, text=""):
    """从指令(优先)与正文推断文种"""
    for pat, name in GENRE_PATTERNS:
        if re.search(pat, instruction):
            return name
    # 退回到正文标题行
    head = "\n".join(text.strip().split("\n")[:3])
    for pat, name in GENRE_PATTERNS:
        if re.search(pat, head):
            return name
    return ""

# 以「部」等机构后缀结尾但并非机构的词 —— 误当落款主体是成文事故
# ⚠ 实测：gongwen_438 落款写成「退休干部」，diyifanwenwang_309 写成「及工信部」，
#   评审均判为「明显错误的发文主体」，单篇体例分直接掉到 4-5。
NOT_ORG = re.compile(
    r'(?:干部|内部|全部|部分|大部|局部|外部|底部|头部|细部|东部|西部|南部|北部|中部'
    r'|支部|俱乐部|下部|上部|腹部|背部|本部|该部|各部|全厅|大厅|客厅|餐厅)$')
# 机构名前常粘连的连词/介词，须剥离后再判定
ORG_PREFIX = re.compile(r'^(?:及|和|与|或|同|并|由|向|至|到|给|对|从|经|含|暨|、|以及)+')

# 机构后缀 —— 长后缀在前，正则择先匹配
_ORG_SUFFIX = (r'(?:人民政府|委员会|管理局|办公室|集团公司|有限公司|'
               r'党委|学院|医院|协会|中心|局|厅|部)')

def _clean_org(name):
    """剥离粘连连词并排除伪机构名，不合格返回空串"""
    n = ORG_PREFIX.sub("", (name or "").strip())
    if len(n) < 3 or NOT_ORG.search(n):
        return ""
    return n

def extract_org(instruction, material=""):
    """从指令/材料抽取发文单位"""
    src = instruction + "\n" + material
    # 显式标注
    m = re.search(r'(?:发文单位|发文机关|落款单位|单位)[：:]\s*([^\n，。；]{2,30})', src)
    if m:
        c = _clean_org(m.group(1))
        if c:
            return c
    # 指令中的机构名常粘着动词与量词：「请起草一份市教育局的通知」
    # 先剥掉指令套话，再走通用抽取
    src = re.sub(r'(?:请|帮我|需要|麻烦)?(?:撰写|起草|生成|写)(?:一[篇份个])?', '', src)
    # "XX局""XX委"等机构名 —— 逐个候选检验，跳过伪机构
    # ⚠ 机构名常以占位符开头（「XX县人民政府」「X乡人民政府」），
    #   纯中文字符类匹配不到，须允许前缀含 X/×
    # ⚠ 后缀必须按长度降序，否则 [一-龥]{n} 贪婪吃掉「人民政府」只剩「府」不匹配；
    #   中间段用非贪婪，避免跨越到后文机构
    for m in re.finditer(r'((?:[XxＸ×]{1,3})?[一-龥]{1,10}?' + _ORG_SUFFIX + r')', src):
        c = _clean_org(m.group(1))
        if c:
            return c
    return ""

def extract_date(instruction, material=""):
    """从材料抽取成文日期，无则用今天"""
    src = instruction + "\n" + material
    m = re.search(r'(?:发文日期|成文日期|日期)[：:]\s*(\d{2,4}[xX×]*\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)', src)
    if m:
        return m.group(1).strip()
    m = re.search(r'(\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)', src)
    if m:
        return m.group(1).strip()
    t = datetime.date.today()
    return f"{t.year}年{t.month}月{t.day}日"

def has_closing(text):
    return bool(re.search(
        r'(特此通知|特此报告|特此通报|特此公告|特此决定|特此汇报|专此函达|此致|妥否[，,]请批示|此复|请遵照执行)',
        text))

def has_signature(text):
    lines = [l for l in text.strip().split("\n") if l.strip()]
    tail = "\n".join(lines[-5:]) if lines else ""
    ORG = r'(局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|支部|委员会|办公室)'
    return bool(re.search(ORG + r'\s*$', tail, re.M))

def normalize_signature_org(text, expected_org):
    """Replace a hallucinated tail organization with the explicit issuer."""
    org = (expected_org or "").strip()
    if not text or not org:
        return text
    lines = text.split("\n")
    ORG = re.compile(r'^[　\s]*[^，。；！？:：]{2,30}(局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|支部|委员会|办公室)\s*$')
    DATE = re.compile(r'^\s*\d{2,4}\s*[xX×]*\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$')
    nonblank = [i for i, line in enumerate(lines) if line.strip()]
    tail = nonblank[-8:]
    date_idx = next((i for i in reversed(tail) if DATE.match(lines[i])), None)
    candidates = [i for i in tail if ORG.match(lines[i])]
    if not candidates:
        return text
    candidate = candidates[-1]
    if lines[candidate].strip() != org:
        lines[candidate] = org
    if date_idx is not None and date_idx > candidate:
        lines[date_idx] = lines[date_idx].strip()
    return "\n".join(lines)

def has_date_tail(text):
    lines = [l for l in text.strip().split("\n") if l.strip()]
    tail = "\n".join(lines[-4:]) if lines else ""
    return bool(re.search(r'\d{2,4}\s*[xX×]*\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日', tail))

def _sig_start(lines):
    """定位落款区起始行号 —— 落款是尾部连续的短行（机构名/日期），不含句末标点

    ⚠ 原实现用「最后 4 行一律不缩进」近似落款区，导致 gongwen_531 的
      「3. 4.」两个序号行恰好落进尾部 4 行而漏缩进，评审判「层级参差」。
    """
    ORG = r'(局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|支部|委员会|办公室)\s*$'
    DATE = r'\d{2,4}\s*[xX×]*\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$'
    start = len(lines)
    for i in range(len(lines) - 1, -1, -1):
        s = lines[i].strip()
        if not s:
            continue
        # 落款行：短、无句末标点、是机构名或日期
        if len(s) <= 30 and not re.search(r'[。；！？]', s) and \
           (re.search(ORG, s) or re.search(DATE, s)):
            start = i
            continue
        break
    return start

def indent_body(text):
    """正文段落首行缩进两个全角空格（标题、序号行、落款不缩进）"""
    out = []
    lines = text.split("\n")
    n = len(lines)
    sig = _sig_start(lines)
    for i, l in enumerate(lines):
        s = l.rstrip()
        if not s.strip():
            out.append(""); continue
        # 已缩进
        if s.startswith("　"):
            out.append(s); continue
        # 标题行（前两行且不含句号）
        if i < 2 and "。" not in s:
            out.append(s); continue
        # 主送机关（以冒号结尾）—— 仅限文首附近的短称谓行
        # ⚠ 评审两轮点名：段中引导句「…重点开展了以下几方面工作：」也以冒号结尾，
        #   被误判为主送机关而漏缩进（10/15 篇命中）。主送机关只出现在标题之后、
        #   正文之前，且不含逗号等句内标点。
        if i < 6 and len(s.strip()) <= 30 and not re.search(r'[，。；、]', s) \
                and re.match(r'^[^\n]{2,30}[：:]\s*$', s):
            out.append(s); continue
        # 落款区
        if i >= sig:
            out.append(s); continue
        out.append("　　" + s)
    # 二次校正：序号行必须与正文同样缩进（首轮可能因位置判断漏掉）
    fixed = []
    for i, l in enumerate(out):
        if l and not l.startswith("　") and re.match(
                r'^\s*(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十\d]+[）)]|\d+[.．])', l):
            if 0 < i < sig:
                l = "　　" + l.lstrip()
        fixed.append(l)
    out = fixed
    return "\n".join(out)

def strip_meta_comments(text):
    """删除模型的元评论 —— 公文中绝不能出现「（注意：…建议确认…）」这类自言自语

    实测案例：G9v3-3B 在台风通知里写出
    「为切实防范台风"鲇鱼"（注意：此处应为"鲇鱼"可能存在笔误，建议确认…）灾害」
    """
    # 括号内含元评论关键词的整段删除
    META = (r'(注意[：:]|建议确认|请核实|此处应为|可能存在笔误|如需.{0,8}请|'
            r'仅供参考|本文为|注[：:]\s*本|请根据实际|需结合.{0,10}实际情况|'
            r'此材料可根据|以增强实效性|可补充具体|建议补充具体|'
            r'具体实施需|建议在正式.{0,10}中补充|可根据.{0,10}调整|请自行[补填])')
    text = re.sub(r'[（(][^（()）]{0,120}?' + META + r'[^（()）]{0,120}?[）)]', '', text)
    # 整行/整句是元评论的
    META_LINE = (r'(请根据实际|仅供参考|需结合.{0,12}实际|具体实施需|'
                 r'建议在正式.{0,12}补充|以上内容.{0,10}(参考|示例)|本文(仅|为).{0,10}(参考|示例|框架)|'
                 r'不构成正式.{0,10}文件|建议.{0,6}(律师|专业人士).{0,6}审(阅|核)|'
                 r'根据实际(情况)?填写|具体.{0,6}根据实际|'
                 r'此(材料|文|稿).{0,10}可?根据|以增强(实效性|针对性|说服力)|'
                 r'改写说明|修改说明|生成说明|以上为?(改写|修改)|'
                 r'可补充具体(数据|案例)|建议补充)')
    lines = []
    for l in text.split("\n"):
        if re.match(r'^\s*[（(]?\s*(注[：:]|说明[：:]|备注[：:])', l) and re.search(META_LINE, l):
            continue
        core = re.sub(r'[\s　]', '', l)
        mm = re.search(META_LINE, l)
        if mm and len(core) < 60 and len(mm.group(0)) >= len(core) * 0.5:
            continue   # 整行几乎全是元评论才删
        # 句中元评论：删该句
        l = re.sub(r'[^。；\n]{0,60}' + META_LINE + r'[^。；\n]{0,80}[。；]?', '', l)
        lines.append(l)
    text = "\n".join(lines)
    # 清理删除后遗留的多余空格
    text = re.sub(r'[ \t]{2,}', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text

def move_attachment_before_signature(text):
    """附件说明应在落款之前 —— 模型常把它放到落款之后"""
    lines = text.split("\n")
    att_idx = [i for i, l in enumerate(lines) if re.match(r'^\s*附\s*件\s*[：:]', l)]
    if not att_idx:
        return text
    ai = att_idx[0]
    # 找落款单位行（附件之前的最后一个机构名行）
    ORG = r'(局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|委员会|办公室)\s*$'
    sig_idx = None
    for i in range(ai - 1, -1, -1):
        if re.search(ORG, lines[i].strip()):
            sig_idx = i
            break
    if sig_idx is None:
        return text
    # 附件在落款之后 → 上移到落款之前
    att_block = []
    j = ai
    while j < len(lines) and (j == ai or lines[j].strip()):
        att_block.append(lines[j]); j += 1
    rest = lines[:sig_idx] + att_block + [""] + lines[sig_idx:ai] + lines[j:]
    out, blank = [], 0
    for l in rest:
        if not l.strip():
            blank += 1
            if blank > 1: continue
        else:
            blank = 0
        out.append(l)
    return "\n".join(out)

def normalize_placeholders(text, issue_org=""):
    """把模型的各式待填标记统一成公文惯用的下划线占位，保留语义提示。

    ⚠ 不能直接删除 —— 占位符所在行往往是正文内容（如「一般项目：[请填写营业范围]」），
    删行会丢信息；留着原样又是体例硬伤。折中：转成「（略）」或下划线并保留提示词。
    """
    # [请在此处填写具体的营业范围] → （营业范围）
    def repl_inner(inner):
        hint = re.sub(r'^(请在此处填写|请填写|此处填写|如需，?请明确列出|填写)\s*', '', inner).strip()
        hint = re.sub(r'[，。；].*$', '', hint)
        return f"（{hint}）" if 1 <= len(hint) <= 18 else "＿＿＿＿"
    def repl(m):
        return repl_inner(m.group(1))
    text = re.sub(r'\[([^\[\]]{2,60})\]', repl, text)
    text = re.sub(r'【([^【】]{2,60})】', repl, text)
    # 模型常用全角圆括号包裹发文机关/日期等占位；有上下文时直接替换，
    # 否则转为语义占位，避免留下“发文机关：”这类空标签。
    def paren_repl(m):
        inner = m.group(1).strip()
        if issue_org and re.fullmatch(r'(?:通知发布单位|发文单位|发文机关|单位名称)', inner):
            return issue_org
        if re.fullmatch(r'(?:日期|成文日期|签发日期|年月日)', inner):
            return "（成文日期）"
        return repl_inner(inner)
    text = re.sub(r'[（(]([^（）()]{2,60})[）)]', paren_repl, text)
    # 裸下划线统一长度
    text = re.sub(r'_{2,}', '＿＿＿＿', text)
    return text

def dedup_signature_placeholder(text):
    """删除模型自写的落款占位符 —— 如「学校名称（可加盖公章）」「日期：年 月 日」

    实测 diyifanwenwang_1：模型写了占位落款，polish 又追加真实日期，造成重复。
    """
    lines = text.split("\n")
    out = []
    for l in lines:
        s2 = l.strip()
        if re.match(r'^(单位名称|学校名称|发文单位|公司名称|机构名称)\s*[（(]?(可)?加盖(公章|印章)[)）]?\s*$', s2):
            continue
        if re.match(r'^日期\s*[：:]\s*[年月日\s　]*$', s2):
            continue
        if re.match(r'^[（(]\s*(盖章|公章|签字|落款)\s*[)）]\s*$', s2):
            continue
        out.append(l)
    return "\n".join(out)

def trim_incomplete_tail(text):
    """截断修复：撞上 max_tokens 时输出会停在半句，删掉不完整的末段

    实测 gongwen_477（3476字）停在「三是，要加强落实，强化主动性」。
    保留完整句子，丢弃残句，避免公文以半句结尾。
    """
    t = text.rstrip()
    if not t or t[-1] in "。！？；：”」）.!?":
        return text
    tail_lines = [line.strip() for line in t.split("\n") if line.strip()]
    if tail_lines:
        tail = tail_lines[-1]
        if re.fullmatch(r'\d{2,4}\s*[xX×]?\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日', tail):
            return text
        if re.fullmatch(r'[一二三四五六七八九十〇零]{2,20}|[一-龥]{2,30}(?:局|委|办|部|厅|公司|中心|管理局|政府|集团|学校|医院|协会|党委|支部|委员会|办公室)', tail):
            return text
    # 从后往前找最后一个完整句子的终止符
    for i in range(len(t) - 1, max(0, len(t) - 400), -1):
        if t[i] in "。！？":
            return t[:i + 1]
    return text

def drop_empty_clauses(text):
    """删除有标题无正文的空条款 —— 属「成文事故」，评审直接扣体例分

    ⚠ 实测 diyifanwenwang_309：「第十五条 解释权归属」后无任何正文，
      紧接「第十六条 施行时间」，评审判「附则残缺，明显的成文事故」。
      宁可删掉空壳条款，也不能留半截。
    """
    CLAUSE = re.compile(r'^[　\s]*第[一二三四五六七八九十百零\d]+条[\s　]*\S*[\s　]*$')
    lines = text.split("\n")
    keep = [True] * len(lines)
    for i, l in enumerate(lines):
        if not CLAUSE.match(l):
            continue
        # 向后找正文：遇到下一个条/章标题前，是否有实质内容
        has_body = False
        for j in range(i + 1, len(lines)):
            s = lines[j].strip()
            if not s:
                continue
            if CLAUSE.match(lines[j]) or re.match(
                    r'^[　\s]*第[一二三四五六七八九十百零\d]+[章节编]', lines[j]):
                break
            has_body = True
            break
        if not has_body:
            keep[i] = False
    out = [l for l, k in zip(lines, keep) if k]
    return re.sub(r'\n{3,}', '\n\n', "\n".join(out))

def strip_stray_english(text):
    """删除夹在中文里的英文单词 —— 公文不得中英混写

    ⚠ 实测 gongwen_531：「继续发扬攻坚克难的 spirit」，评审直接点名。
      只删被中文包围的孤立英文词，保留 GDP/5G/AI 这类通行缩写与专名。
    """
    KEEP = {"GDP", "CPI", "PPI", "AI", "GB", "ISO", "WTO", "APP", "IT",
            "PPP", "EPC", "CBD", "OA", "ERP", "5G", "4G", "6G", "DNA"}
    MARK = "\x00"
    def _rep(m):
        w = m.group(2)
        if w.upper() in KEEP or w.isupper():
            return m.group(0)
        return MARK          # 打标记，稍后连同悬空助词一起清理
    # 前后至少一侧是中文的孤立英文词；可选吞掉紧邻的前置「的/之」
    t = re.sub(r'(?<=[\u4e00-\u9fa5])(的|之)?[ \t]*([A-Za-z]{2,})[ \t]*(?=[\u4e00-\u9fa5，。、；：！？）])',
               _rep, text)
    # 删词处若后接结构助词「的」，一并删掉：「这是<MARK>的体现」→「这是体现」
    t = t.replace(MARK + "的", "").replace(MARK, "")
    t = re.sub(r'[ \t]{2,}', ' ', t)
    return t

def flatten_md_table(text):
    """Markdown 表格 → 公文行文 —— 公文正文不使用表格语法

    ⚠ 实测 diyifanwenwang_846：正文里留着 |------|----------| 分隔行，
      评审判为 Markdown 残留。表格两列时转成「要点：说明」的分条叙述。
    """
    lines = text.split("\n")
    out, i = [], 0
    SEP = re.compile(r'^[　\s]*\|[\s:|-]*\|[　\s]*$')
    ROW = re.compile(r'^[　\s]*\|(.+)\|[　\s]*$')
    while i < len(lines):
        if not ROW.match(lines[i]):
            out.append(lines[i]); i += 1; continue
        # 收集连续表格行
        blk = []
        while i < len(lines) and ROW.match(lines[i]):
            blk.append(lines[i]); i += 1
        rows = []
        for l in blk:
            if SEP.match(l):
                continue          # 丢弃 |---|---| 分隔行
            cells = [c.strip() for c in ROW.match(l).group(1).split("|")]
            cells = [c for c in cells if c]
            if cells:
                rows.append(cells)
        if not rows:
            continue
        # 首行若是表头（列数与后续一致且无句末标点）则丢弃
        if len(rows) > 1 and not re.search(r'[。；]', "".join(rows[0])) \
                and len(rows[0]) == len(rows[1]):
            rows = rows[1:]
        for n, cells in enumerate(rows, 1):
            if len(cells) >= 2:
                body = "；".join(cells[1:]).rstrip("。；")
                out.append(f"　　{n}.{cells[0]}。{body}。")
            else:
                out.append(f"　　{n}.{cells[0]}")
    return "\n".join(out)

def fix_duplicate_headings(text):
    """一级序号重复时重新连续编号 —— 「一二三四三四」是明显的体例事故

    ⚠ 实测 gongwen_477：一级标题出现两个「三、」两个「四、」，
      评审判「层级明显错乱」。只在检测到重复时才重排，避免误伤正常文档。
    """
    CN = "一二三四五六七八九十"
    H1 = re.compile(r'^([　\s]*)([一二三四五六七八九十]+)、([　\s]*)(.*)$')
    lines = text.split("\n")
    idx = [i for i, l in enumerate(lines) if H1.match(l)]
    if len(idx) < 2:
        return text
    nums = [H1.match(lines[i]).group(2) for i in idx]
    if len(set(nums)) == len(nums):
        return text               # 无重复，不动
    for k, i in enumerate(idx, 1):
        m = H1.match(lines[i])
        cn = CN[k - 1] if k <= 10 else "十" + CN[k - 11]
        # 序号与标题之间不留空格（GB/T 9704）
        lines[i] = f"{m.group(1)}{cn}、{m.group(4)}"
    return "\n".join(lines)

def unify_ordinal_style(text):
    """「第一，」「第三、」混用 → 统一为「一、」

    ⚠ 实测 gongwen_333：前两条用「第一，」后三条用「第三、」，
      评审判「序号体例不统一」。公文一级序号规范写法是「一、」。
    """
    P = re.compile(r'^([　\s]*)第([一二三四五六七八九十]+)[，,、]([　\s]*)')
    lines = text.split("\n")
    hits = [i for i, l in enumerate(lines) if P.match(l)]
    if len(hits) < 2:
        return text
    # 已有「一、」体系时才可能冲突；两套并存或标点不一致即统一
    puncts = {P.match(lines[i]).group(0).strip()[-1] for i in hits}
    has_plain = any(re.match(r'^[　\s]*[一二三四五六七八九十]+、', l) for l in lines)
    if len(puncts) == 1 and not has_plain:
        return text               # 通篇一致且无混用，保留原样
    for i in hits:
        m = P.match(lines[i])
        lines[i] = f"{m.group(1)}{m.group(2)}、" + lines[i][m.end():]
    return "\n".join(lines)

def tidy_headings(text):
    """标题行细节：序号后不留空格、标题末尾不加句号

    ⚠ 评审两轮均点名：「一、 强化党建引领」序号后多一个半角空格；
      「一、健全组织领导体系，压实责任。」标题带句号。
      GB/T 9704：层次序号后紧接标题文字，标题不用句号收尾。
    """
    NUM = r'(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十\d]+[）)]|\d+[.．])'
    out = []
    for l in text.split("\n"):
        m = re.match(r'^([　\s]*)(' + NUM + r')[ \t]+(\S.*)$', l)
        if m:
            l = m.group(1) + m.group(2) + m.group(3)
        # 小标题的冒号/顿号后残留半角空格：「1.深化理论学习： 通过…」
        # ⚠ 评审两轮点名，9/15 篇命中
        l = re.sub(r'([：:；;，,。])[ \t]+(?=[\u4e00-\u9fa5])', r'\1', l)
        # 标题行（短、无内部句号）末尾的句号去掉
        m2 = re.match(r'^([　\s]*)(' + NUM + r')(.*)$', l)
        if m2:
            body = m2.group(3)
            if len(body) <= 40 and body.endswith("。") and "。" not in body[:-1]:
                l = m2.group(1) + m2.group(2) + body[:-1]
        out.append(l)
    return "\n".join(out)

def fill_date_placeholder(text, date):
    """落款处的日期占位符替换成真实成文日期

    ⚠ 实测 gongwen_253：模型自写「（日期）」，has_date_tail 判不出日期，
      但 dedup 又没删掉它，结果成文日期停在未填充状态，评审判为要素缺失。
    """
    if not date:
        return text
    lines = text.split("\n")
    PH = re.compile(r'^[　\s]*[（(]?\s*(?:日\s*期|成文日期|年\s*月\s*日|'
                    r'[Xx×]{2,4}\s*年\s*[Xx×]{1,2}\s*月\s*[Xx×]{1,2}\s*日)'
                    r'\s*[）)]?\s*$')
    for i in range(len(lines) - 1, max(-1, len(lines) - 8), -1):
        if PH.match(lines[i]) and lines[i].strip():
            lines[i] = date
            return "\n".join(lines)
    return text

def cut_degenerate_loop(text):
    """截断退化循环 —— 模型重复输出同一句几十次

    实测 gongwen_477：「三是，要加强落实，强化主动性…」原样重复 60+ 次，
    独立评审判为「完全不可用」。检测到连续重复即从首次重复处截断。
    """
    lines = [l for l in text.split("\n")]
    seen = {}
    cut = None
    for i, l in enumerate(lines):
        key = re.sub(r'[\s　0-9０-９.．、（）()]', '', l)[:40]
        if len(key) < 12:
            continue
        if key in seen:
            seen[key] += 1
            if seen[key] >= 3:      # 同一句出现 3 次以上 → 退化
                cut = seen.setdefault(key + "__first", i)
                cut = min(cut, i)
                break
        else:
            seen[key] = 1
            seen[key + "__first"] = i
    if cut is None:
        return text
    return "\n".join(lines[:cut]).rstrip()

def polish(text, instruction="", material="", add_signature=True, do_indent=True, issue_org=""):
    """完整体例处理：清洗 → 去元评论 → 补结束语 → 补落款日期 → 附件归位 → 缩进"""
    t = base_convert(text)
    if not t.strip():
        return t
    t = strip_meta_comments(t)

    t = cut_degenerate_loop(t)    # 先砍退化循环，再修残句
    t = trim_incomplete_tail(t)   # 必须在补结束语之前，否则残句会夹在正文与结语之间
    t = drop_empty_clauses(t)     # 删空壳条款，须在补结束语前（否则结语被误判为条款正文）
    t = strip_stray_english(t)
    t = flatten_md_table(t)       # Markdown 表格转公文分条叙述
    t = fix_duplicate_headings(t) # 一级序号重复则重排
    t = unify_ordinal_style(t)    # 「第一，」「第三、」混用则统一
    t = tidy_headings(t)          # 序号后去空格、标题去句号

    genre = detect_genre(instruction, t)
    closing = CLOSING.get(genre, "")

    # 补结束语（仅法定公文文种，讲话稿/心得等不补）
    if closing and not has_closing(t):
        t = t.rstrip() + "\n\n" + closing

    # 补落款与日期
    t = fill_date_placeholder(t, extract_date(instruction, material))
    if add_signature and genre not in ("讲话", "发言", "心得", "主持词", "总结"):
        org = (issue_org or "").strip() or extract_org(instruction, material)
        date = extract_date(instruction, material)
        if org:
            t = normalize_signature_org(t, org)
        need_org = org and not has_signature(t)
        need_date = not has_date_tail(t)
        if need_org or need_date:
            block = []
            if need_org: block.append(org)
            if need_date: block.append(date)
            if block:
                t = t.rstrip() + "\n\n" + "\n".join(block)

    t = normalize_placeholders(t, extract_org(instruction, material))
    t = dedup_signature_placeholder(t)
    t = move_attachment_before_signature(t)
    if do_indent:
        t = indent_body(t)
    return t

if __name__ == "__main__":
    src = sys.stdin.read()
    print(polish(src))
