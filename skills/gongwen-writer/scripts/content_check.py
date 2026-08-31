#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容维度检查器 —— 独立评审指出的、后处理层可以捕获的内容问题

评审在 6 文种盲评中指出的 G9v3-3B 内容缺陷：
  1. 身份错位：instruction 指定「县委书记致辞」，正文却自称「我代表主办方」
  2. 文体错位：要求本人总结（第一人称），却写成第三人称岗位综述
  3. 占位符密度过高：XX、（待定）满篇
  4. 无标题：总结类材料缺标题
  5. 内容空泛：全是「厚重而鲜活的历史记忆」这类无指向辞藻

其中 1/2/4 可机器检测并触发重生成，5 可量化预警。
本模块提供检测 + 重生成提示，构成「生成→检查→修正」闭环。
"""
import re, sys, json

# 从 instruction 抽取说话人身份
SPEAKER_PAT = [
    (r'(县委书记|市委书记|区委书记|党委书记|支部书记)', '书记'),
    (r'(县长|市长|区长|镇长|乡长)', '政府负责人'),
    (r'(组织部长|宣传部长|统战部长|部长)', '部长'),
    (r'(局长|主任|处长|科长)', '负责人'),
    (r'(第一书记|驻村干部)', '驻村第一书记'),
    (r'(校长|院长|董事长|总经理)', '单位负责人'),
]

def expected_speaker(instruction):
    for pat, name in SPEAKER_PAT:
        m = re.search(pat, instruction)
        if m:
            return m.group(1)
    return ""

def check_identity(text, instruction):
    """身份口吻是否匹配。返回 (是否有问题, 说明)"""
    spk = expected_speaker(instruction)
    if not spk:
        return False, ""
    head = text[:600]
    # 明显错位的自称
    wrong = re.search(r'我(谨)?代表(主办方|主办单位|组委会|承办方|全体员工)', head)
    if wrong:
        return True, f"instruction 指定「{spk}」发言，正文却自称「{wrong.group(0)}」"
    return False, ""

def check_person(text, instruction):
    """第一人称材料是否误写成第三人称综述"""
    if not re.search(r'(本人|我的|自己的|个人).{0,6}(总结|体会|发言|事迹)|'
                     r'(第一书记|干部|同志).{0,6}(本人|自述)', instruction):
        # 要求「XX本人的工作总结/感悟」时才检查
        if not re.search(r'(撰写|起草).{0,20}(本人|自己|我).{0,10}(总结|感悟|体会)', instruction):
            return False, ""
    first = len(re.findall(r'(?:^|[。；，\n])我[们]?[，、。的地是在把对与和]', text))
    third = len(re.findall(r'第一书记(通过|坚持|采取|在|以)', text))
    if third >= 3 and first <= 1:
        return True, "要求本人视角的材料，正文却通篇第三人称综述"
    return False, ""

def check_title(text, genre):
    """需要标题的文种是否有标题"""
    if genre in ("讲话", "发言", "主持词"):
        return False, ""   # 这类可无独立标题，直接「同志们：」开头
    first = text.strip().split("\n")[0].strip()
    if not first:
        return True, "无标题"
    # 标题特征：不含句号、长度适中、不是称呼语
    if "。" in first or len(first) > 60 or first.endswith(("：", ":")):
        return True, "缺少规范标题（首行是正文或称呼语）"
    return False, ""

def check_placeholder_density(text):
    """占位符密度"""
    n = len(re.findall(r'(?:XX+|[（(](?:待定|略|具体[^）)]{0,10})[）)]|＿＿+|\[[^\]]{1,20}\])', text))
    chars = len(re.sub(r'[\s　]', '', text))
    if chars and n / (chars / 1000) > 8:
        return True, f"占位符密度过高（{n} 处/{chars} 字）"
    return False, ""

def audit(text, instruction, genre=""):
    """综合检查，返回问题清单"""
    issues = []
    for fn in (lambda: check_identity(text, instruction),
               lambda: check_person(text, instruction),
               lambda: check_title(text, genre),
               lambda: check_placeholder_density(text)):
        bad, msg = fn()
        if bad:
            issues.append(msg)
    return issues

def build_fix_prompt(issues, instruction):
    """据问题生成重写提示"""
    if not issues:
        return ""
    return ("上一稿存在以下问题，请重写并修正（其余内容与结构保持不变）：\n"
            + "\n".join(f"{i+1}. {m}" for i, m in enumerate(issues)))

if __name__ == "__main__":
    import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from compare_format import load_src
    from gw_polish import polish, detect_genre
    src = load_src()
    d = json.load(open("/Users/lishanni/model/howto/eval/holdout50.json"))
    total, flagged = 0, 0
    for r in d:
        s = src.get(r["bench_id"], {})
        ins = s.get("basic_instruction", "") or ""
        p = polish(r["text_base"], ins, s.get("information", "") or "")
        iss = audit(p, ins, r["genre"])
        total += 1
        if iss:
            flagged += 1
            print(f"{r['bench_id']:20s} {r['genre']:6s} → {'; '.join(iss)}")
    print(f"\n{flagged}/{total} 篇检出内容问题")
