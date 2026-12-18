#!/usr/bin/env python3
# pdf-pages-md.py — 用 PDF 文本层生成逐页 md（没有多模态模型时的替代转录）
#
# 用法: "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 pdf-pages-md.py --dir raw/_inbox/<书名> [--force]
#
# 为什么存在：pdf-prep.py 的 text/ 是「整章一段流水」，公式碎片与正文混在一起；
# 本脚本按页切分、保留 -layout 缩进、把公式碎片收进代码块，公式里的结构符号
# （分数线、大括号，被 PDF 字体映射成 〓）原样保留并在页首标注对应页图。
#
# 产物: pages/chNN/p-XXX.md（与页图同名同目录），供 pdf-merge.py 合成章节。

import argparse
import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8')

# 公式里常见的非汉字字符；用来判断一行是正文还是公式碎片
MATH_CHARS = set('=+-−–×÷·*/^_∂∇∫∬∮∑∏√∞±≤≥≠≈→←⇒⇔|[](){}⟨⟩%')
STRUCT = '\u3013'          # 〓：文本层里结构符号丢失后的占位
CJK = re.compile(r'[\u4e00-\u9fff]')


def pdf_page_lines(pdf, page):
    out = subprocess.run(
        ['pdftotext', '-enc', 'UTF-8', '-layout', '-f', str(page), '-l', str(page), pdf, '-'],
        capture_output=True, text=True, encoding='utf-8')
    if out.returncode != 0:
        return []
    return out.stdout.split('\f')[0].split('\n')


def core(line):
    return line.strip().replace('\u3000', ' ').strip()


def norm(s):
    """折叠连续空格：-layout 模式下页眉的对齐填充长度每页都不同，必须归一化才能比对。"""
    return re.sub(r'\s+', ' ', s).strip()


def is_noise(s):
    if not s:
        return True
    if re.fullmatch(r'[\s.·\-—]*\d{1,4}[\s.·\-—]*', s):
        return True
    if re.fullmatch(r'[\s.·\-—]*[Ⅰ-Ⅻⅰ-ⅵ]+[\s.·\-—]*', s):
        return True
    if re.fullmatch(r'第\s*[Ⅰ-Ⅻⅰ-ⅵ\d一二三四五六七八九十]+\s*[章部]\s*', s):
        return True
    return False


def running_of(pages):
    """按章取样识别页眉页脚：只看每页首尾 2 行，避免误伤正文。"""
    hits, seen = {}, 0
    for lines in pages:
        if not lines:
            continue
        seen += 1
        cand = lines[:2] + lines[-2:]
        for s in cand:
            if 2 <= len(s) <= 40:
                hits[s] = hits.get(s, 0) + 1
    thr = max(2, seen // 3)
    return {s for s, n in hits.items() if n >= thr}


def kind_of(s):
    s = norm(s)
    if re.match(r'^[图表][ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ\d]', s):
        return 'prose'
    cjk = len(CJK.findall(s))
    math = sum(1 for c in s if c in MATH_CHARS or c == STRUCT)
    # 3 个以上汉字就是成句正文，哪怕里面夹了公式符号
    if cjk >= 3:
        return 'prose'
    # 以中文句末标点结尾的一定是正文（「需要。」「由此，」这类被 -layout 切断的句子）
    if s[-1] in '。，、：；':
        return 'prose'
    # 不含任何公式符号的短中文行（「故」「那么」「通量」）也是正文
    if cjk >= 1 and math == 0:
        return 'prose'
    return 'math'


def build_page_md(page, lines, img, raw_lines):
    """正文行原样输出；连续公式碎片合成一个代码块，保住 -layout 的对齐。"""
    out, block = [], []

    def flush():
        if not block:
            return
        # 孤立的一两个符号（∫、C、N）是上/下标位置残留，单独成块只会打断正文
        if all(len(norm(b)) <= 2 and '=' not in b for b in block):
            block.clear()
            return
        while out and out[-1] == '':
            out.pop()
        if out:
            out.append('')
        out.append('```text')
        out.extend(block)
        out.append('```')
        out.append('')
        block.clear()

    for line in lines:
        s = core(line)
        if not s:
            flush()
            if out and out[-1] != '':
                out.append('')
            continue
        if kind_of(s) == 'math':
            block.append(line.rstrip())
        else:
            flush()
            out.append(s)
    flush()
    while out and out[-1] == '':
        out.pop()

    gaps = sum(l.count(STRUCT) for l in raw_lines)
    note = f'<!-- p-{page:03d}'
    if gaps:
        note += f' · 公式结构符号缺失 {gaps} 处，对照 {img}'
    note += ' -->'
    return note + '\n\n' + '\n'.join(out) if out else note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()

    root = os.path.abspath(a.dir)
    mf = json.load(open(os.path.join(root, 'manifest.json'), encoding='utf-8'))
    pdf = mf.get('pdf_abs') or mf['pdf']
    if not os.path.isabs(pdf):
        pdf = os.path.join(root, pdf)
    if not os.path.exists(pdf):
        print(f'[失败] 找不到 PDF：{pdf}')
        sys.exit(2)

    print(f'《{mf["book"]}》 文本层逐页稿')
    total = 0
    for ch in mf['chapters']:
        no, s, e = ch['no'], ch['start'], ch['end']
        # 原始行保留 -layout 对齐（公式块要用），归一化行只用于比对页眉
        pages = [[l.rstrip() for l in pdf_page_lines(pdf, i)] for i in range(s, e + 1)]
        run = running_of([[norm(l) for l in p] for p in pages])
        pdir = os.path.join(root, 'pages', f'ch{no:02d}')
        os.makedirs(pdir, exist_ok=True)
        written = 0
        for idx, page in enumerate(range(s, e + 1)):
            raw = pages[idx]
            lines = [l for l in raw if norm(l) and norm(l) not in run and not is_noise(norm(l))]
            # 章名页眉常被拆成「第Ⅰ章」+ 章名两行，按章补进噪声集合
            lines = [l for l in lines if not (ch['name'] and norm(l) == ch['name'] and len(lines) > 3)]
            p = os.path.join(pdir, f'p-{page:03d}.md')
            if os.path.exists(p) and not a.force:
                continue
            img = f'pages/ch{no:02d}/p-{page:03d}.png'
            open(p, 'w', encoding='utf-8').write(build_page_md(page, lines, img, raw) + '\n')
            written += 1
            total += 1
        print(f'  第{no:02d}章 p{s}–{e}  写入 {written} 页')
    print(f'\n共写入 {total} 页 → pages/chNN/p-XXX.md')
    print('下一步："D:\\0_Code\\Iris Series\\.venv\\Scripts\\python.exe" -X utf8 .pi/skills/build-wiki/scripts/pdf-merge.py --dir '
          f'{os.path.relpath(root)} --label 文本层')


if __name__ == '__main__':
    main()