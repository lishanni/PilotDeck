#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公文质量校验闭环 v2 —— 覆盖 219 条独立评语中的高频失分项

评语统计（219 条）：
  体例/序号     69%   ← polish 已覆盖大部分，但仍有残留
  编造/杜撰     54%   ← 从未系统处理，是最大的未开垦区
  元评论        43%   ← polish 覆盖不全
  要点缺失      25%
  重复/退化     25%
  身份/口吻错位  24%

关键洞察：前三类合计占绝大多数，且**都是可机器检测的输出缺陷**，
而非"模型写不出好内容"。之前失败的手段都在试图改变模型行为；
本方案坚持已验证的规律 —— 只修输出，但把「修」做彻底：
  检测 → 定位到具体句子 → 让模型只重写那一句 → 再校验

与失败的 pipeline.py 区别：不是让模型重写整篇（那会引入新问题），
而是**句子级定向替换**。
"""
import re, sys, os, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ---------- 一、编造/杜撰检测（54% 评语命中，最大未开垦区）----------

# 权威政治提法白名单（正确表述）
CORRECT_TERMS = {
    "放管服": ["放管事", "放管俯", "管放服"],
    "政银企": ["政银行", "政企银"],
    "两个确立": [],
    "两个维护": [],
    "四个意识": [], "四个自信": [],
    "五位一体": [], "四个全面": [],
    "枫桥经验": ["枫桥模式"],
}

# 真实存在的常用法规名（用于识别杜撰）
REAL_REGULATIONS = [
    "中华人民共和国宪法", "中国共产党章程", "中华人民共和国公司法",
    "中华人民共和国高等教育法", "中华人民共和国劳动法", "中华人民共和国安全生产法",
    "党政机关公文处理工作条例", "中国共产党纪律处分条例",
    "中国共产党廉洁自律准则", "中国共产党问责条例",
    "党政领导干部选拔任用工作条例", "宗教事务条例",
    "信访工作条例", "优化营商环境条例", "政府信息公开条例",
]

def detect_fabrication(text, instruction="", material=""):
    """返回 [(类型, 原文片段, 建议)]"""
    issues = []
    src = instruction + "\n" + material

    # 1. 政治提法错写
    for right, wrongs in CORRECT_TERMS.items():
        for w in wrongs:
            if w in text:
                issues.append(("提法错写", w, right))

    # 2. 杜撰法规名 —— 书名号内含「法/条例/规定/办法」但不在白名单且材料中无据
    for m in re.finditer(r'《([^》]{4,40}(?:法|条例|规定|办法|准则|细则|纲要))》', text):
        name = m.group(1)
        if name in src:
            continue
        if any(r in name or name in r for r in REAL_REGULATIONS):
            continue
        issues.append(("疑似杜撰法规", f"《{name}》", "删除或改为材料中确有的文件"))

    # 3. 杜撰机构 —— 材料中无据的具体机构名
    for m in re.finditer(r'([一-龥]{2,12}(?:研究会|促进会|联合会|指挥部|领导小组办公室|专班))', text):
        org = m.group(1)
        if org not in src:
            issues.append(("疑似杜撰机构", org, "改为材料中确有的机构或泛称"))

    # 4. 虚构信源 —— 无材料时却声称「根据材料」
    if not material.strip():
        for m in re.finditer(r'[^。；\n]{0,30}(?:根据|依据|按照)(?:您|你)?(?:提供的)?材料[^。；\n]{0,30}[。；]?', text):
            issues.append(("虚构信源", m.group(0)[:40], "删除该表述"))
        for m in re.finditer(r'材料(?:显示|表明|中提到)[^。；\n]{0,30}', text):
            issues.append(("虚构信源", m.group(0)[:40], "删除该表述"))

    # 5. 杜撰的「数字提法」—— 公文特有高频错误
    #    真实提法有固定表述，模型常生造「五软一专」「三化四抓」这类
    KNOWN_NUM_TERMS = {
        "两个确立", "两个维护", "两个结合", "两个一以贯之", "两个毫不动摇",
        "四个意识", "四个自信", "四个全面", "四个最严", "四个到位",
        "五位一体", "五个必须", "六稳六保", "三严三实", "三个代表",
        "三个务必", "八项规定", "六项纪律", "一岗双责", "三重一大",
        "放管服", "最多跑一次", "枫桥经验", "四史", "十四五",
    }
    for m in re.finditer(r'[「""]?([一二三四五六七八九十两]\s*[个大项条严化抓]?[一-龥]{1,6})[」""]?(?=[相关的重要论述|精神|要求|部署])', text):
        term = re.sub(r'[\s「」""]', '', m.group(1))
        if not (3 <= len(term) <= 8):
            continue
        # 白名单用「包含」判断：抽取到的可能是「两个确立的」这类带尾字的
        if any(k in term or term in k for k in KNOWN_NUM_TERMS):
            continue
        if term in src:
            continue
        issues.append(("疑似杜撰提法", term, "改为规范提法或删除"))
    # 数字提法后接明显错误的解释
    for m in re.finditer(r'(两个一以贯之)[^。；\n]{0,20}(基本国策|保值增值的基本)', text):
        issues.append(("提法误释", m.group(0)[:30],
                       "两个一以贯之指：坚持党对国有企业的领导、建立现代企业制度"))

    for m in re.finditer(r'[一-龥][A-Za-z]{3,}|[A-Za-z]{3,}[一-龥]', text):
        issues.append(("中英混写", m.group(0), "改为中文"))

    # 去重
    seen, out = set(), []
    for t, s, sug in issues:
        k = (t, s)
        if k not in seen:
            seen.add(k); out.append((t, s, sug))
    return out

def auto_fix_fabrication(text, issues):
    """确定性可修的直接修 —— 提法错写、虚构信源、中英混写"""
    fixed = text
    remaining = []
    for typ, seg, sug in issues:
        if typ == "提法错写":
            fixed = fixed.replace(seg, sug)
        elif typ == "虚构信源":
            fixed = fixed.replace(seg, "")
        elif typ == "中英混写":
            # 只删纯英文串，保留中文
            fixed = re.sub(r'[A-Za-z]{3,}', '', fixed)
        else:
            remaining.append((typ, seg, sug))   # 杜撰法规/机构需模型改写
    fixed = re.sub(r'[ \t]{2,}', ' ', fixed)
    fixed = re.sub(r'\n{3,}', '\n\n', fixed)
    return fixed, remaining


# ---------- 五、材料口径篡改检测（忠实度维度，评审两轮点名）----------

# 「拟态」词 → 不可升格为「实态」词
#   材料「申请债券204.67亿元」→ 输出「已成功获批204.67亿元」，评审判为篡改口径
TENTATIVE = r'(申请|拟申请|申报|拟|计划|建议|争取|力争|正在|尚未|待|初步|谋划|酝酿|上报)'
ACHIEVED  = r'(已获批|已批准|已核准|成功获批|获批|已到位|已下达|已核销|已完成|' \
            r'已实现|全部完成|超额完成|圆满完成|如期完成)'
# 无据比较：材料未给基准却断言超越
UNGROUNDED_CMP = r'(远超|大幅超过|超出预期|遥遥领先|名列前茅|位居前列|创历史新高|' \
                 r'超额完成年度|提前完成年度)'

def _numbers(s):
    return set(re.findall(r'\d+(?:\.\d+)?', s))

def detect_distortion(text, material):
    """比对材料与输出，检出口径升格与无据比较

    ⚠ 定位方式：以数字为锚。同一个数字在材料里是「申请」，在输出里成了
      「已获批」，即为口径篡改。纯文本比对无法定位，数字锚定可以。
    """
    issues = []
    if not (material or "").strip():
        return issues
    # 1. 口径升格 —— 按数字锚定
    for m in re.finditer(r'[^。；\n]{0,50}' + ACHIEVED + r'[^。；\n]{0,50}', text):
        seg = m.group(0)
        nums = _numbers(seg)
        if not nums:
            continue
        for n in nums:
            # 材料中含同一数字的句子
            for mm in re.finditer(r'[^。；\n]{0,60}' + re.escape(n) + r'[^。；\n]{0,60}', material):
                src_sent = mm.group(0)
                if re.search(TENTATIVE, src_sent) and not re.search(ACHIEVED, src_sent):
                    issues.append(("口径篡改", seg.strip()[:60],
                                   f"材料原文为「{src_sent.strip()[:40]}」，"
                                   f"属拟办事项，不得写成已完成"))
                    break
            else:
                continue
            break
    # 2. 无据比较 —— 输出断言「远超目标」但材料无目标值
    HAS_TARGET = re.search(r'(年度目标|目标值|计划数|预算数|序时进度|目标任务)', material or "")
    if not HAS_TARGET:
        for m in re.finditer(r'[^。；\n]{0,45}' + UNGROUNDED_CMP + r'[^。；\n]{0,35}', text):
            issues.append(("无据比较", m.group(0).strip()[:60],
                           "材料未给出对比基准，删除该评价性表述"))
    # 去重
    seen, out = set(), []
    for t, sg, sug in issues:
        if (t, sg) in seen:
            continue
        seen.add((t, sg)); out.append((t, sg, sug))
    return out

def fix_distortion(text, material):
    """确定性修复：口径降格 + 删无据比较

    口径篡改改写成材料原口径（「已成功获批」→「已申请」）；
    无据比较直接删除评价小句，保留事实数据。
    """
    issues = detect_distortion(text, material)
    t = text
    DOWNGRADE = {
        "已成功获批": "已申请", "成功获批": "已申请", "已获批": "已申请",
        "已批准": "已申报", "已核准": "已申报", "已到位": "已申请",
        "已下达": "已申报", "已核销": "已申报",
    }
    for typ, seg, sug in issues:
        if typ == "口径篡改":
            new_seg = seg
            for k, v in DOWNGRADE.items():
                if k in new_seg:
                    new_seg = new_seg.replace(k, v); break
            if new_seg != seg:
                t = t.replace(seg, new_seg, 1)
        elif typ == "无据比较":
            # 删掉以顿号/逗号引出的评价小句，保留主句
            cut = re.sub(r'[，、]\s*' + UNGROUNDED_CMP + r'[^。；\n]{0,30}', '', seg)
            if cut != seg:
                t = t.replace(seg, cut, 1)
            else:
                t = t.replace(seg, re.sub(UNGROUNDED_CMP + r'[^。；\n]{0,30}', '', seg), 1)
    t = re.sub(r'[ \t]{2,}', ' ', t)
    t = re.sub(r'（\s*）|\(\s*\)', '', t)
    return t, issues


# ---------- 六、自造提法/机制名检测 ----------

# 通行的真实提法与工作用语白名单 —— 命中即放行
#   ⚠ 实测教训：20 处引号命名里 19 处是真实提法（四议两公开、一岗双责、
#     一网通办、十四五…），只有「六选三政治风险防控机制」是自造的。
#     一刀切删除会毁掉正常公文，必须靠白名单区分。
KNOWN_PHRASES = {
    # 政治提法
    "两个确立", "两个维护", "两个结合", "两个一以贯之", "两个毫不动摇", "两个务必",
    "四个意识", "四个自信", "四个全面", "四个最严", "四个到位", "四个不摘",
    "五位一体", "六稳六保", "三严三实", "三个代表", "三个务必", "三个区分开来",
    "八项规定", "六项纪律", "一岗双责", "三重一大", "四风", "四史", "十四五", "十五五",
    "第一议题", "两学一做", "不忘初心", "三会一课", "双百方针",
    # 基层治理与政务服务通用语
    "四议两公开", "枫桥经验", "放管服", "最多跑一次", "一网通办", "一网统管",
    "一网通管", "一站式", "一窗受理", "一次办好", "一件事一次办", "接诉即办",
    "街乡吹哨部门报到", "三务公开", "阳光村务", "一村一策", "一户一策", "一人一档",
    "一卡通", "一键查询", "一图看懂", "双随机一公开", "互联网+", "放管结合",
    "五个必须", "三下乡", "河长制", "林长制", "田长制", "路长制", "楼长制",
    # 常见的组织性表述（非专有名词，属正常行文）
    "一把手", "关键少数", "头雁效应", "最后一公里", "组合拳", "定盘星", "压舱石",
    "微腐败", "苍蝇式腐败", "小官巨腐", "一票否决", "回头看", "问题清单", "责任清单",
    # 有标准释义的通行提法 —— 模型写对释义是优点，不得当作自编
    "七种能力", "八项本领", "五个必由之路", "六个必须坚持", "十个明确",
    "四种形态", "第一种形态", "三个区分", "六个如何", "四大考验", "四种危险",
    "三会一课", "两个平方", "四个自我", "五个坚持", "六项要求",
}


# 通行提法的权威释义 —— 模型括注与此不符即为篡改
OFFICIAL_GLOSS = {
    "七种能力": "政治能力、调查研究能力、科学决策能力、改革攻坚能力、"
              "应急处突能力、群众工作能力、抓落实能力",
    "八项本领": "学习本领、政治领导本领、改革创新本领、科学发展本领、"
              "依法执政本领、群众工作本领、狠抓落实本领、驾驭风险本领",
    "四个意识": "政治意识、大局意识、核心意识、看齐意识",
    "四个自信": "道路自信、理论自信、制度自信、文化自信",
    "三严三实": "严以修身、严以用权、严以律己、谋事要实、创业要实、做人要实",
    "四种形态": "经常开展批评和自我批评、党纪轻处分和组织处理、"
              "党纪重处分和重大职务调整、严重违纪涉嫌违法立案审查",
    "放管服": "简政放权、放管结合、优化服务",
    "六稳": "稳就业、稳金融、稳外贸、稳外资、稳投资、稳预期",
    "六保": "保居民就业、保基本民生、保市场主体、保粮食能源安全、"
           "保产业链供应链稳定、保基层运转",
}

_NAMED = re.compile(r'(机制|工程|行动|体系|模式|平台|计划|品牌|战法|办法|工作法)$')


def _cn_count(term):
    """从「三个带头」抽出数目 3；抽不出返回 0"""
    CN = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    m = re.match(r'^([\u4e00-\u9fa5])', term)
    return CN.get(m.group(1), 0) if m else 0

def _is_expanded(text, pos, term):
    """判断数字提法在其后的正文里是否被逐条展开

    公文的展开写法有三种：「即/指/包括」直接释义、「一是…二是…」分条、
    「1. 2. 3.」编号。任一满足且条目数达标即视为已展开。
    """
    tail = text[pos:pos + 900]
    if re.match(r'^[^。；\n]{0,12}(?:即|指|是指|即指|包括|即：|为：)', tail):
        return True
    n = _cn_count(term)
    if n < 2:
        return False
    ORD = len(re.findall(r'(?:^|[。；\n　])(?:一是|二是|三是|四是|五是|六是)', tail))
    NUM = len(re.findall(r'(?:^|[\n　])\s*[1-9][.．、]', tail))
    return max(ORD, NUM) >= min(n, 3)

def detect_invented_terms(text, instruction="", material=""):
    """检出无据的自造提法 —— 引号内的数字提法或机制命名

    ⚠ 评审点名：「六选三政治风险防控机制」查无此提法，属自造。
      判定三关：不在材料/指令中 + 不在通行提法白名单 + 形如数字提法或机制命名。
    """
    src = instruction + "\n" + material
    issues = []
    for m in re.finditer(r'[\u201c"「]([^\u201d"」\n]{3,20})[\u201d"」]', text):
        q = m.group(1)
        if q in src:
            continue
        core = re.sub(r'[\s、，。]', '', q)
        if core in KNOWN_PHRASES or any(k in core for k in KNOWN_PHRASES):
            continue
        # 数字提法（「六选三」「三个带头」）或机制命名（「XX防控机制」）
        is_num = bool(re.match(r'^[一二三四五六七八九十两百千]', core))
        if not (is_num or _NAMED.search(core)):
            continue
        # 数字提法若在正文中被展开，视为本文自定义，放行
        #   ⚠ 公文最常见的展开方式是「一是…二是…三是…」，不是「即/指」。
        #     实测「三个加强」后接三个「一是/二是/三是」，属合法自定义；
        #     而「三个带头」通篇无展开，「六选三」凭空出现，才是真自造。
        if is_num and _is_expanded(text, m.end(), q):
            continue
        issues.append(("自造提法", q, "改为通行提法，或在文中给出明确释义，或直接删除引号命名"))
    seen, out = set(), []
    for t, sg, sug in issues:
        if sg in seen:
            continue
        seen.add(sg); out.append((t, sg, sug))
    return out


# ---------- 七、固定提法内涵篡改检测 ----------

def _gloss_map(src):
    """从材料中抽取「提法（释义）」对照表"""
    out = {}
    for m in re.finditer(r'[\u201c"「]([^\u201d"」\n]{2,12})[\u201d"」]\s*[（(]([^）)\n]{4,80})[）)]', src):
        out[m.group(1)] = m.group(2)
    return out

def detect_gloss_distortion(text, instruction="", material=""):
    """材料给出了提法的规范释义，输出却改写了释义内容

    ⚠ 评审点名：材料写「四同时（同研究、同部署、同检查、同考核）」，
      输出改成「（同研究、同谋划、同推进、同考核）」—— 把「同部署、同检查」
      换成了「同谋划、同推进」，是对固定提法内涵的篡改。

    另一类：材料只给字头未给释义，输出自行编造释义（「走、看、访、巡、报」
    被编成「走访观察、听取反馈、访问询问、巡查核实、信息上报」）。
    """
    src = instruction + "\n" + material
    if not src.strip():
        return []
    glosses = _gloss_map(src)
    issues = []
    for m in re.finditer(r'[\u201c"「]([^\u201d"」\n]{2,12})[\u201d"」]\s*[（(]([^）)\n]{4,80})[）)]', text):
        term, gloss = m.group(1), m.group(2)
        if term in glosses:
            # 材料有释义 —— 逐项比对
            a = [x for x in re.split(r'[、，,；;]', glosses[term]) if x.strip()]
            b = [x for x in re.split(r'[、，,；;]', gloss) if x.strip()]
            if set(a) != set(b):
                issues.append(("释义篡改", m.group(0),
                               f'[[{term}]]（{glosses[term]}）'))
        elif term in src:
            # 材料提到该提法但未给释义 —— 可能是自编释义
            # ⚠ 通行提法有标准释义 —— 写对是优点，写错是硬伤。
            #   实测「七种能力」被括注成「学习教育能力、创新攻坚能力…」，
            #   与十九届五中全会原文不符，评审判为释义篡改。
            #   故：有权威释义的核对，核对不过则删括注；无权威释义的放行。
            if term in OFFICIAL_GLOSS:
                std = set(re.split(r'[、，,；;]', OFFICIAL_GLOSS[term]))
                got = set(x.strip() for x in re.split(r'[、，,；;]', gloss) if x.strip())
                if got and not (got <= std):
                    issues.append(("释义不符", m.group(0), f'[[{term}]]'))
                continue
            if term in KNOWN_PHRASES or any(k in term for k in KNOWN_PHRASES):
                continue
            issues.append(("自编释义", m.group(0), f'[[{term}]]'))
    seen, out = set(), []
    for t, sg, sug in issues:
        if sg in seen:
            continue
        seen.add(sg); out.append((t, sg, sug))
    return out

def fix_gloss_distortion(text, instruction="", material=""):
    """释义篡改 → 用材料原释义覆盖；自编释义 → 删掉括号只留提法"""
    issues = detect_gloss_distortion(text, instruction, material)
    t = text
    for typ, seg, sug in issues:
        term = re.search(r'\[\[(.+?)\]\]', sug).group(1)
        rest = sug.split("]]", 1)[1]
        repl = f'\u201c{term}\u201d{rest}'
        t = t.replace(seg, repl, 1)
    return t, issues


# ---------- 八、法规名规范化 ----------

# 官方名称含引号的文件 —— 模型常漏引号，属引用不规范
QUOTED_TITLES = {
    "健康中国2030规划纲要": '“健康中国2030”规划纲要',
    "健康中国2030": '“健康中国2030”规划纲要',
    "十四五规划和2035年远景目标纲要":
        '“十四五”规划和2035年远景目标纲要',
    "十四五规划纲要": '“十四五”规划纲要',
    "一带一路倡议": '“一带一路”倡议',
    "互联网+政务服务": '“互联网+政务服务”',
    "放管服改革": '“放管服”改革',
    "十三五规划纲要": '“十三五”规划纲要',
}

def fix_regulation_titles(text):
    """书名号内的法规名补齐官方引号

    ⚠ 评审点名：《健康中国2030规划纲要》正确写法是《“健康中国2030”规划纲要》。
    """
    def _rep(m):
        name = m.group(1)
        key = re.sub(r'[\s\u201c\u201d"]', '', name)
        if key in QUOTED_TITLES and '\u201c' not in name:
            return "《" + QUOTED_TITLES[key] + "》"
        return m.group(0)
    return re.sub(r'《([^》]{4,40})》', _rep, text)


# ---------- 九、对话残留检测 ----------

DIALOG_PATTERNS = [
    r'[^。；\n]{0,30}(?:围绕|按照|根据|依据)(?:您|你)(?:所)?(?:指出|提到|要求|说)的[^。；\n]{0,40}[。；]?',
    r'[^。；\n]{0,20}(?:您|你)(?:提供|给出|发来)的(?:材料|资料|要求|指示)[^。；\n]{0,30}[。；]?',
    r'[^。；\n]{0,20}(?:如您所(?:说|述|示)|正如(?:您|你)(?:所)?(?:说|提到))[^。；\n]{0,30}[。；]?',
    r'[^。；\n]{0,20}(?:希望|如果)(?:您|你)(?:能|需要|还需)[^。；\n]{0,40}[。；]?',
]

def strip_dialog_residue(text):
    """删除对模型说话人的称呼残留 —— 公文中出现「您指出的」是明显穿帮

    ⚠ 评审点名 gongwen_446：「我围绕您指出的五个方面」，属对话残留。
    """
    t = text
    for p in DIALOG_PATTERNS:
        t = re.sub(p, '', t)
    t = re.sub(r'[ \t]{2,}', ' ', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t



# ---------- 十、行文主体一致性 ----------

# 同级但互斥的自称 —— 一篇公文只能有一个发文主体
SELF_REFS = [
    ("镇", r'我镇|全镇|本镇'),
    ("乡", r'我乡|全乡|本乡'),
    ("街道", r'我街道|全街道|本街道'),
    ("区", r'我区|全区|本区'),
    ("县", r'我县|全县|本县'),
    ("市", r'我市|全市|本市'),
    ("校", r'我校|全校|本校'),
    ("院", r'我院|全院|本院'),
    ("行", r'我行|全行|本行'),
    ("公司", r'我公司|本公司'),
    ("集团", r'我集团|本集团'),
]

def detect_subject_conflict(text, instruction=""):
    """检出行文主体混乱 —— 同一篇里既称「我镇」又称「我区」

    ⚠ 评审点名：gongwen_438 通篇自称「我镇」但标题是「XX街道」；
      gongwen_313「X乡/全镇/我区」三重混乱。这是主体口径失真，非格式问题。
    """
    hits = {}
    for name, pat in SELF_REFS:
        c = len(re.findall(pat, text))
        if c:
            hits[name] = c
    if len(hits) < 2:
        return None
    # 指令里点明的层级优先 —— 注意占位符写法「X乡」「XX街道」，
    # 前缀可能是拉丁字母而非汉字，故前缀放宽为「中文或X」
    for name, _ in SELF_REFS:
        if name in hits and re.search(
                r'(?:[\u4e00-\u9fa5]|[XxＸ×]{1,3})' + name + r'(?![\u4e00-\u9fa5])',
                instruction):
            return (name, hits)
    return (max(hits, key=hits.get), hits)

def fix_subject_conflict(text, instruction=""):
    """⚠ 不做自动修复 —— 主体判定需要语义理解，规则会改错。

    实测两次误判：
      - gongwen_313 指令「X乡创建卫生乡镇」，「乡镇」一词里含「镇」，
        规则误判主体为「镇」，实际应为「乡」；
      - gongwen_402 指令「XX镇党委党校揭牌致辞」，主体是党校不是镇，
        规则按词频选了「校」纯属巧合。
    检测出的冲突交给人工或模型处理，此处只报告不改写。
    """
    return text, detect_subject_conflict(text, instruction)


# ---------- 二、元评论检测（43%）----------

META_PATTERNS = [
    r'[（(][^（()）]{0,80}?(?:注[：:]|建议确认|请核实|此处应为|可能存在笔误|'
    r'仅供参考|请根据实际|需结合.{0,10}实际|具体实施需|建议在正式.{0,10}补充|'
    r'改写说明|修改说明|以上为?(?:改写|修改)|不构成正式.{0,10}文件|'
    r'建议.{0,6}(?:律师|专业人士).{0,6}审)[^（()）]{0,80}?[）)]',
    r'^[　\s]*(?:改写说明|修改说明|生成说明)[：:][^\n]*$',
    r'[^。；\n]{0,40}(?:如果您需要|请告诉我|我将为您|以下是您提供的)[^。；\n]{0,60}[。；]?',
    r'[^。；\n]{0,30}(?:愿这些|希望以上)[^。；\n]{0,40}(?:发挥|有所帮助)[^。；\n]{0,20}[。；]?',
]

def strip_meta(text):
    t = text
    for p in META_PATTERNS:
        t = re.sub(p, '', t, flags=re.M)
    t = re.sub(r'\n{3,}', '\n\n', t)
    t = re.sub(r'[ \t]{2,}', ' ', t)
    return t.strip()

# ---------- 三、综合校验 ----------

def validate(text, instruction="", material=""):
    """返回 (问题清单, 自动修复后的文本)"""
    t = strip_meta(text)
    fab = detect_fabrication(t, instruction, material)
    t, remaining = auto_fix_fabrication(t, fab)
    # 修完再查一遍，确认收敛
    fab2 = detect_fabrication(t, instruction, material)
    return fab2, t

# ---------- 四、句子级定向重写 ----------

def locate_sentence(text, fragment):
    """定位含问题片段的整句"""
    for m in re.finditer(r'[^。；！？\n]*[。；！？]?', text):
        sent = m.group(0)
        if fragment in sent and len(sent.strip()) > 4:
            return sent
    return None

def build_rewrite_task(text, issues, instruction):
    """为每个需模型处理的问题生成「只改这一句」的任务"""
    tasks = []
    for typ, seg, sug in issues:
        sent = locate_sentence(text, seg)
        if not sent:
            continue
        tasks.append({
            "sentence": sent.strip(),
            "problem": f"{typ}：「{seg}」—— {sug}",
        })
    return tasks

def apply_sentence_fixes(text, fixes):
    """用改写结果替换原句"""
    out = text
    for old, new in fixes:
        if old and new and old in out:
            out = out.replace(old, new, 1)
    return out

def repair_with_model(gen, text, instruction, material=""):
    """完整闭环：校验 → 自动修 → 句子级定向重写 → 复验

    ⚠ 与失败的整篇重写不同：只让模型改有问题的单句，
      其余内容原样保留，避免重写引入新问题。
    """
    issues, t = validate(text, instruction, material)
    if not issues:
        return t, []
    tasks = build_rewrite_task(t, issues, instruction)
    fixes = []
    for tk in tasks[:6]:      # 上限 6 句，避免过度改动
        p = (f"下面这句公文存在问题，请只改写这一句，保持原意与长度相近，"
             f"直接输出改写后的句子，不要解释：\n\n"
             f"原句：{tk['sentence']}\n"
             f"问题：{tk['problem']}\n")
        new = gen([{"role": "user", "content": p}], 220).strip()
        new = re.sub(r'^(改写后的?句子?|修改后|答[：:])\s*[：:]?\s*', '', new)
        new = new.split("\n")[0].strip()
        if new and 6 <= len(new) <= len(tk["sentence"]) * 2.2:
            fixes.append((tk["sentence"], new))
    t2 = apply_sentence_fixes(t, fixes)
    issues2, t2 = validate(t2, instruction, material)
    return t2, issues2

if __name__ == "__main__":
    demo = ('为深化放管事改革，依据《新时代宗教工作条例》，党风廉政研究会要求'
            '清理垃圾Containers。根据您提供的材料显示，需推进工作。'
            '（注：本文仅供参考，请根据实际情况补充。）')
    iss, fixed = validate(demo, "请起草通知", "")
    print("修复后：", fixed)
    print("剩余问题：", iss)

def fix_invented_terms(text, instruction="", material=""):
    """自造提法的保守修复：去掉引号，降格为普通表述

    ⚠ 无法自动补释义（那要模型重写），但去掉引号能消解「这是一个专有提法」
      的错误暗示 —— 「做到"三个带头"」→「做到三个带头」。
      「六选三」这类无法降格的（去引号后仍不成词），整个短语连同其修饰的
      名词一并删除。
    """
    issues = detect_invented_terms(text, instruction, material)
    t = text
    for typ, q, sug in issues:
        # 去引号后仍不像正常词组（纯数字缩略语如「六选三」）→ 整体删除
        if re.match(r'^[\u4e00-\u9fa5]{1,2}[选取择进]{1}[\u4e00-\u9fa5]{1,2}$', q) or len(q) <= 3:
            t = re.sub(r'[\u201c"「]' + re.escape(q) + r'[\u201d"」]\s*等?\s*', '', t)
        else:
            t = re.sub(r'[\u201c"「](' + re.escape(q) + r')[\u201d"」]', r'\1', t)
    return t, issues
