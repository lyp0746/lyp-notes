#!/usr/bin/env node
// build-figures.mjs — 由 map.config.json / 知识索引 / 主题页自动生成书籍插图（Graphviz → SVG + PDF）。
//
// 用法: node build-figures.mjs --vault . [--outdir book/figures]
//
// 产物（随书目/概念自动更新）:
//   fig-network.svg/.pdf      概念网络（主题页共现）—— 封面/网络图
//   fig-branches.svg/.pdf     分支 → 书目 树（含概念数）
//   fig-bridges.svg/.pdf      书 ↔ 交叉主线 二部图
//   fig-perspectives.svg/.pdf 五种视角星图
//
// 说明: SVG 供 Obsidian/网页放大查看；PDF 供 XeLaTeX 直接嵌入（矢量，不损失清晰度）。
//
// 依赖: Graphviz `dot`（Windows 下 D:/Graphviz/bin/dot.exe）。

import fs from 'fs';
import path from 'path';
import { execFileSync } from 'child_process';

const args = {};
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a.startsWith('--')) args[a.slice(2)] = process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[++i] : true;
}
const VAULT = path.resolve(args.vault || process.cwd());
const OUT = path.resolve(VAULT, args.outdir || 'book/figures');
fs.mkdirSync(OUT, { recursive: true });

const read = p => fs.readFileSync(path.join(VAULT, p), 'utf8').replace(/\r\n/g, '\n');
const exists = p => fs.existsSync(path.join(VAULT, p));
const cfg = JSON.parse(read('.pi/skills/build-wiki/map.config.json'));
const ki = exists('wiki/知识索引.md') ? read('wiki/知识索引.md') : '';

const CJK = process.env.GV_FONT || 'Microsoft YaHei';
const COL = { base: '#5B7DB1', alg: '#D79B00', ana: '#6FA84A', geo: '#9673A6', elem: '#B5739D', prob: '#C9A227', disc: '#B85450', num: '#5B8FF9', app: '#E8A33D' };
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '\\"');

const conceptsOf = title => {
  const lines = ki.split('\n');
  const re = new RegExp(`\\[\\[${title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\]\\]`);
  let i = lines.findIndex(l => /^##\s/.test(l) && re.test(l));
  if (i < 0) return [];
  const out = [];
  for (i++; i < lines.length && !/^##\s/.test(lines[i]); i++)
    for (const m of lines[i].matchAll(/\[\[([^\]]+)\]\]/g)) out.push(m[1].split('|')[0]);
  return out;
};

const books = cfg.branches.flatMap(b => (b.books || []).map(x => ({ ...x, branchId: b.id, branch: b.label })));
const conceptBranch = {};
for (const b of books) for (const c of conceptsOf(b.title)) if (!(c in conceptBranch)) conceptBranch[c] = b.branchId;

function run(name, src, engineArgs = [], formats = ['svg', 'pdf']) {
  const dotFile = path.join(OUT, name + '.dot');
  fs.writeFileSync(dotFile, src, 'utf8');
  const cands = [process.env.DOT, 'dot', 'D:/Graphviz/bin/dot.exe'].filter(Boolean);
  let dot = null;
  for (const c of cands) { try { execFileSync(c, ['-V'], { stdio: 'ignore' }); dot = c; break; } catch {} }
  if (!dot) { console.warn('[警告] 未找到 Graphviz dot，跳过', name); return false; }
  for (const fmt of formats) {
    execFileSync(dot, [...engineArgs, `-T${fmt}`, path.basename(dotFile), '-o', `${name}.${fmt}`], { cwd: OUT, stdio: 'inherit' });
    console.log('  图 →', path.relative(VAULT, path.join(OUT, `${name}.${fmt}`)));
  }
  return true;
}

// 把全量 SVG 包成可缩放/悬停的交互页（离线自包含，不依赖 CDN）
function writeInteractive(svgFile, htmlFile, caption) {
  let svg = fs.readFileSync(svgFile, 'utf8');
  svg = svg.slice(svg.indexOf('<svg'));
  const html = `<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>${caption}</title>
<style>
html,body{margin:0;height:100%;overflow:hidden;background:#fff;font-family:"Microsoft YaHei",sans-serif}
#stage{position:fixed;inset:0;cursor:grab;touch-action:none}
#stage.drag{cursor:grabbing}
#canvas{transform-origin:0 0;will-change:transform}
svg{display:block}
.tip{position:fixed;pointer-events:none;background:#1B1B1B;color:#fff;padding:2px 8px;border-radius:3px;font-size:12px;opacity:0;transition:opacity .1s;white-space:nowrap}
#hint{position:fixed;left:14px;bottom:12px;font-size:12px;color:#999}
</style></head>
<body>
<div id="stage"><div id="canvas">${svg}</div></div>
<div class="tip" id="tip"></div>
<div id="hint">滚轮缩放 · 拖拽平移 · 悬停看概念名 · 双击复位</div>
<script>
(function () {
  var stage = document.getElementById('stage'), cv = document.getElementById('canvas'), tip = document.getElementById('tip');
  var svg = cv.querySelector('svg');
  var s = 1, tx = 0, ty = 0, down = false, px = 0, py = 0;
  function apply() { cv.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + s + ')'; }
  function reset() {
    cv.style.transform = 'none';
    var r = svg.getBoundingClientRect();
    var k = Math.min(window.innerWidth / r.width, window.innerHeight / r.height) * 0.96;
    s = k; tx = (window.innerWidth - r.width * k) / 2; ty = (window.innerHeight - r.height * k) / 2; apply();
  }
  reset();
  window.addEventListener('resize', reset);
  stage.addEventListener('wheel', function (e) {
    e.preventDefault();
    var k = e.deltaY < 0 ? 1.15 : 1 / 1.15, mx = e.clientX, my = e.clientY;
    tx = mx - (mx - tx) * k; ty = my - (my - ty) * k; s *= k; apply();
  }, { passive: false });
  stage.addEventListener('pointerdown', function (e) { down = true; px = e.clientX; py = e.clientY; stage.classList.add('drag'); });
  window.addEventListener('pointerup', function () { down = false; stage.classList.remove('drag'); });
  window.addEventListener('pointermove', function (e) {
    if (!down) return;
    tx += e.clientX - px; ty += e.clientY - py; px = e.clientX; py = e.clientY; apply();
  });
  stage.addEventListener('dblclick', reset);
  Array.prototype.forEach.call(cv.querySelectorAll('ellipse'), function (n) {
    var g = n.closest('g.node') || n.closest('g');
    n.addEventListener('mouseenter', function () {
      var t = g && g.querySelector('title');
      if (!t) return;
      tip.textContent = t.textContent; tip.style.opacity = 1;
    });
    n.addEventListener('mousemove', function (e) { tip.style.left = (e.clientX + 14) + 'px'; tip.style.top = (e.clientY + 14) + 'px'; });
    n.addEventListener('mouseleave', function () { tip.style.opacity = 0; });
  });
})();
</script></body></html>`;
  fs.writeFileSync(htmlFile, html, 'utf8');
  console.log('  交互图 →', path.relative(VAULT, htmlFile));
}

// ---------- 1. 概念网络（主题页共现） ----------
// 共现边天然成「团」：一篇主题页列 N 个概念就产生 N(N-1)/2 条边，全量画出来是一团灰雾。
// 所以印刷版做 kNN 稀疏化（每个点只留权重最高的 k 条边，取并集），交互版保留全量边供缩放查看。
const NET = { k: 3, minW: 2, hubDeg: 6, hubs: 16 };
function networkSource(sparse) {
  const themeDir = path.join(VAULT, 'wiki/主题');
  const co = new Map();
  if (fs.existsSync(themeDir)) {
    for (const f of fs.readdirSync(themeDir)) {
      if (!f.endsWith('.md') || f.includes('索引') || f.includes('符号表') || f.includes('方法')) continue;
      const links = [...read(path.join('wiki/主题', f)).matchAll(/\[\[([^\]|#]+)/g)].map(m => m[1].trim()).filter(c => c in conceptBranch);
      for (let i = 0; i < links.length; i++) for (let j = i + 1; j < links.length; j++) {
        const key = [links[i], links[j]].sort().join('||');
        co.set(key, (co.get(key) || 0) + 1);
      }
    }
  }
  let pairs = [...co.entries()];
  if (sparse) {
    const adj = new Map();
    for (const [key, w] of pairs) {
      if (w < NET.minW) continue;
      const [a, b] = key.split('||');
      if (!adj.has(a)) adj.set(a, []);
      if (!adj.has(b)) adj.set(b, []);
      adj.get(a).push({ to: b, w });
      adj.get(b).push({ to: a, w });
    }
    const keep = new Set();
    for (const [x, list] of adj) {
      list.sort((p, q) => q.w - p.w || p.to.localeCompare(q.to));
      for (const e of list.slice(0, NET.k)) keep.add([x, e.to].sort().join('||'));
    }
    pairs = pairs.filter(([key]) => keep.has(key));
  }
  const deg = new Map();
  for (const [key] of pairs) {
    const [a, b] = key.split('||');
    deg.set(a, (deg.get(a) || 0) + 1);
    deg.set(b, (deg.get(b) || 0) + 1);
  }
  const hubs = [...deg.entries()].filter(([, d]) => d >= NET.hubDeg)
    .sort((x, y) => y[1] - x[1]).slice(0, NET.hubs).map(([n]) => n);

  const w = sparse ? 0.11 : 0.16;
  const size = sparse ? ', size="11,11"' : '';
  let s = `graph G {\n  graph [bgcolor="white", overlap=prism, splines=true, outputorder=edgesfirst, dpi=220, margin=0.12${size}];\n`;
  s += `  node [shape=circle, style=filled, penwidth=0, label="", width=${w}, fixedsize=true, fontname="${CJK}", fontcolor="#20303F", fontsize=10];\n`;
  s += '  edge [color="#9AAFC4", penwidth=0.45];\n';
  for (const [c, br] of Object.entries(conceptBranch)) {
    const isHub = sparse && hubs.includes(c);
    s += `  "${esc(c)}" [fillcolor="${COL[br] || '#999999'}", tooltip="${esc(c)}"${isHub ? `, xlabel="${esc(c)}"` : ''}];\n`;
  }
  for (const [key, wt] of pairs) {
    const [a, b] = key.split('||');
    s += `  "${esc(a)}" -- "${esc(b)}" [penwidth=${(0.35 + Math.min(wt, 8) * 0.22).toFixed(2)}];\n`;
  }
  s += '}\n';
  return { src: s, points: Object.keys(conceptBranch).length, edges: pairs.length, hubs };
}

{
  const net = networkSource(true);
  console.log(`  概念网络（印刷版）: ${net.points} 点 / ${net.edges} 边，枢纽标注 ${net.hubs.length} 个`);
  run('fig-network', net.src, ['-Ksfdp']);

  const full = networkSource(false);
  console.log(`  概念网络（全量）: ${full.points} 点 / ${full.edges} 边 → 交互页`);
  if (run('fig-network-full', full.src, ['-Ksfdp'], ['svg'])) {
    const fullSvg = path.join(OUT, 'fig-network-full.svg');
    writeInteractive(fullSvg, path.join(OUT, 'fig-network.html'), '概念网络（交互）');
    fs.unlinkSync(fullSvg);
  }
}

// ---------- 2. 分支 → 书目 树 ----------
{
  let s = 'digraph G {\n  graph [bgcolor="white", rankdir=LR, nodesep=0.22, ranksep=0.9];\n';
  s += `  node [shape=box, style="rounded,filled", penwidth=0, fontname="${CJK}", fontsize=13];\n  edge [color="#C9C9C9", arrowhead=none, penwidth=1.2];\n`;
  s += `  MATH [label="数学", shape=ellipse, fillcolor="#1B1B1B", fontcolor="white", fontsize=18, width=1.1];\n`;
  for (const b of cfg.branches) {
    const n = (b.books || []).length, m = (b.books || []).reduce((s2, x) => s2 + conceptsOf(x.title).length, 0);
    s += `  b_${b.id} [label="${esc(b.label)}  ${n} 本·${m} 概念", fillcolor="${COL[b.id] || '#DDDDDD'}", fontcolor="#1B1B1B", width=3.2];\n  MATH -> b_${b.id};\n`;
  }
  for (const b of books) s += `  bk_${b.key} [label="${esc(b.title)}", fillcolor="#EAF0F6", fontcolor="#20303F"];\n  b_${b.branchId} -> bk_${b.key};\n`;
  s += '}\n';
  run('fig-branches', s);
}

// ---------- 3. 书 ↔ 交叉主线 二部图 ----------
{
  const bridges = (cfg.crosslines.files || []).map(f => path.basename(f, '.md'));
  let s = 'digraph G {\n  graph [bgcolor="white", rankdir=LR, nodesep=0.2, ranksep=1.2];\n';
  s += `  node [shape=box, style="rounded,filled", penwidth=0, fontname="${CJK}", fontsize=12];\n  edge [color="#A9C0D6", penwidth=1.1];\n`;
  const used = new Set();
  for (const bl of cfg.bridgeLinks || []) used.add(`${bl.book}||${bl.bridge}`);
  for (const b of books) s += `  B_${b.key} [label="${esc(b.title)}", fillcolor="${COL[b.branchId] || '#DDD'}", fontcolor="#1B1B1B"];\n`;
  bridges.forEach((t, i) => { s += `  T_${i} [label="${esc(t)}", fillcolor="#F2F2F2", fontcolor="#20303F"];\n`; });
  for (const bl of cfg.bridgeLinks || []) if (B(bl.book)) s += `  B_${bl.book} -> T_${bl.bridge};\n`;
  function B(k) { return books.some(b => b.key === k); }
  s += '}\n';
  run('fig-bridges', s);
}

// ---------- 4. 五种视角星图 ----------
{
  const views = [
    ['分支', '有哪些领域？'], ['历史', '怎么长出来的？'], ['方法母题', '什么处处复用？'],
    ['抽象层次', '同一件事的不同高度'], ['应用', '谁在用它？'],
  ];
  let s = 'graph G {\n  graph [bgcolor="white", overlap=false, splines=true];\n';
  s += `  node [shape=box, style="rounded,filled", penwidth=0, fontname="${CJK}", fontsize=13];\n  edge [color="#C9C9C9", penwidth=1.6];\n`;
  s += `  C [label="数学", shape=ellipse, fillcolor="#1B1B1B", fontcolor="white", fontsize=20, width=1.3];\n`;
  const cs = ['#5B8FF9', '#6FA84A', '#C9A227', '#9673A6', '#E8A33D'];
  views.forEach((v, i) => { s += `  v${i} [label="${esc(v[0])}\\n${esc(v[1])}", fillcolor="${cs[i]}22", color="${cs[i]}", penwidth=1.4, fontcolor="#20303F"];\n  C -- v${i};\n`; });
  s += '}\n';
  run('fig-perspectives', s);
}