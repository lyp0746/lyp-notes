#!/usr/bin/env python3
# pdf-merge.py — 把逐页转录结果合成章节 md（pdf-prep.py 的下游）
#
# 用法:
#   "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 pdf-merge.py --dir raw/_inbox/<书名> [--prefix <前缀>] [--fill-text] [--force]
#
# 规则:
#   - 按文件名顺序拼接 pages/chNN/*.md；
#   - 某页没转录（缺 .md）时，--fill-text 会用 PDF 文本层补该页并标 〔文本层〕；
#   - 产物写到 text/<prefix>-第NN章-<章名>.md，带 pages 锚点与「转录覆盖率」统计。

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date

sys.stdout.reconfigure(encoding='utf-8')


def page_no(f):
    m = re.search(r'p-(\d+)', f)
    return int(m.group(1)) if m else 0


def text_layer(pdf, page):
    out = subprocess.run(['pdftotext', '-enc', 'UTF-8', '-f', str(page), '-l', str(page), pdf, '-'],
                         capture_output=True, text=True, encoding='utf-8')
    if out.returncode != 0:
        return ''
    lines = [l.strip() for l in out.stdout.split('\n') if l.strip()]
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--prefix', default=None)
    ap.add_argument('--fill-text', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--label', default=None,
                    help='转录来源标注（如 文本层 / 人工转录）；缺省按逐页 md 视为人工转录')
    ap.add_argument('--tags', default='数学, 读书笔记',
                    help='frontmatter 的 tags 行内容（如 "物理, 电动力学, 读书笔记"）')
    a = ap.parse_args()

    root = os.path.abspath(a.dir)
    mf = json.load(open(os.path.join(root, 'manifest.json'), encoding='utf-8'))
    prefix = a.prefix or mf['book']
    # manifest 里同时存了绝对路径与相对路径；绝对路径优先，避免 cwd 变化后找不到 PDF
    pdf = mf.get('pdf_abs') or ''
    if not pdf or not os.path.exists(pdf):
        cand = mf['pdf']
        pdf = cand if os.path.isabs(cand) else ''
        for base in (root, os.path.dirname(root)):
            if not pdf and os.path.exists(os.path.join(base, cand)):
                pdf = os.path.join(base, cand)
    have_pdf = bool(pdf) and os.path.exists(pdf)

    print(f'《{mf["book"]}》 {len(mf["chapters"])} 章')
    done = 0
    for ch in mf['chapters']:
        no = ch['no']
        pdir = os.path.join(root, 'pages', f'ch{no:02d}')
        pages_md = sorted([f for f in os.listdir(pdir) if f.endswith('.md')], key=page_no) \
            if os.path.isdir(pdir) else []
        total = ch['end'] - ch['start'] + 1

        body, missing = [], []
        for i in range(ch['start'], ch['end'] + 1):
            name = f'p-{i:03d}.md'
            cand = [f for f in pages_md if page_no(f) == i]
            if cand:
                body.append(open(os.path.join(pdir, cand[0]), encoding='utf-8').read().strip())
            else:
                missing.append(i)
                if a.fill_text and have_pdf:
                    t = text_layer(pdf, i)
                    body.append(f'<!-- p{i} 未转录，以下为 PDF 文本层原文（公式可能失真） -->\n{t}')
                else:
                    body.append(f'<!-- p{i} 未转录 -->')

        cov = (total - len(missing)) / total * 100
        if not pages_md:
            print(f'  第{no:02d}章 无任何逐页转录，跳过（先按 TRANSCRIBE.md 转录 pages/ch{no:02d}/）')
            continue
        name = ch['name'] or ''
        base = f'{prefix}-第{no:02d}章' + (f'-{re.sub(r"[\\\\/:*?\"<>|\\s]+", "-", name).strip("-")}' if name else '')
        out = os.path.join(root, 'text', base + '.md')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if os.path.exists(out) and not a.force and cov < 100:
            print(f'  第{no:02d}章 覆盖率 {cov:.0f}%，跳过（--force 覆盖）')
            continue

        lab = a.label or f'{cov:.0f}%'
        src_note = a.label or '逐页转录'
        fm = (f'---\ntitle: "{mf["book"]} · 第{no:02d}章{(" " + name) if name else ""}"\n'
              f'tags: [{a.tags}]\ncreated: "{date.today()}"\ntype: literature\n'
              f'pages: "{ch["start"]}-{ch["end"]}"\nsource: "{os.path.basename(mf["pdf"])}"\n'
              f'transcribed: "{lab}"\n'
              f'summary: "{mf["book"]} 第{no:02d}章{(" " + name) if name else ""}'
              f'（{src_note}，LaTeX 公式）。"\n---\n\n')
        head = (f'# 第{no:02d}章 {name}\n\n'
                f'> PDF 第 {ch["start"]}–{ch["end"]} 页 · {a.label or f"转录覆盖 {cov:.0f}%"}'
                f'{("；缺页 " + "、".join(str(x) for x in missing)) if missing else ""}'
                + ('\n> 正文为 PDF 文本层，公式中的 `〓` 是结构符号（分数线/括号）丢失的位置，'
                   '需在入库时重排为 LaTeX（页图仅作本地临时参照，不入库）。' if a.label == '文本层' else '')
                + '\n\n')
        open(out, 'w', encoding='utf-8').write(fm + head + '\n\n'.join(body) + '\n')
        print(f'  第{no:02d}章 覆盖 {cov:.0f}%  → {os.path.relpath(out, root)}')
        if cov == 100:
            done += 1

    print(f'\n完成 {done}/{len(mf["chapters"])} 章（100% 转录）')
    if done == len(mf['chapters']):
        print('下一步：node .pi/skills/build-wiki/scripts/ingest.mjs --in <此目录>/text --title '
              f'"{mf["book"]}" --prepared --key <短键> --branch <分支id>')


if __name__ == '__main__':
    main()