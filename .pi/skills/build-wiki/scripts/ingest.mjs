#!/usr/bin/env node
// ingest.mjs — 一条指令把新素材归位：清洗 → 按章拆分 → 归一化 → 登记两套索引 → 重建地图/插图 → 校验
// 机械步骤全自动；语义步骤（写导读页、提炼概念）仍由人补，脚本会把待办逐条列出来。
//
// 用法:
//   node ingest.mjs --in <文件|目录> --title <书名> [--key AT] [--branch alg]
//                   [--subject 数学] [--rawbranch 代数] [--split auto|thomas|axler|...|none]
//                   [--dry-run] [--force-map] [--no-figures] [--book] [--keep-thinking]
//
// 约定：raw/<学科>/<分支>/<书名>/<书名>-伴读.md + <书名>-第NN章-<章名>.md

import fs from 'fs';
import path from 'path';
import { execFileSync } from 'child_process';
import { fileURLToPath } from 'url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = {};
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a.startsWith('--')) args[a.slice(2)] = process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[++i] : true;
}

const VAULT = path.resolve(args.vault || process.cwd());
const DRY = !!args['dry-run'];
const PREPARED = !!args.prepared;
const TITLE = args.title;
const SUBJECT = args.subject || '数学';
const SPLIT = args.split || 'auto';

const USAGE = `用法: node ingest.mjs --in <文件|目录> --title <书名> [--key AT] [--branch alg]
      [--subject 数学] [--rawbranch 代数] [--split auto|thomas|axler|milnor|takagi|artin|klein|none]
      [--prepared] [--dry-run] [--force-map] [--no-figures] [--book] [--keep-thinking]

  --prepared  输入已是整理好的章节 md（pdf-prep.py / pdf-merge.py 产物），
              跳过对话清洗与按章拆分，直接登记索引与地图。`;

if (!TITLE || !args.in) { console.error(USAGE); process.exit(1); }
const IN = path.resolve(VAULT, args.in);
if (!fs.existsSync(IN)) { console.error('输入不存在:', IN); process.exit(1); }

const CONFIG = path.join(VAULT, '.pi/skills/build-wiki/map.config.json');
const cfg = JSON.parse(fs.readFileSync(CONFIG, 'utf8'));

// ---------- 分支解析 ----------
const branchKey = args.branch || '';
let branch = cfg.branches.find(b => b.id === branchKey || b.label === branchKey);
if (!branch && branchKey) branch = cfg.branches.find(b => b.label.includes(branchKey) || b.id.includes(branchKey));
if (!branch && !branchKey && cfg.branches.length === 1) branch = cfg.branches[0];
if (!branch) {
  console.error(`无法确定分支。可用分支:\n  ${cfg.branches.map(b => `${b.id}（${b.label}）`).join('\n  ')}`);
  console.error('请用 --branch <id> 指定。');
  process.exit(1);
}

// ---------- raw 目录名：优先复用已有目录，避免同义目录分裂 ----------
const RAW_ALIAS = { base: '基础', alg: '代数', ana: '分析', geo: '几何与拓扑', elem: '初等数学', prob: '概率统计', disc: '离散数学', num: '数值与计算', app: '应用' };
const subjectDir = path.join(VAULT, 'raw', SUBJECT);
const existingDirs = fs.existsSync(subjectDir) ? fs.readdirSync(subjectDir, { withFileTypes: true }).filter(d => d.isDirectory()).map(d => d.name) : [];
const rawBranch = args.rawbranch
  || existingDirs.find(d => d === branch.label)
  || existingDirs.find(d => branch.label.includes(d) || d.includes(branch.label))
  || RAW_ALIAS[branch.id]
  || branch.label;

const bookDir = path.join(subjectDir, rawBranch, TITLE);
const MONO = path.join(bookDir, `${TITLE}-伴读.md`);
const rel = p => path.relative(VAULT, p).split(path.sep).join('/');

console.log('─'.repeat(64));
console.log(`素材   ${rel(IN)}`);
console.log(`书名   ${TITLE}   →   分支 ${branch.id}（${branch.label}）`);
console.log(`raw    ${rel(bookDir)}`);
console.log(`拆分   ${SPLIT}`);
console.log('─'.repeat(64));
if (DRY) {
  console.log('[dry-run] 只打印计划，不写任何文件。');
  process.exit(0);
}

// ---------- 工具 ----------
const run = (script, argv) => {
  const file = path.join(HERE, script);
  execFileSync(process.execPath, [file, ...argv], { cwd: VAULT, stdio: 'inherit' });
};
const step = n => console.log(`\n▶ ${n}`);

// 在某个二级标题段落末尾插入一段内容；找不到标题就追加到文件末尾
function insertAtSectionEnd(text, headingRe, block) {
  const lines = text.split('\n');
  const start = lines.findIndex(l => headingRe.test(l));
  if (start === -1) return text.replace(/\s*$/, '') + '\n\n' + block.trimEnd() + '\n';
  let end = lines.findIndex((l, i) => i > start && /^##\s/.test(l));
  if (end === -1) end = lines.length;
  let ins = end;
  while (ins > start + 1 && lines[ins - 1].trim() === '') ins--;
  const before = lines.slice(0, ins);
  const tail = lines.slice(ins);
  while (tail.length && tail[0].trim() === '') tail.shift();
  const blankBefore = before.length && before[before.length - 1].trim() !== '' ? [''] : [];
  return [...before, ...blankBefore, ...block.trimEnd().split('\n'), '', ...tail].join('\n');
}

// 在 map.config 的某个分支 books 数组里追加一行书目对象（保持原有手写排版）
function insertBook(text, branchId, entryLine) {
  const lines = text.split('\n');
  const bi = lines.findIndex(l => l.includes(`"id": "${branchId}"`));
  if (bi < 0) return null;
  let i = bi;
  while (i < lines.length && !/"books"\s*:\s*\[/.test(lines[i])) i++;
  if (i >= lines.length) return null;
  const indent = lines[i].match(/^\s*/)[0];
  const itemIndent = indent + '  ';
  if (/\[\s*\]/.test(lines[i])) {
    lines[i] = `${indent}"books": [\n${itemIndent}${entryLine}\n${indent}],`;
    return lines.join('\n');
  }
  let j = i + 1;
  while (j < lines.length && lines[j].trim() !== '],') j++;
  if (j >= lines.length) return null;
  let k = j - 1;
  while (k > i && lines[k].trim() === '') k--;
  if (!lines[k].trimEnd().endsWith(',')) lines[k] = lines[k].trimEnd() + ',';
  lines.splice(j, 0, `${itemIndent}${entryLine}`);
  return lines.join('\n');
}

const todos = [];

// ---------- 1. 清洗：对话导出 → 单体伴读 ----------
step(PREPARED ? '1/7 收纳已整理的章节文件' : '1/7 清洗与去重');
fs.mkdirSync(bookDir, { recursive: true });
if (PREPARED) {
  // 输入是 pdf-prep/pdf-merge 产出的章节 md：直接落到 raw/<学科>/<分支>/<书名>/
  const isDir = fs.statSync(IN).isDirectory();
  const srcDir = isDir ? IN : path.dirname(IN);
  const files = (isDir ? fs.readdirSync(IN) : [path.basename(IN)]).filter(f => f.endsWith('.md'));
  if (!files.length) { console.error('输入目录里没有 md 文件'); process.exit(1); }
  let copied = 0;
  for (const f of files) {
    const src = path.join(srcDir, f);
    const dst = path.join(bookDir, f);
    if (path.resolve(src) === path.resolve(dst)) continue;
    fs.copyFileSync(src, dst);
    copied++;
  }
  console.log(`  ${files.length} 个章节文件 → ${rel(bookDir)}（新拷贝 ${copied}）`);
  // 生成伴读索引（split-raw 的等价物，供 素材索引/地图引用）
  const chs = files.filter(f => f.startsWith(`${TITLE}-第`) || f.startsWith(`${TITLE}-附录`)).sort();
  const lines = chs.map(f => {
    const stem = f.replace(/\.md$/, '');
    const m = stem.match(/第(\d+)章-(.+)$/);
    return `- [[${stem}]] — ${m ? `第${m[1]}章 ${m[2]}` : stem}`;
  });
  const toc = `# ${TITLE} 伴读索引\n\n> 来源：PDF 按章整理（pdf-prep.py / pdf-merge.py）。共 ${chs.length} 章。\n\n${lines.join('\n')}\n`;
  fs.writeFileSync(MONO, toc, 'utf8');
  console.log(`  伴读索引 ${rel(MONO)}：${chs.length} 章`);
} else if (path.resolve(IN) === path.resolve(MONO)) {
  console.log('  输入即单体文件，跳过清洗');
} else {
  run('clean-and-dedupe.mjs', ['--in', IN, '--out', MONO, ...(args['keep-thinking'] ? ['--keep-thinking'] : [])]);
}
const monoText = fs.existsSync(MONO) ? fs.readFileSync(MONO, 'utf8') : '';
const turns = (monoText.match(/^##\s*回答\s*\d+/gm) || []).length;
if (!PREPARED && !turns) {
  console.error('清洗后没有识别到任何问答轮次，已停止。请检查导出格式，或用 --user/--assistant 正则另跑 clean-and-dedupe。');
  process.exit(1);
}
console.log(`  单体 ${rel(MONO)}：${PREPARED ? '章节索引（无对话轮次）' : `${turns} 轮`}`);

// ---------- 2. 拆分 ----------
step('2/7 按章拆分');
let chapters = [];
if (PREPARED) {
  chapters = fs.readdirSync(bookDir).filter(f => f.startsWith(`${TITLE}-第`) || f.startsWith(`${TITLE}-附录`));
  console.log(`  跳过拆分（--prepared），沿用已有 ${chapters.length} 个章节文件`);
} else if (SPLIT === 'none') {
  console.log('  跳过拆分（--split none）');
} else {
  if (SPLIT === 'auto') run('split-raw.mjs', ['--in', MONO, '--outdir', bookDir, '--book', 'auto', '--prefix', TITLE, '--dry-run']);
  run('split-raw.mjs', ['--in', MONO, '--outdir', bookDir, '--book', SPLIT, '--prefix', TITLE, '--toc', MONO]);
  chapters = fs.readdirSync(bookDir).filter(f => f.startsWith(`${TITLE}-第`) || f.startsWith(`${TITLE}-附录`));
  console.log(`  章节 ${chapters.length} 个`);
  if (SPLIT === 'auto') {
    todos.push('auto 预设只认「第 N 章 / Chapter N / 附录 X」标题行：若章名缺失或分节不准，改用专用 preset（split-raw.mjs 的 PRESETS）重拆。');
  }
}

// ---------- 3. 归一化 ----------
step('3/7 归一化章节正文');
run('normalize-raw.mjs', ['--dir', bookDir]);

// ---------- 4. 素材索引 ----------
step('4/7 登记 raw/素材索引.md');
{
  const idxPath = path.join(VAULT, 'raw/素材索引.md');
  const text = fs.readFileSync(idxPath, 'utf8');
  if (text.includes(`[[${TITLE}-伴读]]`)) {
    console.log('  已存在该书条目，跳过');
  } else {
    const toc = fs.readFileSync(MONO, 'utf8');
    const chs = [...toc.matchAll(/^- \[\[([^\]|]+)\|([^\]]*)\]\]（(\d+) 轮）/gm)];
    const rounds = chs.reduce((a, m) => a + Number(m[3]), 0);
    const chLinks = PREPARED
      ? [...toc.matchAll(/^- \[\[([^\]|]+)\]\] — ([^（\n]*)$/gm)].map(m => ({ name: m[1], title: m[2].trim() }))
      : chs.map(m => ({ name: m[1], title: m[2] }));
    const block = chLinks.length
      ? [
        PREPARED
          ? `[[${TITLE}-伴读]] — ${TITLE} 原文按章整理（${chLinks.length} 章，PDF 转录）`
          : `[[${TITLE}-伴读]] — ${TITLE} 逐节精读（${chs.length} 章，${rounds} 轮）`,
        '',
        ...(() => {
          const out = [];
          const links = chLinks.map(x => `[[${x.name}]]`);
          for (let i = 0; i < links.length; i += 8) out.push('- ' + links.slice(i, i + 8).join(' · '));
          return out;
        })(),
      ].join('\n')
      : `[[${TITLE}-伴读]] — ${TITLE}（未按章拆分，${turns} 轮）`;
    const heading = new RegExp(`^##\\s*${SUBJECT}\\s*/\\s*${rawBranch.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*$`);
    fs.writeFileSync(idxPath, insertAtSectionEnd(text, heading, block), 'utf8');
    console.log(`  写入「${SUBJECT} / ${rawBranch}」段：${chLinks.length} 章${PREPARED ? '' : ` ${rounds} 轮`}`);
  }
}

// ---------- 5. 知识索引 + 地图登记 ----------
step('5/7 登记 wiki/知识索引.md 与地图配置');
{
  const kiPath = path.join(VAULT, 'wiki/知识索引.md');
  const text = fs.readFileSync(kiPath, 'utf8');
  if (text.includes(`（[[${TITLE}]]）`)) {
    console.log('  知识索引已有该书段落，跳过');
  } else {
    const block = `## ${branch.label}（[[${TITLE}]]）\n\n> 概念待补：从章节提炼后填入 [[概念页]]；这一行决定该书在概念网络里的落点。`;
    fs.writeFileSync(kiPath, text.replace(/\s*$/, '') + '\n\n' + block + '\n', 'utf8');
    console.log(`  追加「## ${branch.label}（[[${TITLE}]]）」`);
    todos.push(`填 wiki/知识索引.md 的「${branch.label}（[[${TITLE}]]）」段：提炼概念 → 建 wiki/概念/ 页（图上的节点来自这里）。`);
  }

  const guide = `wiki/主题/${TITLE}-导读.md`;
  const guideExists = fs.existsSync(path.join(VAULT, guide));
  if (!args.key) {
    console.log('  缺 --key（地图节点需 ASCII 短键），跳过 map.config 登记');
    todos.push(`确定地图短键后重跑本步，或手工在 map.config.json 的 ${branch.id} 分支加该书（key/title/导读/伴读）。`);
  } else if (!guideExists && !args['force-map']) {
    console.log(`  缺 ${guide}，跳过 map.config 登记（避免地图出现断链）`);
    todos.push(`写 ${guide}，然后重跑本步或直接 node update-map.mjs（--force-map 可先登记后补页）。`);
  } else {
    const cfgText = fs.readFileSync(CONFIG, 'utf8');
    if (cfgText.includes(`"key": "${args.key}"`) || cfgText.includes(`"title": "${TITLE}"`)) {
      console.log('  map.config 已有该书，跳过');
    } else {
      const entry = `{ "key": "${args.key}", "title": "${TITLE}", "导读": "${guide}", "伴读": "${rel(MONO)}" }`;
      const next = insertBook(cfgText, branch.id, entry);
      if (!next) {
        console.error('  定位 books 数组失败，未改 map.config');
        todos.push(`手工在 map.config.json 的 ${branch.id} 分支加：${entry}`);
      } else {
        JSON.parse(next);
        fs.writeFileSync(CONFIG, next, 'utf8');
        console.log(`  map.config ${branch.id} 分支新增 ${args.key}（${TITLE}）`);
      }
    }
  }
}

// ---------- 6. 重建地图与插图 ----------
step('6/7 重建地图与插图');
run('update-map.mjs', ['--vault', '.']);
if (!args['no-figures']) run('build-figures.mjs', ['--vault', '.']);

// ---------- 7. 校验 ----------
step('7/7 校验 wikilink');
run('validate.mjs', ['.']);

// ---------- 可选：编译书稿 ----------
if (args.book) {
  step('附：编译书稿');
  run('build-book.mjs', ['--vault', '.']);
}

console.log('\n' + '─'.repeat(64));
console.log('机械步骤完成。待人工（语义层，脚本不代劳）：');
for (const t of todos) console.log('  □ ' + t);
console.log('─'.repeat(64));