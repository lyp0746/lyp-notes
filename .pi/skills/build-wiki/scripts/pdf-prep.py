#!/usr/bin/env python3
# pdf-prep.py — 把扫描版/文字版 PDF 按书签拆成「可入库的章节素材」
#
# 为什么需要它：DeepSeek 网页端已限制上下文，无法再用「整本 PDF + 长对话」产出伴读 md。
# 但 PDF 原文（源）还在，加工层可以重建。本脚本做**确定性**的那部分：
#   书签 → 章节边界 → 逐章抽文本 / 逐页转图 → 生成转录提示词
# 语义层（公式转录、讲解）交给模型按「一页一块」处理，天然不撞上下文上限。
#
# 用法:
#   "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 pdf-prep.py --in <pdf> [--outdir <目录>] [--title <书名>] [--prefix <文件名前缀>]
#                               [--dpi 200] [--mode text|pages|both] [--layout] [--no-clean]
#
# 产物:
#   manifest.json                     章节表（页码区间、字符数、页图）
#   text/<prefix>-第NN章-<章名>.md     逐章文本（带 frontmatter 与 pages 锚点）
#   pages/chNN/*.png                  逐页图片（按章分组，供多模态转录）
#   TRANSCRIBE.md                     转录提示词模板（含进度清单）

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8')

ROMAN = {'Ⅰ': 1, 'Ⅱ': 2, 'Ⅲ': 3, 'Ⅳ': 4, 'Ⅴ': 5, 'Ⅵ': 6, 'Ⅶ': 7, 'Ⅷ': 8, 'Ⅸ': 9, 'Ⅹ': 10,
         'Ⅺ': 11, 'Ⅻ': 12, 'ⅰ': 1, 'ⅱ': 2, 'ⅲ': 3, 'ⅳ': 4, 'ⅴ': 5, 'ⅵ': 6}
CN = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
      '十一': 11, '十二': 12, '十三': 13, '十四': 14, '十五': 15, '十六': 16, '十七': 17,
      '十八': 18, '十九': 19, '二十': 20}

# 章节标题识别：返回 (章号 int|None, 章名)
CH_PATTERNS = [
    (re.compile(r'^第\s*([Ⅰ-Ⅻⅰ-ⅵ])\s*章\s*(.*)$'), 'roman'),
    (re.compile(r'^第\s*([一二三四五六七八九十]+)\s*章\s*(.*)$'), 'cn'),
    (re.compile(r'^第\s*(\d+)\s*章\s*(.*)$'), 'arab'),
    (re.compile(r'^第\s*([Ⅰ-Ⅻⅰ-ⅵ])\s*部分\s*(.*)$'), 'roman'),
    (re.compile(r'^第\s*(\d+)\s*部分\s*(.*)$'), 'arab'),
    (re.compile(r'^Chapter\s*(\d+)\s*(.*)$'), 'arab'),
]
# 非正文章节：前言类不建章文件，但仍记录页码
FRONT = re.compile(r'^(前折页|后折页|书名页|版权页|扉页|目录|目次|译者的话|译后记|序言|序|前言|'
                   r'出版说明|内容简介|作者简介|致谢|索引|参考文献|附录|部分习题答案|习题答案|答案)')
# 前言类但值得单独成篇的（有内容、常被引用）
FRONT_KEEP = re.compile(r'^(译者的话|译后记|序言|前言|第.版序言|出版说明)$')


def parse_chapter(title):
    t = title.strip()
    for pat, kind in CH_PATTERNS:
        m = pat.match(t)
        if not m:
            continue
        raw, name = m.group(1), (m.group(2) or '').strip()
        if kind == 'roman':
            no = ROMAN.get(raw)
        elif kind == 'cn':
            no = CN.get(raw)
        else:
            no = int(raw)
        if no is None:
            return None, t
        return no, name
    return None, t


def read_outline(pdf):
    import pypdf
    r = pypdf.PdfReader(pdf)
    def page_of(it):
        try:
            return r.get_destination_page_number(it) + 1
        except Exception:
            return None
    def walk(items, depth=0, out=None):
        out = [] if out is None else out
        for it in items:
            if isinstance(it, list):
                walk(it, depth + 1, out)
            else:
                p = page_of(it)
                if p:
                    out.append({'title': str(it.title).strip(), 'page': p, 'depth': depth})
        return out
    return r, walk(r.outline)


def pick_level(entries):
    """选出「章」所在的层级：取含可识别章标题最多的深度。"""
    score = {}
    for e in entries:
        no, _ = parse_chapter(e['title'])
        if no:
            score[e['depth']] = score.get(e['depth'], 0) + 1
    if not score:
        return 0
    return max(score.items(), key=lambda kv: kv[1])[0]


def build_chapters(entries, last_page):
    lvl = pick_level(entries)
    sib = [e for e in entries if e['depth'] == lvl]
    chapters, skipped = [], []
    for i, e in enumerate(sib):
        end = (sib[i + 1]['page'] - 1) if i + 1 < len(sib) else last_page
        no, name = parse_chapter(e['title'])
        item = {'no': no, 'name': name, 'label': e['title'], 'start': e['page'], 'end': end}
        if no:
            chapters.append(item)
        else:
            skipped.append(item)
    return chapters, skipped


def detect_running_lines(pdf, start, end, sample=40):
    """页眉/页脚只可能出现在每页首尾，故只统计首 2 行与末 2 行。
    只在 [start, end] 页范围内取样：奇偶页页眉分别是书名和章名，
    整本混采会让章名页眉达不到阈值而漏检。"""
    import pypdf
    r = pypdf.PdfReader(pdf)
    lo, hi = max(1, start), min(len(r.pages), end)
    n = hi - lo + 1
    step = max(1, n // sample)
    hits, seen = {}, 0
    for i in range(lo - 1, hi, step):
        t = r.pages[i].extract_text() or ''
        seen += 1
        lines = [l.strip().replace('\u3000', ' ').strip() for l in t.split('\n') if l.strip()]
        if not lines:
            continue
        for s in lines[:2] + lines[-2:]:
            if 2 <= len(s) <= 40:
                hits[s] = hits.get(s, 0) + 1
    thr = max(2, seen // 3)
    return {s for s, n in hits.items() if n >= thr}


def tidy(text, chapter_name=''):
    """只做两件事：去掉与章节标题重复的开头行；收敛多余空行。
    刻意不合并段内换行——扫描书的段首靠缩进而非空行，按空行合并会把相邻段粘在一起；
    而公式的换行本身就是结构。素材保留原样最安全。"""
    s = re.sub(r'\n{3,}', '\n\n', text).strip()
    blocks = s.split('\n\n')
    if blocks:
        head = blocks[0].split('\n')
        while head and (re.match(r'^第\s*[Ⅰ-Ⅻⅰ-ⅵ\d一二三四五六七八九十]+\s*[章部]', head[0].strip())
                        or (chapter_name and head[0].strip() == chapter_name)):
            head.pop(0)
        blocks[0] = '\n'.join(head)
    return '\n\n'.join(b for b in blocks if b.strip()).strip()


def clean_page_text(text, running):
    """去掉首尾的页眉/页脚/孤立页码，收敛全角标点旁的多余空格。"""
    lines = [l.strip().replace('\u3000', ' ').strip() for l in text.split('\n')]
    lines = [l for l in lines if l]
    if not lines:
        return ''

    def is_noise(s):
        if s in running:
            return True
        if re.fullmatch(r'[\s.·\-—]*\d{1,4}[\s.·\-—]*', s):
            return True
        if re.fullmatch(r'[\s.·\-—]*[Ⅰ-Ⅻⅰ-ⅵ]+[\s.·\-—]*', s):
            return True
        # 章名页眉常被 pdftotext 拆成「第Ⅰ章」+「引言、矢量函数和静电学」两行
        if re.fullmatch(r'第\s*[Ⅰ-Ⅻⅰ-ⅵ\d一二三四五六七八九十]+\s*[章部]\s*', s):
            return True
        return False

    # 首尾各剥两轮，中间内容一行不动
    for _ in range(2):
        while lines and is_noise(lines[0]):
            lines.pop(0)
        while lines and is_noise(lines[-1]):
            lines.pop()
    s = '\n'.join(lines)
    s = re.sub(r'\s+(?=[，。、：；？！）》」』])', '', s)
    s = re.sub(r'(?<=[（《「『])\s+', '', s)
    s = re.sub(r'(?<=[，。、：；？！])\s+', '', s)
    s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()


def cjk_ratio(s):
    """部分中文 PDF 的正文用无 ToUnicode 的 CID 字体，pdftotext 只吐出 ASCII 残片，中文全丢。"""
    if not s:
        return 0.0
    hit = sum(1 for ch in s if '\u4e00' <= ch <= '\u9fff')
    return hit / max(1, len(s))


def pages_mupdf(pdf, start, end):
    import pymupdf
    doc = pymupdf.open(pdf)
    try:
        return [doc[i].get_text() for i in range(start - 1, min(end, doc.page_count))]
    finally:
        doc.close()


def pages_pdftotext(pdf, start, end, layout=False):
    args = ['pdftotext', '-enc', 'UTF-8', '-f', str(start), '-l', str(end)]
    if layout:
        args.append('-layout')
    args += [pdf, '-']
    out = subprocess.run(args, capture_output=True, text=True, encoding='utf-8')
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or 'pdftotext 失败')
    return out.stdout.split('\f')


def join_broken_heads(text):
    """PyMuPDF 常把「1.2.2」与「求反函数」拆成两行，图号「图」与「1-5」也拆行。"""
    lines = text.split('\n')
    out = []
    i = 0
    while i < len(lines):
        cur = lines[i].strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ''
        if re.fullmatch(r'\d+(\.\d+){0,2}', cur) and nxt and len(nxt) <= 30 \
                and not re.search(r'[。，；：！？、]', nxt) and re.search(r'[\u4e00-\u9fff]', nxt):
            out.append(cur + ' ' + nxt)
            i += 2
            continue
        if cur == '图' and re.fullmatch(r'\d+-\d+', nxt):
            out.append('图 ' + nxt)
            i += 2
            continue
        out.append(lines[i])
        i += 1
    return '\n'.join(out)


def extract_text(pdf, start, end, running, name='', layout=False):
    raw = pages_mupdf(pdf, start, end)
    if cjk_ratio('\n'.join(raw)) < 0.05:
        # MuPDF 也读不出中文时退回 pdftotext（多为纯扫描页，需走逐页转录）
        raw = pages_pdftotext(pdf, start, end, layout)
    body = '\n\n'.join(join_broken_heads(clean_page_text(p, running)) for p in raw if p.strip())
    return tidy(body, name)


def render_pages(pdf, start, end, dpi, outdir, prefix):
    os.makedirs(outdir, exist_ok=True)
    args = ['pdftoppm', '-r', str(dpi), '-png', '-f', str(start), '-l', str(end), pdf,
            os.path.join(outdir, prefix)]
    out = subprocess.run(args, capture_output=True, text=True, encoding='utf-8')
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or 'pdftoppm 失败')
    return sorted(f for f in os.listdir(outdir) if f.lower().endswith('.png'))


def safe(name):
    # 方括号在 PowerShell / glob 里是通配符，一并去掉
    return re.sub(r'[\\/:*?"<>|\[\]\s]+', '-', name).strip('-')


def clean_title(raw):
    """去掉 (Z-Library)、([美] H. M. Schey) 这类下载站/作者后缀（含拉丁字母的括号组）。"""
    t = raw
    t = re.sub(r'[（(][^）)]*(?:Z-Library|z-lib|libgen)[^）)]*[）)]', '', t, flags=re.I)
    for _ in range(2):
        t = re.sub(r'\s*[（(][^（）()]*[A-Za-z][^（）()]*[）)]\s*$', '', t)
    return t.strip(' -_·')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--outdir', default=None)
    ap.add_argument('--title', default=None)
    ap.add_argument('--prefix', default=None)
    ap.add_argument('--dpi', type=int, default=200)
    ap.add_argument('--mode', choices=['text', 'pages', 'both'], default='both')
    ap.add_argument('--layout', action='store_true')
    ap.add_argument('--no-clean', action='store_true')
    ap.add_argument('--only', default=None, help='只处理指定章号，如 1 或 1,3')
    a = ap.parse_args()

    pdf = os.path.abspath(a.inp)
    title = a.title or clean_title(os.path.splitext(os.path.basename(pdf))[0])
    prefix = a.prefix or safe(title)
    outdir = os.path.abspath(a.outdir or os.path.join('raw', '_inbox', safe(title)))

    reader, entries = read_outline(pdf)
    total = len(reader.pages)
    chapters, skipped = build_chapters(entries, total)
    if a.only:
        want = {int(x) for x in re.split(r'[, ]+', a.only) if x.strip()}
        chapters = [c for c in chapters if c['no'] in want]

    print(f'PDF    {os.path.basename(pdf)}  {total} 页')
    print(f'书名   {title}')
    print(f'书签   {len(entries)} 条 → 正文章节 {len(chapters)} 个，前置/后置 {len(skipped)} 条')
    if not chapters:
        print('\n[失败] 未从书签识别出任何章节。该书可能没有书签，改用 --pattern 或先人工标定章节页码。')
        sys.exit(2)

    os.makedirs(outdir, exist_ok=True)
    manifest = {'book': title, 'pdf': os.path.relpath(pdf),
                'pdf_abs': os.path.abspath(pdf), 'pages': total,
                'dpi': a.dpi, 'chapters': [], 'skipped': skipped}

    for ch in chapters:
        no, name = ch['no'], ch['name']
        base = f'{prefix}-第{no:02d}章' + (f'-{safe(name)}' if name else '')
        rec = dict(ch, file=None, chars=0, images=0)

        if a.mode in ('text', 'both'):
            noise = set() if a.no_clean else detect_running_lines(pdf, ch['start'], ch['end'])
            noise |= {ch['label'], name, ch['label'].replace('\u3000', ' ')}
            txt = extract_text(pdf, ch['start'], ch['end'], noise, name, a.layout)
            fm = (f'---\ntitle: "{title} · 第{no:02d}章{(" " + name) if name else ""}"\n'
                  f'tags: [数学, 读书笔记]\ncreated: "{__import__("datetime").date.today()}"\n'
                  f'type: literature\npages: "{ch["start"]}-{ch["end"]}"\n'
                  f'source: "{os.path.basename(pdf)}"\n'
                  f'summary: "{title} 第{no:02d}章{(" " + name) if name else ""} 原文（PDF 文本层抽取，公式可能失真）。"\n---\n\n')
            body = f'# 第{no:02d}章 {name}\n\n> PDF 第 {ch["start"]}–{ch["end"]} 页，文本层自动抽取；公式与表格以原文为准。\n\n' + txt
            p = os.path.join(outdir, 'text', base + '.md')
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if not txt.strip():
                # 纯扫描页没有文本层：不留空壳文件，避免下游把空章节当真素材
                if os.path.exists(p):
                    os.remove(p)
                rec['file'] = None
                rec['chars'] = 0
            else:
                open(p, 'w', encoding='utf-8').write(fm + body + '\n')
                rec['file'] = os.path.relpath(p, outdir).replace('\\', '/')
                rec['chars'] = len(txt)

        if a.mode in ('pages', 'both'):
            imgs = render_pages(pdf, ch['start'], ch['end'], a.dpi,
                                os.path.join(outdir, 'pages', f'ch{no:02d}'), 'p')
            rec['images'] = len(imgs)

        print(f'  第{no:02d}章 {name or "(无名)"}  p{ch["start"]}–{ch["end"]}  '
              f'{rec["chars"]} 字  {rec["images"]} 页图')
        manifest['chapters'].append(rec)

    open(os.path.join(outdir, 'manifest.json'), 'w', encoding='utf-8').write(
        json.dumps(manifest, ensure_ascii=False, indent=2))

    write_transcribe_prompt(outdir, manifest, prefix)
    if a.mode in ('text', 'both'):
        ok = sum(1 for c in manifest['chapters'] if c['chars'])
        n = len(manifest['chapters'])
        print(f'\n文本层可用 {ok}/{n} 章' + ('（其余为纯扫描页，必须逐页转录）' if ok < n else ''))
    print(f'产物 → {os.path.relpath(outdir)}')
    print('  下一步：按 TRANSCRIBE.md 逐页转录 → 合并 → 运行 ingest.mjs 归位')


def write_transcribe_prompt(outdir, manifest, prefix):
    rows = '\n'.join(
        f'| {c["no"]:02d} | {c["name"] or "—"} | {c["start"]}–{c["end"]} | '
        f'{c["images"]} | `pages/ch{c["no"]:02d}/` |' for c in manifest['chapters'])
    doc = f'''# 逐页转录任务：{manifest["book"]}

## 为什么这样做

原流程「整本 PDF + 长对话」已不可用（上下文超限）。改为**一页一块、彼此独立**：
每页都自成一体，不依赖前文记忆，因此永远不会超限，也不会中段漂移。

## 输入

- 页图：`pages/chNN/p-*.png`（{manifest["dpi"]} dpi）
- 参考文本：`text/` 下同名章节（PDF 文本层，**公式大概率失真**，仅用于核对人名/术语/页码，不要照抄公式）

## 每页请求模板（一次一页，或一次 2–3 页）

> 这是《{manifest["book"]}》的一页扫描图。请转录为 Markdown：
> 1. 正文按原顺序逐段输出，标题层级用 `##`/`###`；
> 2. **所有公式写成 LaTeX**，行内用 `$...$`，独立成行用 `$$...$$`；分式用 `\\frac`，上下标用 `^{{}}`/`_{{}}`；
> 3. 图、表用占位符 `![图 XXX-N](待补)`，并在下方补一行图注文字；
> 4. 不要总结、不要改写、不要补内容；OCR 不清的字用 `〔?〕` 标记；
> 5. 页眉页码丢弃。

## 输出

每页一个文件，与页图同目录同名：`pages/chNN/p-0032.md`。
内容只含该页转录结果，不加 frontmatter。

## 章节进度

| 章 | 章名 | PDF 页 | 页数 | 页图目录 |
|----|------|--------|------|----------|
{rows}

## 合并与入库

```bash
# 1. 把逐页 md 合成章节 md
"D:\\0_Code\\Iris Series\\.venv\\Scripts\\python.exe" -X utf8 .pi/skills/build-wiki/scripts/pdf-merge.py --dir "{os.path.relpath(outdir)}" --prefix {prefix}

# 2. 一条指令归位（登记索引 / 地图 / 校验）；--prepared 表示素材已整理好，跳过对话清洗与拆分
node .pi/skills/build-wiki/scripts/ingest.mjs --in "{os.path.relpath(outdir)}/text" --title {manifest["book"]} --prepared --key <ASCII短键> --branch <分支id>
```
'''
    open(os.path.join(outdir, 'TRANSCRIBE.md'), 'w', encoding='utf-8').write(doc)


if __name__ == '__main__':
    main()