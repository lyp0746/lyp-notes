#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf-sections.py — 用 PDF 书签 + 版面几何把整本书切成「章/附录 → 节 → 小节」的干净文本。

为什么需要它：pdf-prep.py 的 text/ 是「整章流水」，节标题在中文 PDF 里常被拆成
「1.1」「函」「数」三行，且页眉（奇偶页分别是书名与节名）混在正文里，无法直接
按节重排。本脚本改用 PyMuPDF：
  · 书签给出每节的确切页码与标题；
  · 版面几何（页边带）识别并丢弃页眉/页脚/水印；
  · span 字号与基线还原上下标（x^2 → x^{2}，a_n → a_{n}）；
  · 块首形如「1.1 函数」的块判为节标题，标题被拆行时自动合并。

用法:
  python pdf-sections.py --in <pdf> --title <书名> [--prefix <前缀>]
                         [--outdir <目录>] [--chapters 1,2,3] [--dry]

产物: <outdir>/<prefix>-第NN章-<章名>.md 与 <prefix>-附录X-<名>.md
"""

import argparse
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

CN = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
      '十一': 11, '十二': 12, '十三': 13, '十四': 14, '十五': 15, '十六': 16, '十七': 17,
      '十八': 18, '十九': 19, '二十': 20}

CH_RE = re.compile(r'^第\s*([一二三四五六七八九十]+|\d+)\s*章\s*(.*)$')
APP_RE = re.compile(r'^附录\s*([A-Z])\s*(.*)$')
PART_RE = re.compile(r'^第\s*([一二三四五六七八九十]+|\d+)\s*部分\s*(.*)$')
SEC_RE = re.compile(r'^([A-Z]\.\d+(?:\.\d+)?|\d+(?:\.\d+){1,2})\s*(.*)$')
HEADER_RE = re.compile(r'^\d{1,4}\s*第\s*\d+\s*章')
WATERMARK = re.compile(r'图灵社区会员|专享|尊重版权|仅供|内部资料|http|www\.|ISBN')
JUNK_CHARS = '¡¢£¤¥¦§¨©ª«¬®¯°±´µ¶¸¹º»¼½¾¿'
CTRL_RE = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')
END_PUNCT = '。！？：；.”』」）)!?:;'


def num(s):
    s = s.strip()
    if s.isdigit():
        return int(s)
    return CN.get(s)


def safe(name):
    return re.sub(r'[\\/:*?"<>|\[\]\s]+', '-', name).strip('-')


def unit_of(title):
    """返回 (排序键, 文件/标题标签, 名称, 章号)；不是章也不是附录则 None。"""
    t = title.strip()
    m = CH_RE.match(t)
    if m:
        n = num(m.group(1))
        if n is None:
            return None
        return (n, '第%02d章' % n, (m.group(2) or '').strip(), n)
    m = APP_RE.match(t)
    if m:
        return (100 + ord(m.group(1)) - 65, '附录' + m.group(1), (m.group(2) or '').strip(), None)
    return None


def sec_key(no):
    """'1.2' / 'A.3.1' → 可排序元组。"""
    out = []
    for part in no.split('.'):
        out.append(ord(part) - 55 if part.isalpha() else int(part))
    return out


def line_text(line):
    """把一行 span 还原成文本：小字号且基线抬高/下沉的 span 转成 ^{} / _{ }。"""
    spans = [s for s in line['spans'] if s['text'].strip()]
    if not spans:
        return ''
    sizes = [round(s['size'], 1) for s in spans]
    base = max(set(sizes), key=sizes.count)
    base_y = None
    for s in spans:
        if round(s['size'], 1) == base:
            base_y = s['origin'][1]
            break
    out, buf, mode = [], [], None
    for s in spans:
        small = s['size'] < base * 0.82
        if small and s['origin'][1] < base_y - 1.4:
            m = 'sup'
        elif small and s['origin'][1] > base_y + 1.4:
            m = 'sub'
        else:
            m = None
        if m != mode:
            if mode:
                out.append(('^{' if mode == 'sup' else '_{') + ''.join(buf).strip() + '}')
            buf, mode = [], m
        if mode:
            buf.append(s['text'])
        else:
            out.append(s['text'])
    if mode:
        out.append(('^{' if mode == 'sup' else '_{') + ''.join(buf).strip() + '}')
    return ''.join(out).strip()


def blocks_of(page):
    """按阅读顺序返回 (y0, y1, text) 列表；text 保留块内换行。"""
    out = []
    for b in page.get_text('dict')['blocks']:
        if b['type'] != 0:
            continue
        txt = '\n'.join(line_text(l) for l in b['lines'])
        txt = txt.strip('\n')
        if not txt.strip():
            continue
        out.append((b['bbox'][1], b['bbox'][3], txt))
    out.sort(key=lambda t: t[0])
    return out


def line_parts(text):
    return [l.strip() for l in text.split('\n') if l.strip()]


def scrub(parts, chap=None):
    """去掉公式残片（¡ ¢ 等）、页码与页眉行，返回清洗后的行列表。"""
    out = []
    for p in parts:
        if HEADER_RE.match(p) or re.fullmatch(r'\d{1,4}', p):
            continue
        if chap and (p == chap or re.fullmatch(r'第\s*\d+\s*章\s*' + re.escape(chap), p)):
            continue
        if len(p) <= 32 and re.fullmatch(r'第\s*\d+\s*章\s*[^\s，。；：？！]+', p):
            continue
        q = re.sub('[' + JUNK_CHARS + ']', '', p).strip()
        if not q:
            continue
        if len(q) * 3 < len(p):
            continue
        out.append(q)
    return out


def fix_title(t):
    """修补 TOC 标题里的字体错码（σ 常被抽成 ¾ 之类）。"""
    t = t.replace('¾', 'σ').replace('¿', '？').replace('¡', '').replace('¢', '')
    return re.sub(r'\s+', ' ', t).strip()


def is_heading_block(parts):
    """块首是「N.M」或「N.M.K」或「A.1」，且整块很短 —— 判为节标题块。"""
    if not parts:
        return None
    m = SEC_RE.match(parts[0])
    if not m:
        return None
    if m.group(2)[:1] and m.group(2)[:1] in '.。,，;；:：)）':
        return None
    head = m.group(1).split('.')[0]
    if head.isdigit() and int(head) == 0:
        return None
    body = m.group(2).strip()
    if not re.search(r'[一-鿿]', "".join(parts)) and not (len(parts) == 1 and not body):
        return None
    total = sum(len(p) for p in parts)
    if total > 40 or len(parts) > 5:
        return None
    title = (m.group(2) + ''.join(parts[1:])).strip()
    if title.startswith('节') or len(title) > 30:
        return None
    if re.search(r'[。？！]', title) or re.search(r'\.\s', title):
        return None
    return m.group(1)


def join_title(parts, number):
    """把被拆行的标题拼回去：'1.1' + '函' + '数' → '函数'。"""
    body = parts[0][len(number):].strip()
    rest = ''.join(parts[1:])
    return re.sub(r'\s+', ' ', (body + rest).strip())


def join_body(parts):
    """块内换行合并成一段：中文直接相接，拉丁字符之间补一个空格。"""
    out = ''
    for i, p in enumerate(parts):
        if i == 0:
            out = p
            continue
        prev = out[-1] if out else ''
        cjk = lambda c: '\u4e00' <= c <= '\u9fff'
        punct = '，。；：？！、（）“”‘’《》·'
        if prev and not (cjk(prev) and cjk(p[0])) and prev not in punct and p[0] not in punct:
            out += ' ' + p
        else:
            out += p
    return out


def collect(pdf, ch_pages, secs, chap=None, titles=None):
    """抽取一章的正文，返回 [(number|None, title, [段落])]。"""
    import pymupdf
    doc = pymupdf.open(pdf)
    items = []
    try:
        for pno in ch_pages:
            page = doc[pno - 1]
            h = page.rect.height
            for y0, y1, txt in blocks_of(page):
                parts = scrub(line_parts(txt), chap)
                if not parts:
                    continue
                joined = ' '.join(parts)
                if WATERMARK.search(joined):
                    continue
                if y0 < h * 0.075 or y1 > h * 0.94:
                    continue
                if all(re.fullmatch(r'[\s.·\-—]*\d{1,4}[\s.·\-—]*', p) for p in parts):
                    continue
                no = is_heading_block(parts)
                if no:
                    items.append(('head', no, join_title(parts, no), []))
                    continue
                if CH_RE.match(joined) and len(joined) <= 45:
                    continue
                if APP_RE.match(joined) and len(joined) <= 45:
                    continue
                if PART_RE.match(joined) and len(joined) <= 45:
                    continue
                para = join_body(parts)
                if items and items[-1][0] == 'body':
                    last = items[-1][3]
                    if last and last[-1] and last[-1][-1] not in END_PUNCT:
                        last[-1] += para
                    else:
                        last.append(para)
                else:
                    items.append(('body', None, None, [para]))
    finally:
        doc.close()

    title_of = dict(titles or {})
    title_of.update({s['no']: s['title'] for s in secs})
    out = []
    seen = set()
    for kind, no, title, paras in items:
        if kind == 'head':
            if no in seen:
                continue
            seen.add(no)
            out.append((no, title_of.get(no) or fix_title(title), paras))
        elif kind == 'body':
            if out:
                out[-1][2].extend(paras)
            else:
                out.append((None, '', paras))
    have = {o[0] for o in out if o[0]}
    for s in secs:
        if s['no'] not in have:
            out.append((s['no'], s['title'], []))
    out.sort(key=lambda t: (t[0] is None, sec_key(t[0]) if t[0] else [0]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--title', required=True)
    ap.add_argument('--prefix', default=None)
    ap.add_argument('--outdir', default=None)
    ap.add_argument('--chapters', default=None)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    import pymupdf
    pdf = os.path.abspath(a.inp)
    prefix = a.prefix or safe(a.title)
    outdir = os.path.abspath(a.outdir or os.path.join('raw', '_inbox', safe(a.title), 'sections'))
    doc = pymupdf.open(pdf)
    toc = doc.get_toc()
    total = doc.page_count
    doc.close()

    score = {}
    for lvl, title, _ in toc:
        if unit_of(title):
            score[lvl] = score.get(lvl, 0) + 1
    lvl = max(score.items(), key=lambda kv: kv[1])[0] if score else 1

    units = []
    titles = {}
    for l0, t0, p0 in toc:
        m0 = SEC_RE.match(t0.strip())
        if m0:
            titles[m0.group(1)] = fix_title(m0.group(2))
    for i, (l, t, p) in enumerate(toc):
        if l != lvl:
            continue
        u = unit_of(t)
        if not u:
            continue
        end = total
        for l2, t2, p2 in toc[i + 1:]:
            if l2 <= lvl:
                end = p2 - 1
                break
        units.append({'key': u[0], 'label': u[1], 'name': u[2], 'no': u[3], 'start': p, 'end': end})
    units.sort(key=lambda u: u['start'])

    want = None
    if a.chapters:
        want = {x.strip() for x in re.split(r'[, ]+', a.chapters) if x.strip()}

    print('PDF  %s  %d 页  章级=%d  单元数=%d' % (os.path.basename(pdf), total, lvl, len(units)))
    os.makedirs(outdir, exist_ok=True)

    for u in units:
        if want and (u['label'] not in want and str(u['no']) not in want):
            continue
        secs = []
        for l2, t2, p2 in toc:
            if l2 != lvl + 1 or not (u['start'] <= p2 <= u['end']):
                continue
            m = SEC_RE.match(t2.strip())
            if m:
                secs.append({'no': m.group(1), 'title': fix_title(m.group(2))})
        secs.sort(key=lambda s: sec_key(s['no']))

        parts = collect(pdf, range(u['start'], u['end'] + 1), secs, u['name'], titles)
        n_body = sum(len(x[2]) for x in parts)

        L = [('# %s %s' % (u['label'], u['name'])).rstrip(), '']
        for sno, stitle, paras in parts:
            if sno is None:
                L.extend(paras)
                L.append('')
                continue
            level = '###' if sno.count('.') == 2 else '##'
            L.append(('%s %s %s' % (level, sno, stitle)).rstrip())
            L.append('')
            for p in paras:
                L.append(p)
                L.append('')
        text = '\n'.join(L).rstrip() + '\n'
        text = CTRL_RE.sub('', text)

        base = '%s-%s-%s.md' % (prefix, u['label'], safe(u['name']))
        if a.dry:
            print('  %s %s  p%d-%d  节=%d  段=%d' % (u['label'], u['name'], u['start'], u['end'], len(secs), n_body))
            continue
        open(os.path.join(outdir, base), 'w', encoding='utf-8').write(text)
        print('  %s %s  p%d-%d  节=%d  段=%d  %d 字' % (u['label'], u['name'], u['start'], u['end'],
                                                     len(secs), n_body, len(text)))

    print('产物 → %s' % os.path.relpath(outdir))


if __name__ == '__main__':
    main()
