#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把伴读章节重排为逐节详解八段结构。

支持两种输入结构:
  · §结构（对话产物）: ## §N 标题 / ### N. 小节 / ### 发散性思考与提问 / ## 问题N
  · plain 结构（pdf-sections.py 产物）: ## N.M 标题 / ### N.M.K 小节

用法:
    python restructure-sections.py <章节md> <数据py> [--dry]
    python restructure-sections.py <章节md> --auto [--dry]
    python restructure-sections.py <章节md> --plain --book <书名> [--pdf <pdf>] [--out <目录>]
"""

import argparse
import datetime
import importlib.util
import re
import sys
from pathlib import Path

SEC_RE = re.compile(r"^## (?:(附录[IVX]+)\s*)?§(\d+)\s+(.+?)\s*$")
SUB_RE = re.compile(r"^### (\d+)\.\s+(.+?)\s*$")
Q_RE = re.compile(r"^## 问题(\d+)[：:]\s*(.+?)\s*$")
PART_RE = re.compile(r"^### (背景|详细解释|结论)\s*$")
NEXT_RE = re.compile(r"^\*\*下一节预告\*\*")
ITEM_RE = re.compile(r"^(\d+)\.\s+\*\*(.+?)\*\*\s*$")
DISP_TITLE = "发散性思考与提问"

PLAIN_SEC = re.compile(r"^## ([A-Z]|\d+)\.(\d+)\s+(.+?)\s*$")
PLAIN_SUB = re.compile(r"^### ([A-Z]|\d+)\.(\d+)\.(\d+)\s+(.+?)\s*$")
PLAIN_CH = re.compile(r"^# (第\d+章|附录[A-Z])\s+(.+?)\s*$")
TOC_CH = re.compile(r"^第\s*(\d+)\s*章")
TOC_APP = re.compile(r"^附录\s*([A-Z])")
DROP_SEC_WORDS = ["习题", "练习", "代码", "程序"]

COND_WORDS = ["若", "当", "如果", "前提", "条件", "必须", "只要", "仅当", "假设"]
PROOF_WORDS = ["证明", "因为", "所以", "从而", "推出", "得到", "于是"]

CS_STRONG = ["机器学习", "深度学习", "神经网络", "计算机", "编程", "数据库", "数据集",
             "停机问题", "信息论", "哈希表", "数据结构", "算法导论", "大数据", "模型训练",
             "梯度下降", "Python", "代码实现", "经济学", "信号处理", "损失函数", "算法分析"]

DROP_TITLE_WORDS = ["机器学习", "深度学习", "神经网络", "计算机", "编程", "数据库", "数据集",
                    "经济学", "信息论", "哈希表", "数据结构", "代码", "数值分析", "算法分析"]

NOISE = re.compile(r"以上是对.{0,8}个问题的详细解答|至此，我们完成了对高木贞治|等你说|^以上是本节")

EASY_WORDS = ["注意", "要点", "必须", "不能", "切记", "关键", "容易", "不可", "别忘", "务必",
              "陷阱", "误区", "只有", "只需", "才", "不等于", "而不是", "唯一"]


def load_data(path):
    spec = importlib.util.spec_from_file_location("chapter_data", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DATA


def strip_blank(lines):
    out = list(lines)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def split_head(text):
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    fm = []
    if lines and lines[0].strip() == "---":
        fm.append(lines[0])
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            fm.append(lines[i])
            i += 1
        if i < len(lines):
            fm.append(lines[i])
            i += 1
    head = []
    while i < len(lines) and not SEC_RE.match(lines[i]):
        head.append(lines[i])
        i += 1
    kept = [l for l in head if not l.lstrip().startswith("# ")]
    return "\n".join(fm), "\n".join(strip_blank(kept)), lines[i:]


def parse_disp(raw):
    items = []
    for line in raw:
        if NEXT_RE.match(line):
            break
        m = ITEM_RE.match(line)
        if m:
            items.append({"no": int(m.group(1)), "title": m.group(2), "desc": []})
            continue
        if items and line.strip():
            items[-1]["desc"].append(line.strip())
    for it in items:
        it["desc"] = " ".join(it["desc"])
    return items


def parse_sections(lines):
    sections = []
    cur = None
    state = None
    for line in lines:
        m = SEC_RE.match(line)
        if m:
            cur = {"no": int(m.group(2)), "appendix": m.group(1) or "",
                   "title": m.group(3), "subs": [], "qs": [], "disp": [], "lead": []}
            sections.append(cur)
            state = None
            continue
        if cur is None:
            continue
        m = SUB_RE.match(line)
        if m:
            if m.group(2).startswith(DISP_TITLE):
                state = "disp"
            else:
                cur["subs"].append({"no": int(m.group(1)), "title": m.group(2), "body": []})
                state = "sub"
            continue
        m = Q_RE.match(line)
        if m:
            cur["qs"].append({"no": int(m.group(1)), "title": m.group(2), "parts": []})
            state = "q"
            continue
        m = PART_RE.match(line)
        if m and state == "q":
            cur["qs"][-1]["parts"].append({"label": m.group(1), "body": []})
            continue
        if state == "disp":
            cur["disp"].append(line)
        elif state == "sub":
            cur["subs"][-1]["body"].append(line)
        elif state is None and line.strip():
            cur["lead"].append(line)
        elif state == "q" and cur["qs"] and cur["qs"][-1]["parts"]:
            cur["qs"][-1]["parts"][-1]["body"].append(line)
    for sec in sections:
        sec["disp"] = parse_disp(sec["disp"])
    return sections


def parse_plain(text):
    """解析 pdf-sections.py 产物：## N.M 标题 / ### N.M.K 小节。"""
    lines = text.replace("\r\n", "\n").split("\n")
    label, name = "", ""
    for line in lines:
        m = PLAIN_CH.match(line)
        if m:
            label, name = m.group(1), m.group(2).strip()
            break
    sections, cur, sub = [], None, None
    for line in lines:
        m = PLAIN_SEC.match(line)
        if m:
            cur = {"no": int(m.group(2)), "full": m.group(1) + "." + m.group(2),
                   "title": m.group(3).strip(), "lead": [], "subs": []}
            sections.append(cur)
            sub = None
            continue
        m = PLAIN_SUB.match(line)
        if m and cur is not None:
            sub = {"no": int(m.group(3)), "title": m.group(4).strip(), "body": []}
            cur["subs"].append(sub)
            continue
        if sub is not None:
            sub["body"].append(line)
        elif cur is not None:
            cur["lead"].append(line)

    keep = []
    for sec in sections:
        if any(w in sec["title"] for w in DROP_SEC_WORDS):
            continue
        sec["subs"] = [s for s in sec["subs"]
                       if not any(w in s["title"] for w in DROP_SEC_WORDS)]
        if not sec["subs"]:
            body = strip_blank(sec["lead"])
            if len("\n".join(body)) < 40:
                continue
            sec["subs"] = [{"no": 1, "title": sec["title"], "body": sec["lead"], "flat": True}]
            sec["lead"] = []
        keep.append(sec)
    return keep, label, name


def drop_title(title):
    return any(w in title for w in DROP_TITLE_WORDS)


def clean(lines):
    out = []
    for line in lines:
        if any(w in line for w in CS_STRONG):
            continue
        if NOISE.search(line.strip()):
            continue
        out.append(line)
    return out


def auto_easy(sec):
    out = []
    for sub in sec["subs"]:
        for line in sub["body"]:
            s = line.strip()
            if not s or s.startswith((">", "$$", "|", "**（", "#")):
                continue
            for piece in re.split(r"[。；]", s):
                piece = re.sub(r"^\s*[-*]+", "", piece).strip().replace("**", "")
                if not (12 <= len(piece) <= 90):
                    continue
                if not any(w in piece for w in EASY_WORDS):
                    continue
                if any(piece in o for o in out):
                    continue
                out.append(piece + "。")
                if len(out) >= 5:
                    break
            if len(out) >= 5:
                break
        if len(out) >= 5:
            break
    if not out:
        for sub in sec["subs"]:
            bl = [l.strip()[1:].strip().rstrip("；;。") for l in sub["body"]
                  if l.strip().startswith("- ")]
            bl = [b for b in bl if 6 <= len(b) <= 70 and "$$" not in b]
            if bl:
                out.append("「" + sub["title"].strip() + "」：" + bl[0] + "。")
            if len(out) >= 3:
                break
    if not out:
        t = sec["subs"][0]["title"].strip() if sec["subs"] else "本节内容"
        out.append("「" + t + "」的定义前提与适用范围容易和相邻情形混淆，务必逐条核对。")
    return out


def short_answer(body_lines):
    out = []
    for ln in body_lines:
        s = ln.strip()
        if not s:
            if out:
                break
            continue
        if s.startswith(("$$", ">", "|", "-", "*", "#", "**（")):
            break
        out.append(s)
        if len("".join(out)) >= 120:
            break
    ans = " ".join(out)
    if len(ans) < 20:
        ans = "\n".join(strip_blank(body_lines))
    return ans


def auto_recall(sec):
    rec, ans = [], []
    for sub in sec["subs"]:
        t = sub["title"].strip()
        body = strip_blank(clean(sub["body"]))
        if len("\n".join(body)) < 30:
            continue
        rec.append("「" + t + "」的核心内容与要点是什么？")
        ans.append((t, short_answer(body)))
        if len(rec) >= 6:
            break
    if not rec and sec["subs"]:
        t = sec["subs"][0]["title"].strip()
        rec.append("「" + t + "」的核心内容与要点是什么？")
        body0 = strip_blank(clean(sec["subs"][0]["body"]))
        ans.append((t, "\n".join(body0)))
    return rec, ans


def pick_para(body, words, lo=60, hi=240):
    out = []
    for line in body:
        s = line.strip()
        if not s or s.startswith(("$$", ">", "|", "#", "**（")):
            continue
        if len(s) < 25:
            continue
        if any(w in s for w in words):
            out.append(s)
            if len("".join(out)) >= lo:
                break
    if not out:
        for line in body:
            s = line.strip()
            if len(s) >= 25 and not s.startswith(("$$", ">", "|", "#")):
                out.append(s)
                if len("".join(out)) >= lo:
                    break
    txt = " ".join(out)
    if len(txt) > hi:
        txt = txt[:hi].rstrip() + "……"
    return txt


def auto_diverge(sec):
    subs = [s for s in sec["subs"] if not s.get("flat")] or sec["subs"]
    items = []
    for i, sub in enumerate(subs):
        t = sub["title"].strip()
        body = strip_blank(clean(sub["body"]))
        if len("\n".join(body)) < 40:
            continue
        items.append({
            "key": t,
            "q": "「" + t + "」的结论依赖哪些前提？把其中一个条件放宽后，结论会怎样？",
            "ans": "本节正文对「" + t + "」成立条件的交代是：" + pick_para(body, COND_WORDS),
        })
        items.append({
            "key": t + "（推理链条）",
            "q": "「" + t + "」的关键一步是怎么推出来的？换一种思路能否得到同一结论？",
            "ans": "本节正文的推理链条是：" + pick_para(body, PROOF_WORDS),
        })
        if i + 1 < len(subs):
            nxt = subs[i + 1]["title"].strip()
            items.append({
                "key": t + " 与 " + nxt,
                "q": "「" + t + "」与下一小节「" + nxt + "」是并列还是递进？两者的结论能否互推？",
                "ans": "先看「" + t + "」：" + pick_para(body, COND_WORDS)
                       + " 再看「" + nxt + "」如何在它之上继续推进。",
            })
        if len(items) >= 5:
            break
    if not items:
        t = sec["title"].strip()
        items.append({
            "key": t,
            "q": "本节「" + t + "」的核心结论与适用范围是什么？",
            "ans": pick_para(strip_blank(clean(sec["lead"])), COND_WORDS)
                   or "本节正文较短，结论见上文逐段详解。",
        })
    return items[:5]


def build_auto(sections, ch, chapter_title, plain=False):
    data = {"chapter": ch, "chapter_title": chapter_title, "sections": {}}
    for i, sec in enumerate(sections):
        rec, ans = auto_recall(sec)
        if i + 1 < len(sections):
            nx = sections[i + 1]
            no = nx.get("full") or str(nx["no"])
            nxt = "§" + no + " " + nx["title"] + "。按同一范式继续逐段精读。"
        else:
            nxt = "本节到此结束；后续内容见《伴读》目录页。"
        lead = "\n".join(strip_blank(clean(sec["lead"])))
        if not lead:
            titles = [s["title"].strip() for s in sec["subs"] if not s.get("flat")]
            if not titles:
                titles = [sec["title"].strip()]
            lead = "> 本节依次讨论：" + "、".join(titles) + "。下面按小节逐段精读，新概念当场展开。"
        entry = {
            "intro": lead,
            "easy": auto_easy(sec),
            "recall": rec,
            "recall_ans": ans,
            "next": nxt,
            "drop": [q["no"] for q in sec.get("qs", []) if drop_title(q["title"])],
        }
        if plain:
            entry["div"] = auto_diverge(sec)
        data["sections"][sec["no"]] = entry
    return data


def chapter_meta(fm):
    text = fm if isinstance(fm, str) else "\n".join(fm)
    title = ""
    for line in text.split("\n"):
        if line.startswith("title:"):
            title = line.split(":", 1)[1].strip().strip('"')
            break
    parts = title.split("·")
    name = parts[-1].strip() if len(parts) > 1 else title.strip()
    m = re.match(r"第(\d+)章\s*(.*)", name)
    if m:
        return int(m.group(1)), "第" + ("%02d" % int(m.group(1))) + "章 " + m.group(2)
    m = re.match(r"附录([IVX]+)\s*(.*)", name)
    if m:
        return m.group(1), "附录" + m.group(1) + " " + m.group(2)
    return 1, name


def sec_prefix(sec, ch):
    if sec.get("full"):
        return sec["full"]
    ap = sec.get("appendix", "").replace("附录", "")
    return (ap + "." if ap else str(ch) + ".") + str(sec["no"])


def emit(sec, d, ch, chapter_title):
    L = []
    pre = sec_prefix(sec, ch)
    L.append("# " + chapter_title + " · " + pre + " " + sec["title"])
    L.append("")
    if d.get("intro"):
        L.append(d["intro"].strip())
        L.append("")
    for sub in sec["subs"]:
        if sub.get("flat"):
            L.extend(strip_blank(clean(sub["body"])))
            L.append("")
            continue
        L.append("## " + pre + "." + str(sub["no"]) + " " + sub["title"])
        L.append("")
        L.extend(strip_blank(clean(sub["body"])))
        L.append("")
    L.append("## 本节易错点总结")
    L.append("")
    for i, item in enumerate(d["easy"], 1):
        L.append(str(i) + ". " + item)
    L.append("")
    L.append("## 主动回忆问题")
    L.append("")
    for i, item in enumerate(d["recall"], 1):
        L.append(str(i) + ". " + item)
    L.append("")

    drop = set(d.get("drop", []))
    L.append("## 发散性提问")
    L.append("")
    if d.get("div") is not None:
        divs = d["div"]
        for i, it in enumerate(divs, 1):
            L.append(str(i) + ". " + it["q"])
    else:
        for it in sec["disp"]:
            if any(w in it["title"] + " " + it["desc"] for w in CS_STRONG):
                drop.add(it["no"])
        kept = [it for it in sec["disp"] if it["no"] not in drop and not drop_title(it["title"])]
        for i, it in enumerate(kept, 1):
            if it["title"].rstrip().endswith("？") or not it["desc"]:
                body = it["title"]
            else:
                body = it["title"] + "：" + it["desc"]
            L.append(str(i) + ". " + body)
    L.append("")
    L.append("**下一节预告：**")
    L.append(d["next"].strip())
    L.append("等你说“下一节”，我就继续推进。")
    L.append("")
    L.append("---")
    L.append("")
    L.append("下面把上一节末尾的**主动回忆问题**和**发散性提问**逐一详解。")
    L.append("")
    L.append("# 一、主动回忆问题详解")
    L.append("")
    for i, pair in enumerate(d["recall_ans"], 1):
        L.append("## " + str(i) + ". " + pair[0])
        L.append("")
        L.append(pair[1].strip())
        L.append("")
    L.append("# 二、发散性提问详解")
    L.append("")
    if d.get("div") is not None:
        for k, it in enumerate(d["div"], 1):
            L.append("## " + str(k) + ". " + it["key"])
            L.append("")
            L.append(it["ans"].strip())
            L.append("")
    else:
        qs = [q for q in sec["qs"] if q["no"] not in drop and not drop_title(q["title"])]
        k = 0
        for q in qs:
            k += 1
            L.append("## " + str(k) + ". " + q["title"])
            L.append("")
            for part in q["parts"]:
                body = strip_blank(clean(part["body"]))
                if not body:
                    continue
                L.append("**" + part["label"] + "**")
                L.append("")
                L.extend(body)
                L.append("")
        if k == 0:
            L.append("（本节无保留的发散性问题。）")
            L.append("")
    return "\n".join(L)


def safe(name):
    return re.sub(r'[\\/:*?"<>|\[\]\s]+', "-", name).strip("-")


def pages_of(pdf, label):
    try:
        import pymupdf
        doc = pymupdf.open(pdf)
        toc = doc.get_toc()
        total = doc.page_count
        doc.close()
    except Exception:
        return ""
    m = re.match(r"第(\d+)章", label)
    a = re.match(r"附录([A-Z])", label)
    hits = []
    for i, (l, t, p) in enumerate(toc):
        tt = t.strip()
        mm = TOC_CH.match(tt)
        aa = TOC_APP.match(tt)
        if m and mm and int(mm.group(1)) == int(m.group(1)):
            hits.append((i, p))
        if a and aa and aa.group(1) == a.group(1):
            hits.append((i, p))
    if not hits:
        return ""
    i, start = hits[0]
    end = total
    for l, t, p in toc[i + 1:]:
        tt = t.strip()
        if TOC_CH.match(tt) or TOC_APP.match(tt):
            end = p - 1
            break
    return str(start) + "-" + str(end)


def front_matter(book, chapter_title, pages, source):
    today = datetime.date.today().isoformat()
    L = ["---", 'title: "' + book + " · " + chapter_title + '"', "tags: [数学, 读书笔记]",
         'created: "' + today + '"', "type: literature"]
    if pages:
        L.append('pages: "' + pages + '"')
    if source:
        L.append('source: "' + source + '"')
    L.append('summary: "' + book + " " + chapter_title
             + " 逐节伴读（逐段详解 + 易错点 + 主动回忆 + 发散提问 + 详解）。" + '"')
    L.append("---")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("md")
    ap.add_argument("data", nargs="?")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--plain", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--book", default=None)
    ap.add_argument("--name", default=None)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--source", default=None)
    args = ap.parse_args()

    md_path = Path(args.md)
    text = md_path.read_text(encoding="utf-8")

    if args.plain:
        sections, label, name = parse_plain(text)
        if not sections:
            print("!! plain 模式未解析到任何节，检查 PLAIN_SEC", file=sys.stderr)
            sys.exit(1)
        book = args.book or name
        name = args.name or name
        chapter_title = label + " " + name
        d = build_auto(sections, label, chapter_title, plain=True)
        pages = pages_of(args.pdf, label) if args.pdf else ""
        fm = front_matter(book, chapter_title, pages, args.source or "")
        out = [fm, ""]
        for sec in sections:
            ds = d["sections"].get(sec["no"])
            if not ds:
                continue
            out.append(emit(sec, ds, label, chapter_title))
            out.append("")
        result = re.sub(r"\n{4,}", "\n\n\n", "\n".join(out)).rstrip() + "\n"
        if args.dry:
            print(result)
            return
        if args.out:
            dst = Path(args.out) / (book + "-" + label + "-" + safe(name) + ".md")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(result, encoding="utf-8")
            print("written " + str(dst) + " (" + str(len(result)) + " chars) 节=" + str(len(sections)))
        else:
            md_path.write_text(result, encoding="utf-8")
            print("written " + str(md_path) + " (" + str(len(result)) + " chars) 节=" + str(len(sections)))
        return

    fm, head, body_lines = split_head(text)
    sections = parse_sections(body_lines)
    if args.auto:
        ch, chapter_title = chapter_meta(fm)
        d = build_auto(sections, ch, chapter_title)
    else:
        d = load_data(args.data)
        ch = d.get("chapter", 1)

    missing = [s["no"] for s in sections if s["no"] not in d["sections"]]
    if missing:
        print("!! 缺少数据: " + str(missing), file=sys.stderr)
    if not sections:
        print("!! 未解析到任何 §节，检查 SEC_RE", file=sys.stderr)

    out = [fm, "", head, ""]
    for sec in sections:
        ds = d["sections"].get(sec["no"])
        if not ds:
            continue
        drop = set(ds.get("drop", []))
        kept = [it for it in sec["disp"] if it["no"] not in drop and not drop_title(it["title"])]
        qs = [q for q in sec["qs"] if q["no"] not in drop and not drop_title(q["title"])]
        if len(kept) != len(qs):
            print("!! §" + str(sec["no"]) + " 提问数(" + str(len(kept)) + ") != 详解数(" + str(len(qs)) + ")",
                  file=sys.stderr)
        if len(ds["recall"]) != len(ds["recall_ans"]):
            print("!! §" + str(sec["no"]) + " 回忆题数(" + str(len(ds["recall"])) + ") != 答案数(" + str(len(ds["recall_ans"])) + ")",
                  file=sys.stderr)
        out.append(emit(sec, ds, ch, d["chapter_title"]))
        out.append("")
    result = "\n".join(out)
    result = re.sub(r"\n{4,}", "\n\n\n", result).rstrip() + "\n"

    if args.dry:
        print(result)
    else:
        md_path.write_text(result, encoding="utf-8")
        print("written " + str(md_path) + " (" + str(len(result)) + " chars)")
        print("sections=" + str(len(sections)))


if __name__ == "__main__":
    main()