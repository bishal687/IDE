import express, { type Request, type Response } from 'express';
import { execFile, spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import {
  isLocalEndpointUrl,
  parseDiagnostics,
  redactSecrets,
} from './client/src/utils/workspaceSecurity.ts';

const execFileAsync = promisify(execFile);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WORKSPACE_ROOT = path.resolve(__dirname);
const PORT = Number(process.env.PORT) || 3000;
const HOST = '0.0.0.0';

interface AuditLogEntry {
  id: string;
  timestamp: string;
  action: string;
  target: string;
  ok: boolean;
  detail: string;
}

const AUDIT_LOGS: AuditLogEntry[] = [];
const ACTIVE_CHAT_REQUESTS = new Map<string, AbortController>();

function recordAudit(action: string, target: string, ok: boolean, detail: string) {
  const safeDetail = redactSecrets(detail).text.slice(0, 400);
  AUDIT_LOGS.unshift({
    id: `aud-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    timestamp: new Date().toISOString(),
    action,
    target: redactSecrets(target).text.slice(0, 180),
    ok,
    detail: safeDetail,
  });
  if (AUDIT_LOGS.length > 200) AUDIT_LOGS.length = 200;
}

const IGNORED_DIRS = new Set([
  'node_modules',
  '.git',
  'dist',
  '__pycache__',
  '.pytest_cache',
  '.ruff_cache',
  '.venv',
  'venv',
  '.aura',
]);

interface TreeEntry {
  name: string;
  path: string;
  type: 'dir' | 'file';
  size?: number;
  children?: TreeEntry[];
}

interface SearchHit {
  path: string;
  line: number;
  text: string;
}

interface BackupSnapshot {
  path: string;
  existed: boolean;
  previousContent: string;
}

function normalizeOllamaBase(raw?: unknown): string {
  const fallback = process.env.OLLAMA_BASE_URL || 'http://127.0.0.1:11434';
  const candidate = typeof raw === 'string' && raw.trim() ? raw.trim() : fallback;
  try {
    const u = new URL(candidate);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return 'http://127.0.0.1:11434';
    return u.toString().replace(/\/+$/, '').replace(/\/v1$/i, '');
  } catch {
    return 'http://127.0.0.1:11434';
  }
}

function resolveInsideWorkspace(relPath: string): string | null {
  const cleaned = relPath.replace(/^[/\\]+/, '');
  if (!cleaned || cleaned === '.') return WORKSPACE_ROOT;
  const resolved = path.resolve(WORKSPACE_ROOT, cleaned);
  if (resolved !== WORKSPACE_ROOT && !resolved.startsWith(WORKSPACE_ROOT + path.sep)) {
    return null;
  }
  return resolved;
}

function toRelWorkspace(absPath: string): string {
  return path.relative(WORKSPACE_ROOT, absPath).replace(/\\/g, '/');
}

async function buildTree(dir: string, relBase = '', depth = 0): Promise<TreeEntry[]> {
  if (depth > 5) return [];
  let dirents;
  try {
    dirents = await fs.readdir(dir, { withFileTypes: true });
  } catch {
    return [];
  }
  const sorted = dirents.sort((a, b) => {
    if (a.isDirectory() !== b.isDirectory()) return a.isDirectory() ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
  const entries: TreeEntry[] = [];
  for (const d of sorted) {
    if (d.name.startsWith('.') && !['.env.example', '.kilorules', '.kilocode'].includes(d.name)) {
      continue;
    }
    if (d.isDirectory() && IGNORED_DIRS.has(d.name)) continue;
    const rel = relBase ? `${relBase}/${d.name}` : d.name;
    const full = path.join(dir, d.name);
    if (d.isDirectory()) {
      entries.push({
        name: d.name,
        path: rel,
        type: 'dir',
        children: await buildTree(full, rel, depth + 1),
      });
    } else if (d.isFile()) {
      let size = 0;
      try {
        size = (await fs.stat(full)).size;
      } catch {
        size = 0;
      }
      entries.push({ name: d.name, path: rel, type: 'file', size });
    }
  }
  return entries;
}

async function searchWorkspace(query: string, maxHits = 80): Promise<SearchHit[]> {
  const needle = query.trim().toLowerCase();
  if (!needle) return [];
  const hits: SearchHit[] = [];

  async function walk(dir: string) {
    if (hits.length >= maxHits) return;
    let dirents;
    try {
      dirents = await fs.readdir(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const d of dirents) {
      if (hits.length >= maxHits) return;
      if (d.name.startsWith('.') && !['.env.example', '.kilorules', '.kilocode'].includes(d.name)) {
        continue;
      }
      if (d.isDirectory()) {
        if (!IGNORED_DIRS.has(d.name)) {
          await walk(path.join(dir, d.name));
        }
        continue;
      }
      if (!d.isFile()) continue;
      if (/\.(png|jpg|jpeg|gif|webp|ico|svg|woff2?|ttf|sqlite|db|pyc)$/i.test(d.name)) continue;
      const full = path.join(dir, d.name);
      try {
        const st = await fs.stat(full);
        if (st.size > 256 * 1024) continue;
        const content = await fs.readFile(full, 'utf-8');
        const lines = content.split(/\r?\n/);
        for (let i = 0; i < lines.length; i++) {
          if (lines[i].toLowerCase().includes(needle)) {
            hits.push({
              path: toRelWorkspace(full),
              line: i + 1,
              text: lines[i].trim().slice(0, 160),
            });
            if (hits.length >= maxHits) return;
          }
        }
      } catch {
        // Ignore unreadable file
      }
    }
  }

  await walk(WORKSPACE_ROOT);
  return hits;
}

async function runGit(args: string[]): Promise<{ ok: boolean; stdout: string; stderr: string }> {
  try {
    const { stdout, stderr } = await execFileAsync('git', args, {
      cwd: WORKSPACE_ROOT,
      timeout: 10000,
      maxBuffer: 2 * 1024 * 1024,
    });
    return { ok: true, stdout, stderr };
  } catch (err) {
    const e = err as { stdout?: string; stderr?: string; message?: string };
    return { ok: false, stdout: e.stdout || '', stderr: e.stderr || e.message || 'git failed' };
  }
}

function stripJsonComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:\\])\/\/.*$/gm, '$1');
}

async function readJsonSafe(filePath: string): Promise<Record<string, unknown> | null> {
  try {
    const raw = await fs.readFile(filePath, 'utf-8');
    const clean = filePath.endsWith('.jsonc') ? stripJsonComments(raw) : raw;
    const parsed = JSON.parse(clean || '{}');
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

async function resolveKiloPath(scope: 'global' | 'project'): Promise<string> {
  if (scope === 'project') {
    const candidates = [
      path.join(WORKSPACE_ROOT, '.kilocode', 'kilo.json'),
      path.join(WORKSPACE_ROOT, '.kilocode', 'kilo.jsonc'),
      path.join(WORKSPACE_ROOT, 'kilo.json'),
      path.join(WORKSPACE_ROOT, 'kilo.jsonc'),
    ];
    for (const c of candidates) {
      try {
        await fs.access(c);
        return c;
      } catch {
        // try next
      }
    }
    try {
      const st = await fs.stat(path.join(WORKSPACE_ROOT, '.kilocode'));
      if (st.isDirectory()) return path.join(WORKSPACE_ROOT, '.kilocode', 'kilo.json');
    } catch {
      // fallback
    }
    return path.join(WORKSPACE_ROOT, 'kilo.json');
  }

  const base = path.join(os.homedir(), '.config', 'kilo');
  const jsonPath = path.join(base, 'kilo.json');
  const jsoncPath = path.join(base, 'kilo.jsonc');
  try {
    await fs.access(jsonPath);
    return jsonPath;
  } catch {
    try {
      await fs.access(jsoncPath);
      return jsoncPath;
    } catch {
      return jsonPath;
    }
  }
}

async function saveKiloConfig(
  cfgPath: string,
  data: Record<string, unknown>,
  allowSidecarForJsonc: boolean
): Promise<{ path: string; backupPath: string | null; warnings: string[] }> {
  let target = cfgPath;
  const warnings: string[] = [];
  if (cfgPath.toLowerCase().endsWith('.jsonc')) {
    if (!allowSidecarForJsonc) {
      throw new Error('Existing config is JSONC. Confirm JSON sidecar creation to avoid modifying JSONC.');
    }
    target = cfgPath.replace(/\.jsonc$/i, '.json');
    warnings.push(`Preserved ${cfgPath} untouched; wrote JSON sidecar to ${target}.`);
  }
  await fs.mkdir(path.dirname(target), { recursive: true });
  let backupPath: string | null = null;
  try {
    await fs.access(target);
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    backupPath = `${target}.bak.${stamp}`;
    await fs.copyFile(target, backupPath);
  } catch {
    // New file
  }
  const tmp = `${target}.tmp.${Date.now()}`;
  await fs.writeFile(tmp, JSON.stringify(data, null, 2) + '\n', 'utf-8');
  await fs.rename(tmp, target);
  return { path: target, backupPath, warnings };
}

async function fetchJsonWithTimeout(url: string, timeoutMs = 2500): Promise<Record<string, unknown> | null> {
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return null;
    const data = await res.json();
    return data && typeof data === 'object' ? (data as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

async function discoverKiloRules(): Promise<
  Array<{ scope: string; name: string; path: string; relPath: string; preview: string; content: string }>
> {
  const candidates: Array<{ scope: string; filePath: string }> = [
    { scope: 'project', filePath: path.join(WORKSPACE_ROOT, '.kilorules') },
    { scope: 'project', filePath: path.join(WORKSPACE_ROOT, 'AGENTS.md') },
    { scope: 'global', filePath: path.join(os.homedir(), '.config', 'kilo', 'AGENTS.md') },
  ];
  for (const [scope, dirPath] of [
    ['project', path.join(WORKSPACE_ROOT, '.kilocode', 'rules')],
    ['global', path.join(os.homedir(), '.config', 'kilo', 'rules')],
  ] as const) {
    try {
      const files = await fs.readdir(dirPath);
      for (const f of files.sort()) {
        if (f.endsWith('.md')) {
          candidates.push({ scope, filePath: path.join(dirPath, f) });
        }
      }
    } catch {
      // Absent
    }
  }
  const found: Array<{
    scope: string;
    name: string;
    path: string;
    relPath: string;
    preview: string;
    content: string;
  }> = [];
  for (const item of candidates) {
    try {
      const st = await fs.stat(item.filePath);
      if (!st.isFile()) continue;
      const content = await fs.readFile(item.filePath, 'utf-8');
      const firstLine = content.split(/\r?\n/).find((l) => l.trim())?.trim() ?? '';
      found.push({
        scope: item.scope,
        name: path.basename(item.filePath),
        path: item.filePath,
        relPath: item.scope === 'project' ? toRelWorkspace(item.filePath) : item.filePath,
        preview: firstLine.slice(0, 120),
        content: content.slice(0, 8000),
      });
    } catch {
      // Absent
    }
  }
  return found;
}

async function discoverKiloSkills(): Promise<
  Array<{ scope: 'project' | 'global'; name: string; description: string; path: string; relPath: string }>
> {
  const roots: Array<{ scope: 'project' | 'global'; dirPath: string }> = [
    { scope: 'project', dirPath: path.join(WORKSPACE_ROOT, '.kilocode', 'skills') },
    { scope: 'project', dirPath: path.join(WORKSPACE_ROOT, '.agents', 'skills') },
    { scope: 'global', dirPath: path.join(os.homedir(), '.config', 'kilo', 'skills') },
  ];
  const skills: Array<{
    scope: 'project' | 'global';
    name: string;
    description: string;
    path: string;
    relPath: string;
  }> = [];
  const seen = new Set<string>();

  for (const root of roots) {
    try {
      const entries = await fs.readdir(root.dirPath, { withFileTypes: true });
      for (const entry of entries.sort((a, b) => a.name.localeCompare(b.name))) {
        if (!entry.isDirectory()) continue;
        const skillMd = path.join(root.dirPath, entry.name, 'SKILL.md');
        if (seen.has(skillMd)) continue;
        try {
          const raw = await fs.readFile(skillMd, 'utf-8');
          seen.add(skillMd);
          let name = entry.name;
          let description = '';
          const fmMatch = raw.match(/^---\s*\r?\n([\s\S]*?)\r?\n---/);
          if (fmMatch) {
            const nameMatch = fmMatch[1].match(/^name:\s*(.+)$/m);
            const descMatch = fmMatch[1].match(/^description:\s*(.+)$/m);
            if (nameMatch) name = nameMatch[1].trim().replace(/^["']|["']$/g, '');
            if (descMatch) description = descMatch[1].trim().replace(/^["']|["']$/g, '');
          }
          if (!description) {
            description =
              raw
                .replace(/^---[\s\S]*?---/, '')
                .split(/\r?\n/)
                .find((l) => l.trim() && !l.trim().startsWith('#'))
                ?.trim() || '';
          }
          skills.push({
            scope: root.scope,
            name,
            description: description.slice(0, 180),
            path: skillMd,
            relPath: root.scope === 'project' ? toRelWorkspace(skillMd) : skillMd,
          });
        } catch {
          // Skip directory without SKILL.md
        }
      }
    } catch {
      // Directory absent
    }
  }
  return skills;
}

interface CatalogProfileSpec {
  id: string;
  label: string;
  family: string;
  parameterBillions: number;
  diskGb: number;
  ramGbMin: number;
  vramGbMin: number;
  contextLength: number;
  outputLimit: number;
  toolCalling: 'candidate' | 'limited' | 'none';
  intendedUse: string;
  notes: string;
  recommendedRoles: Array<'coding_agent' | 'fast_assistant' | 'code_review' | 'prompt_enhancement' | 'documentation'>;
  default?: boolean;
}

const CURATED_MODEL_CATALOG: CatalogProfileSpec[] = [
  {
    id: 'qwen3-coder:30b',
    label: 'Qwen3 Coder 30B (Kilo recommended)',
    family: 'qwen3-coder',
    parameterBillions: 30,
    diskGb: 18,
    ramGbMin: 32,
    vramGbMin: 24,
    contextLength: 32768,
    outputLimit: 8192,
    toolCalling: 'candidate',
    intendedUse: 'Primary coding agent candidate for large repos and multi-step tool use.',
    notes: 'High-capability open coding model; validate tool calling on target hardware.',
    recommendedRoles: ['coding_agent', 'code_review'],
  },
  {
    id: 'devstral:24b',
    label: 'Devstral 24B (agent alternative)',
    family: 'devstral',
    parameterBillions: 24,
    diskGb: 14,
    ramGbMin: 32,
    vramGbMin: 20,
    contextLength: 32768,
    outputLimit: 8192,
    toolCalling: 'candidate',
    intendedUse: 'Strong software engineering agent alternative for tool loops.',
    notes: 'Verify tool-calling reliability before making it default.',
    recommendedRoles: ['coding_agent'],
  },
  {
    id: 'qwen2.5-coder:14b',
    label: 'Qwen2.5 Coder 14B',
    family: 'qwen2.5-coder',
    parameterBillions: 14,
    diskGb: 9,
    ramGbMin: 20,
    vramGbMin: 12,
    contextLength: 32768,
    outputLimit: 8192,
    toolCalling: 'candidate',
    intendedUse: 'Balanced mid-size coding agent for 16–24 GB VRAM machines.',
    notes: 'Sweet spot for multi-file edits and local tool calling.',
    recommendedRoles: ['coding_agent', 'code_review'],
  },
  {
    id: 'qwen2.5-coder:7b',
    label: 'Qwen2.5 Coder 7B (default free)',
    family: 'qwen2.5-coder',
    parameterBillions: 7,
    diskGb: 5,
    ramGbMin: 16,
    vramGbMin: 8,
    contextLength: 32768,
    outputLimit: 4096,
    toolCalling: 'limited',
    intendedUse: 'Practical default local coding model for 8 GB VRAM / 16 GB RAM hosts.',
    notes: 'Fast everyday local coding; run tool validation before autonomous loops.',
    recommendedRoles: ['coding_agent', 'fast_assistant'],
    default: true,
  },
  {
    id: 'qwen2.5-coder:3b',
    label: 'Qwen2.5 Coder 3B (fast)',
    family: 'qwen2.5-coder',
    parameterBillions: 3,
    diskGb: 2.5,
    ramGbMin: 8,
    vramGbMin: 4,
    contextLength: 32768,
    outputLimit: 4096,
    toolCalling: 'limited',
    intendedUse: 'Low-latency assistant for quick Q&A, explanations, and prompt refinement.',
    notes: 'Runs quickly even on modest laptops or CPU fallback.',
    recommendedRoles: ['fast_assistant', 'prompt_enhancement'],
  },
  {
    id: 'qwen2.5-coder:1.5b',
    label: 'Qwen2.5 Coder 1.5B (ultra-fast)',
    family: 'qwen2.5-coder',
    parameterBillions: 1.5,
    diskGb: 1.1,
    ramGbMin: 4,
    vramGbMin: 2,
    contextLength: 32768,
    outputLimit: 2048,
    toolCalling: 'limited',
    intendedUse: 'Instant prompt enhancement and ultra-fast inline answers.',
    notes: 'Minimal footprint; assign to Prompt Enhancement for snappy workflow.',
    recommendedRoles: ['prompt_enhancement', 'fast_assistant'],
  },
  {
    id: 'deepseek-r1:8b',
    label: 'DeepSeek R1 8B (reasoning)',
    family: 'deepseek-r1',
    parameterBillions: 8,
    diskGb: 5,
    ramGbMin: 16,
    vramGbMin: 8,
    contextLength: 32768,
    outputLimit: 8192,
    toolCalling: 'limited',
    intendedUse: 'Structured architecture planning, debugging analysis, and code review.',
    notes: 'Emits reasoning trace; pair with Plan, Ask, or Code Review modes.',
    recommendedRoles: ['code_review', 'documentation'],
  },
  {
    id: 'codestral:22b',
    label: 'Codestral 22B',
    family: 'codestral',
    parameterBillions: 22,
    diskGb: 13,
    ramGbMin: 24,
    vramGbMin: 16,
    contextLength: 32768,
    outputLimit: 8192,
    toolCalling: 'candidate',
    intendedUse: 'High-precision code generation, refactoring, and review.',
    notes: 'Strong code synthesis on 16+ GB VRAM.',
    recommendedRoles: ['code_review', 'documentation'],
  },
  {
    id: 'llama3.2:3b',
    label: 'Llama 3.2 3B',
    family: 'llama3.2',
    parameterBillions: 3,
    diskGb: 2,
    ramGbMin: 8,
    vramGbMin: 4,
    contextLength: 128000,
    outputLimit: 4096,
    toolCalling: 'limited',
    intendedUse: 'Lightweight 128k context general & documentation helper.',
    notes: 'Long context window with very low memory footprint.',
    recommendedRoles: ['fast_assistant', 'documentation'],
  },
  {
    id: 'nomic-embed-text',
    label: 'Nomic Embed Text (embeddings)',
    family: 'nomic-bert',
    parameterBillions: 0.14,
    diskGb: 0.3,
    ramGbMin: 2,
    vramGbMin: 1,
    contextLength: 8192,
    outputLimit: 0,
    toolCalling: 'none',
    intendedUse: 'Local semantic embeddings (/api/embed) for codebase retrieval.',
    notes: 'Dedicated embedding model; not used for chat completions.',
    recommendedRoles: ['documentation'],
  },
];

async function detectHardwareSnapshot() {
  const cpus = os.cpus();
  const cpuModel = cpus[0]?.model?.trim() || os.arch();
  const ramTotalBytes = os.totalmem() || null;
  const ramFreeBytes = os.freemem() || null;
  let diskFreeBytes: number | null = null;
  try {
    const stat = await fs.statfs(WORKSPACE_ROOT);
    diskFreeBytes = Number(stat.bavail) * Number(stat.bsize);
  } catch {
    diskFreeBytes = null;
  }

  const gpus: Array<{ name: string; vramBytes: number | null; vendor: string }> = [];
  const notes: string[] = [];
  try {
    const { stdout } = await execFileAsync(
      'nvidia-smi',
      ['--query-gpu=name,memory.total', '--format=csv,noheader,nounits'],
      { timeout: 2500 }
    );
    for (const line of stdout.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      const [rawName, rawMem] = trimmed.split(',').map((s) => s.trim());
      const mb = Number(rawMem);
      gpus.push({
        name: rawName || 'NVIDIA GPU',
        vramBytes: Number.isFinite(mb) && mb > 0 ? Math.round(mb * 1024 * 1024) : null,
        vendor: 'NVIDIA',
      });
    }
  } catch {
    // No nvidia-smi available
  }

  let acceleration = 'cpu-or-unknown';
  if (gpus.some((g) => g.vendor === 'NVIDIA')) acceleration = 'cuda';
  else if (process.platform === 'darwin' && (process.arch === 'arm64' || os.arch() === 'arm64')) {
    acceleration = 'metal';
  }
  if (gpus.length === 0 && acceleration !== 'metal') {
    notes.push('No discrete GPU detected via nvidia-smi; Ollama may run on CPU/unified RAM.');
  }

  return {
    os: `${os.type()} ${os.release()} (${os.arch()})`,
    cpu: cpuModel,
    cpuCores: cpus.length || null,
    ramTotalBytes,
    ramFreeBytes,
    diskFreeBytes,
    gpus,
    gpuName: gpus[0]?.name || '',
    gpuVramBytes: gpus[0]?.vramBytes ?? null,
    acceleration,
    notes,
  };
}

function buildCatalogWithFit(
  hw: Awaited<ReturnType<typeof detectHardwareSnapshot>>,
  installedNames: Set<string>
) {
  const ramGb = hw.ramTotalBytes ? hw.ramTotalBytes / 1024 ** 3 : null;
  const diskGb = hw.diskFreeBytes ? hw.diskFreeBytes / 1024 ** 3 : null;
  const vramGb = hw.gpuVramBytes ? hw.gpuVramBytes / 1024 ** 3 : null;

  const list = CURATED_MODEL_CATALOG.map((p) => {
    const reasons: string[] = [];
    let fitStatus: 'compatible' | 'unknown' | 'too_heavy' = 'compatible';
    if (ramGb === null) {
      fitStatus = 'unknown';
      reasons.push('System RAM unknown');
    } else if (ramGb < p.ramGbMin) {
      fitStatus = 'too_heavy';
      reasons.push(`Needs ~${p.ramGbMin} GB RAM (detected ${ramGb.toFixed(1)} GB)`);
    }
    if (diskGb !== null && diskGb < p.diskGb + 4) {
      fitStatus = 'too_heavy';
      reasons.push(`Needs ~${p.diskGb} GB disk + headroom (${diskGb.toFixed(1)} GB free)`);
    }
    if (vramGb !== null && vramGb < p.vramGbMin) {
      reasons.push(`VRAM ${vramGb.toFixed(1)} GB below preferred ${p.vramGbMin} GB; CPU offload likely`);
    } else if (vramGb === null && p.vramGbMin >= 8) {
      reasons.push('Discrete GPU VRAM unavailable; CPU inference may be slower');
    }
    return {
      ...p,
      fitStatus,
      fitReasons: reasons,
      installed: installedNames.has(p.id) || installedNames.has(`${p.id}:latest`),
    };
  });

  const rank: Record<string, number> = { compatible: 0, unknown: 1, too_heavy: 2 };
  list.sort(
    (a, b) =>
      (rank[a.fitStatus] ?? 9) - (rank[b.fitStatus] ?? 9) ||
      (b.default ? 1 : 0) - (a.default ? 1 : 0) ||
      a.diskGb - b.diskGb
  );
  return list;
}

async function summarizeWorkspaceContext(rulesCount: number, mcpCount: number, skillsCount = 0) {
  let fileCount = 0;
  let dirCount = 0;
  let totalBytes = 0;
  const langMap = new Map<string, number>();
  const keyFiles: string[] = [];
  const candidateKeys = new Set([
    'README.md',
    'package.json',
    'pyproject.toml',
    'server.ts',
    'client/src/App.tsx',
    'src/aura/app.py',
    'src/aura/ui/main_window.py',
  ]);

  async function walk(dir: string, relBase: string, depth: number) {
    if (depth > 5 || fileCount > 1500) return;
    let dirents;
    try {
      dirents = await fs.readdir(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const d of dirents) {
      if (d.name.startsWith('.') && !['.env.example', '.kilorules', '.kilocode'].includes(d.name)) {
        continue;
      }
      if (d.isDirectory()) {
        if (IGNORED_DIRS.has(d.name)) continue;
        dirCount++;
        const nextRel = relBase ? `${relBase}/${d.name}` : d.name;
        await walk(path.join(dir, d.name), nextRel, depth + 1);
      } else if (d.isFile()) {
        fileCount++;
        const rel = relBase ? `${relBase}/${d.name}` : d.name;
        if (candidateKeys.has(rel)) keyFiles.push(rel);
        const ext = path.extname(d.name).toLowerCase() || '(no ext)';
        langMap.set(ext, (langMap.get(ext) || 0) + 1);
        try {
          totalBytes += (await fs.stat(path.join(dir, d.name))).size;
        } catch {
          // ignore
        }
      }
    }
  }

  await walk(WORKSPACE_ROOT, '', 0);
  const languages = Array.from(langMap.entries())
    .map(([ext, files]) => ({ ext, files }))
    .sort((a, b) => b.files - a.files)
    .slice(0, 8);

  return {
    rootName: path.basename(WORKSPACE_ROOT),
    fileCount,
    dirCount,
    totalBytes,
    languages,
    keyFiles: keyFiles.sort(),
    rulesCount,
    mcpCount,
    skillsCount,
  };
}

const VERIFY_PRESETS: Record<string, { label: string; bin: string; args: string[] }> = {
  tsc: { label: 'TypeScript Check', bin: 'npx', args: ['tsc', '--noEmit'] },
  lint: { label: 'NPM Lint', bin: 'npm', args: ['run', 'lint'] },
  build: { label: 'Vite Production Build', bin: 'npm', args: ['run', 'build'] },
  py_tests: {
    label: 'Python Unit Tests',
    bin: 'python3',
    args: ['-m', 'unittest', 'tests/unit/test_python_ide_upgrades.py', 'tests/unit/test_theme.py', '-v'],
  },
  git_status: { label: 'Git Status', bin: 'git', args: ['status', '--short', '-b'] },
  git_diff: { label: 'Git Diff Stat', bin: 'git', args: ['diff', '--stat'] },
};

const SAFE_COMMAND_BINS = new Set(['npm', 'npx', 'node', 'python3', 'pytest', 'git', 'ls', 'wc']);
const DISALLOWED_SHELL_CHARS = /[;|&><`$()\\]/;

async function executeSafeWorkspaceCheck(input: { preset?: string; command?: string }) {
  const started = Date.now();
  let bin = '';
  let args: string[] = [];
  let display = '';

  if (input.preset && VERIFY_PRESETS[input.preset]) {
    const p = VERIFY_PRESETS[input.preset];
    bin = p.bin;
    args = p.args;
    display = `${bin} ${args.join(' ')}`;
  } else if (input.command && input.command.trim()) {
    const raw = input.command.trim();
    if (DISALLOWED_SHELL_CHARS.test(raw)) {
      return {
        ok: false,
        command: raw,
        exitCode: 2,
        durationMs: 0,
        stdout: '',
        stderr: 'Blocked unsafe shell operators. Use plain binary + arguments (no ; | & > < $ `).',
      };
    }
    const parts = raw.split(/\s+/).filter(Boolean);
    bin = parts[0] || '';
    args = parts.slice(1);
    if (!SAFE_COMMAND_BINS.has(bin)) {
      return {
        ok: false,
        command: raw,
        exitCode: 2,
        durationMs: 0,
        stdout: '',
        stderr: `Binary "${bin}" is not in the safe dev runner allowlist (${Array.from(SAFE_COMMAND_BINS).join(', ')}).`,
      };
    }
    display = raw;
  } else {
    return {
      ok: false,
      command: '',
      exitCode: 2,
      durationMs: 0,
      stdout: '',
      stderr: 'Provide a valid preset or command.',
    };
  }

  try {
    const { stdout, stderr } = await execFileAsync(bin, args, {
      cwd: WORKSPACE_ROOT,
      timeout: 35000,
      maxBuffer: 4 * 1024 * 1024,
    });
    return {
      ok: true,
      command: display,
      exitCode: 0,
      durationMs: Date.now() - started,
      stdout: stdout.slice(0, 20000),
      stderr: stderr.slice(0, 8000),
    };
  } catch (err) {
    const e = err as { code?: number | string; stdout?: string; stderr?: string; message?: string };
    return {
      ok: false,
      command: display,
      exitCode: typeof e.code === 'number' ? e.code : 1,
      durationMs: Date.now() - started,
      stdout: (e.stdout || '').slice(0, 20000),
      stderr: (e.stderr || e.message || 'Command failed').slice(0, 8000),
    };
  }
}

async function detectKiloCli(): Promise<{
  installed: boolean;
  version: string | null;
  authStatus: string;
  acpSupported: boolean;
  models: string[];
  freeModels: string[];
  ollamaModels: string[];
  otherModels: string[];
}> {
  const probe = async (args: string[], timeout = 4000) => {
    try {
      const { stdout, stderr } = await execFileAsync('kilo', args, { timeout });
      return { ok: true, out: `${stdout}\n${stderr}`.trim() };
    } catch (err) {
      const e = err as { code?: string; stdout?: string; stderr?: string };
      return { ok: false, notFound: e.code === 'ENOENT', out: `${e.stdout || ''}\n${e.stderr || ''}`.trim() };
    }
  };

  const ver = await probe(['--version'], 3500);
  if (!ver.ok && ver.notFound) {
    return {
      installed: false,
      version: null,
      authStatus: 'not installed',
      acpSupported: false,
      models: [],
      freeModels: [],
      ollamaModels: [],
      otherModels: [],
    };
  }
  const versionLine = ver.out.split(/\r?\n/).find((l) => l.trim())?.trim() ?? (ver.ok ? 'detected' : null);

  const [auth, acpHelp, modelsRes] = await Promise.all([
    probe(['auth', 'status'], 3500),
    probe(['acp', '--help'], 3500),
    probe(['models'], 6000),
  ]);
  const authStatus = auth.ok && auth.out ? auth.out.split(/\r?\n/)[0].slice(0, 100) : 'unknown';
  const acpSupported = acpHelp.ok && acpHelp.out.includes('Agent Client Protocol');

  const models: string[] = [];
  if (modelsRes.ok && modelsRes.out) {
    for (const line of modelsRes.out.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (trimmed && !trimmed.toLowerCase().startsWith('available') && trimmed.includes('/')) {
        models.push(trimmed.split(/\s+/)[0]);
      }
    }
  }
  const uniqueModels = Array.from(new Set(models)).slice(0, 120);
  const freeModels = uniqueModels.filter((m) => m.toLowerCase().includes('free'));
  const ollamaModels = uniqueModels.filter((m) => m.startsWith('ollama/'));
  const otherModels = uniqueModels.filter((m) => !freeModels.includes(m) && !ollamaModels.includes(m));
  return {
    installed: Boolean(versionLine),
    version: versionLine,
    authStatus,
    acpSupported,
    models: uniqueModels,
    freeModels,
    ollamaModels,
    otherModels,
  };
}

function buildUnifiedPreview(filePath: string, beforeText: string, afterText: string): string {
  const beforeLines = beforeText.split(/\r?\n/);
  const afterLines = afterText.split(/\r?\n/);
  const lines: string[] = [`--- a/${filePath}`, `+++ b/${filePath}`];
  const maxLines = Math.max(beforeLines.length, afterLines.length);
  let shown = 0;
  for (let i = 0; i < maxLines && shown < 80; i++) {
    const b = beforeLines[i];
    const a = afterLines[i];
    if (b === a) continue;
    if (b !== undefined) {
      lines.push(`-${b}`);
      shown++;
    }
    if (a !== undefined) {
      lines.push(`+${a}`);
      shown++;
    }
  }
  if (lines.length === 2) {
    lines.push(' (no textual changes)');
  }
  return lines.join('\n');
}

const AGENT_TOOLS = [
  {
    type: 'function',
    function: {
      name: 'list_files',
      description: 'List files and directories under a relative workspace directory path (default ".").',
      parameters: {
        type: 'object',
        properties: {
          path: { type: 'string', description: 'Relative workspace path (e.g. "src/aura")' },
        },
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'read_file',
      description: 'Read a text file inside the workspace.',
      parameters: {
        type: 'object',
        properties: {
          path: { type: 'string', description: 'Relative path to the file' },
          start_line: { type: 'integer', description: 'Optional 1-indexed start line' },
          end_line: { type: 'integer', description: 'Optional 1-indexed end line' },
        },
        required: ['path'],
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'search_code',
      description: 'Search for text or symbol occurrences across workspace files.',
      parameters: {
        type: 'object',
        properties: {
          query: { type: 'string', description: 'Text or identifier to find' },
        },
        required: ['query'],
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'git_status',
      description: 'Inspect current git branch and working tree status.',
      parameters: { type: 'object', properties: {} },
    },
  },
  {
    type: 'function',
    function: {
      name: 'git_diff',
      description: 'Show unstaged git diff for the workspace or a specific file.',
      parameters: {
        type: 'object',
        properties: {
          path: { type: 'string', description: 'Optional relative file path' },
        },
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'write_file',
      description: 'Create or overwrite a file in the workspace.',
      parameters: {
        type: 'object',
        properties: {
          path: { type: 'string', description: 'Relative file path' },
          content: { type: 'string', description: 'Full new file contents' },
        },
        required: ['path', 'content'],
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'edit_file',
      description: 'Replace an exact text substring inside an existing workspace file.',
      parameters: {
        type: 'object',
        properties: {
          path: { type: 'string', description: 'Relative file path' },
          old_text: { type: 'string', description: 'Exact text to replace' },
          new_text: { type: 'string', description: 'Replacement text' },
        },
        required: ['path', 'old_text', 'new_text'],
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'run_check',
      description: 'Run a safe workspace verification check (tsc, lint, build, py_tests, git_status, git_diff).',
      parameters: {
        type: 'object',
        properties: {
          preset: {
            type: 'string',
            enum: ['tsc', 'lint', 'build', 'py_tests', 'git_status', 'git_diff'],
            description: 'Verification preset to execute',
          },
        },
        required: ['preset'],
      },
    },
  },
];

async function executeReadOnlyTool(
  name: string,
  args: Record<string, unknown>
): Promise<{ ok: boolean; output: string }> {
  if (name === 'list_files') {
    const rel = typeof args.path === 'string' ? args.path : '.';
    const target = resolveInsideWorkspace(rel);
    if (!target) return { ok: false, output: 'Error: path outside workspace root' };
    try {
      const dirents = await fs.readdir(target, { withFileTypes: true });
      const names = dirents
        .filter((d) => !IGNORED_DIRS.has(d.name))
        .map((d) => (d.isDirectory() ? `${d.name}/` : d.name))
        .sort();
      return { ok: true, output: names.join('\n') || '(empty directory)' };
    } catch (err) {
      return { ok: false, output: `Error listing ${rel}: ${String(err)}` };
    }
  }

  if (name === 'read_file') {
    const rel = typeof args.path === 'string' ? args.path : '';
    const target = resolveInsideWorkspace(rel);
    if (!target || !rel) return { ok: false, output: 'Error: invalid file path' };
    try {
      const raw = await fs.readFile(target, 'utf-8');
      const lines = raw.split(/\r?\n/);
      const start = Math.max(1, Number(args.start_line) || 1);
      const end = Math.min(lines.length, Number(args.end_line) || start + 240);
      const slice = lines.slice(start - 1, end).map((ln, idx) => `${start + idx}: ${ln}`);
      return { ok: true, output: slice.join('\n').slice(0, 16000) };
    } catch (err) {
      return { ok: false, output: `Error reading ${rel}: ${String(err)}` };
    }
  }

  if (name === 'search_code') {
    const q = typeof args.query === 'string' ? args.query : '';
    if (!q.trim()) return { ok: false, output: 'Error: query is required' };
    const hits = await searchWorkspace(q, 40);
    if (!hits.length) return { ok: true, output: `No matches found for "${q}".` };
    return {
      ok: true,
      output: hits.map((h) => `${h.path}:${h.line}: ${h.text}`).join('\n'),
    };
  }

  if (name === 'git_status') {
    const res = await runGit(['status', '--porcelain=v1', '-b']);
    return { ok: res.ok, output: res.stdout || res.stderr || 'Not a git repository' };
  }

  if (name === 'git_diff') {
    const rel = typeof args.path === 'string' ? args.path.trim() : '';
    const argsList = rel ? ['diff', '--', rel] : ['diff'];
    const res = await runGit(argsList);
    return { ok: res.ok, output: (res.stdout || '(no unstaged changes)').slice(0, 16000) };
  }

  if (name === 'run_check') {
    const preset = typeof args.preset === 'string' ? args.preset.trim() : '';
    const res = await executeSafeWorkspaceCheck({ preset });
    const combined = [res.stdout, res.stderr].filter(Boolean).join('\n').trim() || '(no output)';
    return {
      ok: res.ok,
      output: `$ ${res.command} (exit ${res.exitCode}, ${res.durationMs}ms)\n${combined.slice(0, 14000)}`,
    };
  }

  return { ok: false, output: `Unknown tool: ${name}` };
}

async function prepareMutatingTool(
  name: string,
  args: Record<string, unknown>
): Promise<{ ok: boolean; relPath: string; beforeText: string; afterText: string; diff: string; error?: string }> {
  const rel = typeof args.path === 'string' ? args.path.trim() : '';
  const target = resolveInsideWorkspace(rel);
  if (!target || !rel) {
    return { ok: false, relPath: rel, beforeText: '', afterText: '', diff: '', error: 'Invalid workspace path' };
  }
  let beforeText = '';
  let existed = true;
  try {
    beforeText = await fs.readFile(target, 'utf-8');
  } catch {
    existed = false;
  }
  if (name === 'write_file') {
    const afterText = typeof args.content === 'string' ? args.content : '';
    return {
      ok: true,
      relPath: toRelWorkspace(target),
      beforeText,
      afterText,
      diff: buildUnifiedPreview(toRelWorkspace(target), existed ? beforeText : '', afterText),
    };
  }
  if (name === 'edit_file') {
    if (!existed) {
      return { ok: false, relPath: rel, beforeText: '', afterText: '', diff: '', error: `File does not exist: ${rel}` };
    }
    const oldText = typeof args.old_text === 'string' ? args.old_text : '';
    const newText = typeof args.new_text === 'string' ? args.new_text : '';
    if (!oldText || !beforeText.includes(oldText)) {
      return {
        ok: false,
        relPath: rel,
        beforeText,
        afterText: beforeText,
        diff: '',
        error: `Could not locate old_text in ${rel}`,
      };
    }
    const afterText = beforeText.replace(oldText, newText);
    return {
      ok: true,
      relPath: toRelWorkspace(target),
      beforeText,
      afterText,
      diff: buildUnifiedPreview(toRelWorkspace(target), beforeText, afterText),
    };
  }
  return { ok: false, relPath: rel, beforeText: '', afterText: '', diff: '', error: `Unsupported tool: ${name}` };
}

async function applyPreparedEdit(relPath: string, afterText: string): Promise<BackupSnapshot> {
  const target = resolveInsideWorkspace(relPath);
  if (!target) throw new Error('Path outside workspace');
  let existed = true;
  let previousContent = '';
  try {
    previousContent = await fs.readFile(target, 'utf-8');
  } catch {
    existed = false;
  }
  await fs.mkdir(path.dirname(target), { recursive: true });
  await fs.writeFile(target, afterText, 'utf-8');
  return { path: relPath, existed, previousContent };
}

function splitThinkingStream(
  rawChunk: string,
  state: { inThink: boolean; carry: string }
): { contentDelta: string; thinkingDelta: string } {
  let buf = state.carry + rawChunk;
  state.carry = '';
  let contentDelta = '';
  let thinkingDelta = '';

  while (buf.length > 0) {
    if (state.inThink) {
      const closeIdx = buf.indexOf('</think>');
      if (closeIdx === -1) {
        const safeKeep = buf.endsWith('<') || buf.includes('</') ? Math.max(0, buf.length - 8) : buf.length;
        thinkingDelta += buf.slice(0, safeKeep);
        state.carry = buf.slice(safeKeep);
        break;
      }
      thinkingDelta += buf.slice(0, closeIdx);
      buf = buf.slice(closeIdx + 8);
      state.inThink = false;
    } else {
      const openIdx = buf.indexOf('<think>');
      if (openIdx === -1) {
        const lastLt = buf.lastIndexOf('<');
        if (lastLt !== -1 && '<think>'.startsWith(buf.slice(lastLt))) {
          contentDelta += buf.slice(0, lastLt);
          state.carry = buf.slice(lastLt);
        } else {
          contentDelta += buf;
        }
        break;
      }
      contentDelta += buf.slice(0, openIdx);
      buf = buf.slice(openIdx + 7);
      state.inThink = true;
    }
  }
  return { contentDelta, thinkingDelta };
}

const ROLE_SYSTEM_PROMPTS: Record<string, string> = {
  code: 'You are KALI Agent in CODE mode. Inspect files first, keep edits clean and minimal, and verify assumptions with workspace tools.',
  plan: 'You are KALI Agent in PLAN mode. Produce a numbered implementation plan citing exact workspace file paths, risks, and checks. Do not modify files.',
  ask: 'You are KALI Agent in ASK mode. Explain architecture, symbol relationships, and edge cases using read-only tools. Do not modify files.',
  debug: 'You are KALI Agent in DEBUG mode. Inspect logs/code, state root cause clearly, and propose or apply a minimal fix.',
  architect: 'You are KALI Agent acting as Architect. Map module boundaries, contracts, and tradeoffs concisely without editing files.',
  orchestrator: 'You are KALI Agent acting as Orchestrator. Break complex goals into concrete verified milestones across files.',
  code_review: 'You are KALI Agent acting as Senior Code Reviewer. Audit for bugs, security risks, race conditions, and missing tests grouped by severity.',
  documentation: 'You are KALI Agent acting as Docs Engineer. Generate accurate docstrings and documentation strictly grounded in the code.',
};

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '4mb' }));

  app.get('/api/health', (req: Request, res: Response) => {
    res.json({
      ok: true,
      app: 'KALI IDE',
      workspaceRoot: WORKSPACE_ROOT,
      ollamaBaseUrl: normalizeOllamaBase(req.query.baseUrl),
      nodeVersion: process.version,
    });
  });

  // --- Workspace & File Operations ---
  app.get('/api/workspace/tree', async (_req: Request, res: Response) => {
    const tree = await buildTree(WORKSPACE_ROOT);
    res.json({ rootName: path.basename(WORKSPACE_ROOT), rootPath: WORKSPACE_ROOT, tree });
  });

  app.get('/api/workspace/file', async (req: Request, res: Response) => {
    const relPath = typeof req.query.path === 'string' ? req.query.path : '';
    const target = resolveInsideWorkspace(relPath);
    if (!target || !relPath) return res.status(400).json({ error: 'Invalid path' });
    try {
      const stat = await fs.stat(target);
      if (!stat.isFile()) return res.status(404).json({ error: 'Not a file' });
      if (stat.size > 512 * 1024) return res.status(413).json({ error: 'File too large (>512 KB)' });
      const content = await fs.readFile(target, 'utf-8');
      return res.json({ path: toRelWorkspace(target), size: stat.size, content });
    } catch {
      return res.status(404).json({ error: 'File not found' });
    }
  });

  app.post('/api/workspace/file', async (req: Request, res: Response) => {
    const { path: relPath, content } = req.body ?? {};
    if (typeof relPath !== 'string' || typeof content !== 'string') {
      return res.status(400).json({ error: 'path and content are required' });
    }
    const target = resolveInsideWorkspace(relPath);
    if (!target) return res.status(403).json({ error: 'Forbidden path' });
    try {
      await fs.mkdir(path.dirname(target), { recursive: true });
      await fs.writeFile(target, content, 'utf-8');
      const rel = toRelWorkspace(target);
      recordAudit('workspace.save', rel, true, `Saved ${Buffer.byteLength(content, 'utf-8')} bytes`);
      return res.json({ ok: true, path: rel, size: Buffer.byteLength(content, 'utf-8') });
    } catch (err) {
      return res.status(500).json({ error: String(err) });
    }
  });

  app.post('/api/workspace/file/create', async (req: Request, res: Response) => {
    const { path: relPath, type } = req.body ?? {};
    if (typeof relPath !== 'string' || !relPath.trim()) {
      return res.status(400).json({ error: 'path is required' });
    }
    const target = resolveInsideWorkspace(relPath.trim());
    if (!target) return res.status(403).json({ error: 'Forbidden path' });
    try {
      if (type === 'dir') {
        await fs.mkdir(target, { recursive: true });
      } else {
        await fs.mkdir(path.dirname(target), { recursive: true });
        await fs.writeFile(target, '', { encoding: 'utf-8', flag: 'wx' });
      }
      const rel = toRelWorkspace(target);
      recordAudit('workspace.create', rel, true, `Created ${type === 'dir' ? 'directory' : 'file'}`);
      return res.json({ ok: true, path: rel });
    } catch (err) {
      return res.status(400).json({ error: String(err) });
    }
  });

  app.post('/api/workspace/file/rename', async (req: Request, res: Response) => {
    const rawFrom = typeof req.body?.from === 'string' ? req.body.from : req.body?.fromPath;
    const rawTo = typeof req.body?.to === 'string' ? req.body.to : req.body?.toPath;
    const fromRel = typeof rawFrom === 'string' ? rawFrom.trim() : '';
    const toRel = typeof rawTo === 'string' ? rawTo.trim() : '';
    if (!fromRel || !toRel) {
      return res.status(400).json({ error: 'from and to paths are required' });
    }
    const fromAbs = resolveInsideWorkspace(fromRel);
    const toAbs = resolveInsideWorkspace(toRel);
    if (!fromAbs || !toAbs || fromAbs === WORKSPACE_ROOT || toAbs === WORKSPACE_ROOT) {
      return res.status(403).json({ error: 'Forbidden path' });
    }
    try {
      await fs.access(fromAbs);
      await fs.mkdir(path.dirname(toAbs), { recursive: true });
      await fs.rename(fromAbs, toAbs);
      const nextRel = toRelWorkspace(toAbs);
      recordAudit('workspace.rename', nextRel, true, `Renamed from ${fromRel}`);
      return res.json({ ok: true, from: fromRel, to: nextRel });
    } catch (err) {
      return res.status(400).json({ error: err instanceof Error ? err.message : String(err) });
    }
  });

  app.delete('/api/workspace/file', async (req: Request, res: Response) => {
    const rawPath =
      typeof req.body?.path === 'string'
        ? req.body.path.trim()
        : typeof req.query.path === 'string'
        ? req.query.path.trim()
        : '';
    if (!rawPath) {
      return res.status(400).json({ error: 'path is required' });
    }
    const target = resolveInsideWorkspace(rawPath);
    if (!target || target === WORKSPACE_ROOT) {
      return res.status(403).json({ error: 'Forbidden path' });
    }
    try {
      await fs.rm(target, { recursive: true, force: false });
      recordAudit('workspace.delete', rawPath, true, 'Removed workspace entry');
      return res.json({ ok: true, path: rawPath });
    } catch (err) {
      return res.status(400).json({ error: err instanceof Error ? err.message : String(err) });
    }
  });

  app.post('/api/workspace/restore', async (req: Request, res: Response) => {
    const snapshots = Array.isArray(req.body?.snapshots) ? (req.body.snapshots as BackupSnapshot[]) : [];
    const restored: string[] = [];
    for (const snap of snapshots) {
      const target = resolveInsideWorkspace(snap.path);
      if (!target) continue;
      if (snap.existed) {
        await fs.mkdir(path.dirname(target), { recursive: true });
        await fs.writeFile(target, snap.previousContent, 'utf-8');
      } else {
        await fs.rm(target, { force: true });
      }
      restored.push(snap.path);
    }
    if (restored.length > 0) {
      recordAudit('workspace.restore', restored.join(', '), true, `Restored ${restored.length} file(s)`);
    }
    res.json({ ok: true, restored });
  });

  app.get('/api/workspace/search', async (req: Request, res: Response) => {
    const q = typeof req.query.q === 'string' ? req.query.q : '';
    const hits = await searchWorkspace(q, 100);
    res.json({ query: q, hits });
  });

  app.get('/api/workspace/context', async (_req: Request, res: Response) => {
    const [rules, skills, globalPath, projectPath] = await Promise.all([
      discoverKiloRules(),
      discoverKiloSkills(),
      resolveKiloPath('global'),
      resolveKiloPath('project'),
    ]);
    const [globalData, projectData] = await Promise.all([
      readJsonSafe(globalPath),
      readJsonSafe(projectPath),
    ]);
    let mcpCount = 0;
    for (const d of [projectData, globalData]) {
      if (d?.mcp && typeof d.mcp === 'object') {
        mcpCount += Object.keys(d.mcp as Record<string, unknown>).length;
      }
    }
    const summary = await summarizeWorkspaceContext(rules.length, mcpCount, skills.length);
    res.json(summary);
  });

  app.post('/api/workspace/command', async (req: Request, res: Response) => {
    const preset = typeof req.body?.preset === 'string' ? req.body.preset.trim() : undefined;
    const command = typeof req.body?.command === 'string' ? req.body.command.trim() : undefined;
    const result = await executeSafeWorkspaceCheck({ preset, command });
    const diagnostics = parseDiagnostics([result.stdout, result.stderr].filter(Boolean).join('\n'));
    recordAudit(
      'workspace.check',
      result.command || preset || 'command',
      result.ok,
      `exit ${result.exitCode} (${result.durationMs}ms), ${diagnostics.length} diagnostic(s)`
    );
    res.status(result.exitCode === 2 ? 400 : 200).json({ ...result, diagnostics });
  });

  app.get('/api/tools/registry', (_req: Request, res: Response) => {
    const tools = AGENT_TOOLS.map((t) => {
      const fn = t.function;
      const scope: 'read' | 'write' | 'verify' =
        fn.name === 'write_file' || fn.name === 'edit_file'
          ? 'write'
          : fn.name === 'run_check'
          ? 'verify'
          : 'read';
      const params = fn.parameters as { required?: string[] };
      return {
        name: fn.name,
        scope,
        description: fn.description,
        requiredArgs: Array.isArray(params?.required) ? params.required : [],
      };
    });
    res.json({ tools });
  });

  app.get('/api/audit/logs', (_req: Request, res: Response) => {
    res.json({ logs: AUDIT_LOGS });
  });

  app.get('/api/system/hardware', async (_req: Request, res: Response) => {
    const hardware = await detectHardwareSnapshot();
    res.json(hardware);
  });

  app.get('/api/ollama/catalog', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.query.baseUrl);
    const [hw, tagsData] = await Promise.all([
      detectHardwareSnapshot(),
      fetchJsonWithTimeout(`${baseUrl}/api/tags`, 2000),
    ]);
    const installedNames = new Set<string>(
      Array.isArray(tagsData?.models)
        ? tagsData.models
            .map((m: Record<string, unknown>) => String(m?.name || m?.model || ''))
            .filter(Boolean)
        : []
    );
    const catalog = buildCatalogWithFit(hw, installedNames);
    res.json({ hardware: hw, catalog });
  });

  app.post('/api/ollama/validate-tools', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    if (!model) return res.status(400).json({ error: 'model is required' });

    const started = Date.now();
    try {
      const r = await fetch(`${baseUrl}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model,
          stream: false,
          messages: [
            { role: 'system', content: 'You are a coding agent. Always call tools when instructed.' },
            { role: 'user', content: 'Call the read_file tool for path "README.md". Do not reply in plain text.' },
          ],
          tools: [AGENT_TOOLS[1]],
          options: { temperature: 0 },
        }),
        signal: AbortSignal.timeout(45000),
      });
      const latencyMs = Date.now() - started;
      if (!r.ok) {
        const text = await r.text().catch(() => '');
        return res.json({
          ok: false,
          model,
          sawToolCall: false,
          toolName: '',
          argumentsValid: false,
          latencyMs,
          error: text || `HTTP ${r.status}`,
          checkedAt: new Date().toISOString(),
        });
      }
      const data = (await r.json()) as Record<string, unknown>;
      const msg = (data.message && typeof data.message === 'object' ? data.message : {}) as Record<string, unknown>;
      const calls = Array.isArray(msg.tool_calls) ? (msg.tool_calls as Array<Record<string, unknown>>) : [];
      if (calls.length === 0) {
        return res.json({
          ok: false,
          model,
          sawToolCall: false,
          toolName: '',
          argumentsValid: false,
          latencyMs,
          error: 'Model replied in plain text without emitting tool_calls.',
          checkedAt: new Date().toISOString(),
        });
      }
      const fn = (calls[0]?.function && typeof calls[0].function === 'object'
        ? calls[0].function
        : {}) as Record<string, unknown>;
      const toolName = String(fn.name || '');
      let args: Record<string, unknown> | null = null;
      if (typeof fn.arguments === 'string') {
        try {
          args = JSON.parse(fn.arguments) as Record<string, unknown>;
        } catch {
          args = null;
        }
      } else if (fn.arguments && typeof fn.arguments === 'object') {
        args = fn.arguments as Record<string, unknown>;
      }
      const argumentsValid = toolName === 'read_file' && typeof args?.path === 'string' && Boolean(args.path);
      return res.json({
        ok: argumentsValid,
        model,
        sawToolCall: true,
        toolName,
        argumentsValid,
        latencyMs,
        error: argumentsValid ? undefined : `Unexpected tool payload: ${toolName}`,
        checkedAt: new Date().toISOString(),
      });
    } catch (err) {
      return res.status(503).json({
        ok: false,
        model,
        sawToolCall: false,
        toolName: '',
        argumentsValid: false,
        latencyMs: Date.now() - started,
        error: err instanceof Error ? err.message : String(err),
        checkedAt: new Date().toISOString(),
      });
    }
  });

  app.post('/api/ollama/capability-test', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    if (!model) return res.status(400).json({ error: 'model is required' });

    const started = Date.now();
    let basicChat = false;
    let streaming = false;
    let structuredOutput = false;
    let toolCalling = false;
    let toolContinuation = false;
    let contextLength: number | undefined;
    let family: string | undefined;
    let quantization: string | undefined;

    try {
      // Check metadata via /api/show
      const showRes = await fetch(`${baseUrl}/api/show`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model }),
        signal: AbortSignal.timeout(10000),
      }).catch(() => null);
      if (showRes && showRes.ok) {
        const showJson = (await showRes.json()) as Record<string, unknown>;
        const details = (showJson.details && typeof showJson.details === 'object'
          ? showJson.details
          : {}) as Record<string, unknown>;
        const modelInfo = (showJson.model_info && typeof showJson.model_info === 'object'
          ? showJson.model_info
          : {}) as Record<string, unknown>;
        family = typeof details.family === 'string' ? details.family : undefined;
        quantization =
          typeof details.quantization_level === 'string' ? details.quantization_level : undefined;
        for (const [k, v] of Object.entries(modelInfo)) {
          if (k.endsWith('.context_length') && typeof v === 'number') {
            contextLength = v;
            break;
          }
        }
      }

      // 1. Streaming + basic chat probe
      const streamRes = await fetch(`${baseUrl}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model,
          stream: true,
          messages: [{ role: 'user', content: 'Reply with OK.' }],
          options: { temperature: 0, num_predict: 16 },
        }),
        signal: AbortSignal.timeout(25000),
      });
      if (streamRes.ok && streamRes.body) {
        const reader = streamRes.body.getReader();
        const dec = new TextDecoder();
        let chunks = 0;
        let combined = '';
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          const raw = dec.decode(value, { stream: true });
          for (const line of raw.split('\n')) {
            if (!line.trim()) continue;
            try {
              const obj = JSON.parse(line) as { message?: { content?: string } };
              if (obj.message?.content) {
                chunks++;
                combined += obj.message.content;
              }
            } catch {
              // ignore partial line
            }
          }
        }
        basicChat = Boolean(combined.trim());
        streaming = chunks >= 1 && basicChat;
      }

      // 2. Structured JSON output probe
      const jsonRes = await fetch(`${baseUrl}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model,
          stream: false,
          format: 'json',
          messages: [{ role: 'user', content: 'Return a JSON object with {"status":"ok"}.' }],
          options: { temperature: 0, num_predict: 48 },
        }),
        signal: AbortSignal.timeout(25000),
      }).catch(() => null);
      if (jsonRes && jsonRes.ok) {
        const jData = (await jsonRes.json()) as { message?: { content?: string } };
        try {
          const parsed = JSON.parse(String(jData.message?.content || '{}'));
          structuredOutput = Boolean(parsed && typeof parsed === 'object');
        } catch {
          structuredOutput = false;
        }
      }

      // 3 & 4. Tool calling + tool continuation probe
      const toolMsg = { role: 'user', content: 'Call list_files with path "."' };
      const toolRes = await fetch(`${baseUrl}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model,
          stream: false,
          messages: [
            { role: 'system', content: 'Call tools when asked.' },
            toolMsg,
          ],
          tools: [AGENT_TOOLS[0]],
          options: { temperature: 0 },
        }),
        signal: AbortSignal.timeout(30000),
      }).catch(() => null);

      if (toolRes && toolRes.ok) {
        const tData = (await toolRes.json()) as {
          message?: { content?: string; tool_calls?: Array<Record<string, unknown>> };
        };
        const calls = Array.isArray(tData.message?.tool_calls) ? tData.message!.tool_calls! : [];
        if (calls.length > 0) {
          toolCalling = true;
          const contRes = await fetch(`${baseUrl}/api/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              model,
              stream: false,
              messages: [
                { role: 'system', content: 'Summarize tool results in one short sentence.' },
                toolMsg,
                { role: 'assistant', content: tData.message?.content || '', tool_calls: calls },
                { role: 'tool', name: 'list_files', content: 'README.md\npackage.json' },
              ],
              options: { temperature: 0, num_predict: 64 },
            }),
            signal: AbortSignal.timeout(25000),
          }).catch(() => null);
          if (contRes && contRes.ok) {
            const cData = (await contRes.json()) as { message?: { content?: string } };
            toolContinuation = Boolean(cData.message?.content?.trim());
          }
        }
      }

      const report = {
        model,
        checkedAt: new Date().toISOString(),
        latencyMs: Date.now() - started,
        basicChat,
        streaming,
        structuredOutput,
        toolCalling,
        toolContinuation,
        contextLength,
        family,
        quantization,
      };
      recordAudit(
        'ollama.capability_test',
        model,
        basicChat,
        `chat=${basicChat} stream=${streaming} json=${structuredOutput} tools=${toolCalling} loop=${toolContinuation}`
      );
      return res.json(report);
    } catch (err) {
      return res.status(503).json({
        model,
        checkedAt: new Date().toISOString(),
        latencyMs: Date.now() - started,
        basicChat,
        streaming,
        structuredOutput,
        toolCalling,
        toolContinuation,
        error: err instanceof Error ? err.message : String(err),
      });
    }
  });

  // --- Git APIs ---
  app.get('/api/git/status', async (_req: Request, res: Response) => {
    const probe = await runGit(['rev-parse', '--is-inside-work-tree']);
    if (!probe.ok || probe.stdout.trim() !== 'true') {
      return res.json({ isRepo: false, branch: null, entries: [] });
    }
    const statusRes = await runGit(['status', '--porcelain=v1', '-b']);
    const lines = statusRes.stdout.split(/\r?\n/).filter(Boolean);
    let branch = 'HEAD';
    const entries: Array<{ status: string; path: string; staged: boolean }> = [];
    for (const ln of lines) {
      if (ln.startsWith('## ')) {
        branch = ln.slice(3).split('...')[0].trim() || 'HEAD';
        continue;
      }
      const x = ln[0] || ' ';
      const y = ln[1] || ' ';
      const filePath = ln.slice(3).trim();
      entries.push({
        status: `${x}${y}`.trim() || 'M',
        path: filePath,
        staged: x !== ' ' && x !== '?',
      });
    }
    return res.json({ isRepo: true, branch, entries });
  });

  app.get('/api/git/diff', async (req: Request, res: Response) => {
    const rel = typeof req.query.path === 'string' ? req.query.path.trim() : '';
    const args = rel ? ['diff', 'HEAD', '--', rel] : ['diff', 'HEAD'];
    const diffRes = await runGit(args);
    res.json({ ok: diffRes.ok, diff: diffRes.stdout || diffRes.stderr || '' });
  });

  app.post('/api/git/stage', async (req: Request, res: Response) => {
    const filePath = typeof req.body?.path === 'string' ? req.body.path.trim() : '.';
    const r = await runGit(['add', '--', filePath]);
    res.status(r.ok ? 200 : 400).json({ ok: r.ok, message: r.stderr || 'Staged' });
  });

  app.post('/api/git/unstage', async (req: Request, res: Response) => {
    const filePath = typeof req.body?.path === 'string' ? req.body.path.trim() : '.';
    const r = await runGit(['reset', 'HEAD', '--', filePath]);
    res.status(r.ok ? 200 : 400).json({ ok: r.ok, message: r.stderr || 'Unstaged' });
  });

  app.post('/api/git/commit', async (req: Request, res: Response) => {
    const message = typeof req.body?.message === 'string' ? req.body.message.trim() : '';
    if (!message) return res.status(400).json({ error: 'Commit message is required' });
    const r = await runGit(['commit', '-m', message]);
    res.status(r.ok ? 200 : 400).json({ ok: r.ok, output: r.stdout || r.stderr });
  });

  // --- Complete Ollama APIs ---
  app.get('/api/ollama/status', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.query.baseUrl);
    const versionData = await fetchJsonWithTimeout(`${baseUrl}/api/version`);
    if (!versionData) {
      return res.json({
        reachable: false,
        baseUrl,
        version: null,
        models: [],
        runningModels: [],
        error: `Ollama API not reachable at ${baseUrl}`,
      });
    }
    const [tagsData, psData] = await Promise.all([
      fetchJsonWithTimeout(`${baseUrl}/api/tags`),
      fetchJsonWithTimeout(`${baseUrl}/api/ps`),
    ]);
    return res.json({
      reachable: true,
      baseUrl,
      version: String(versionData.version ?? 'unknown'),
      models: Array.isArray(tagsData?.models) ? tagsData.models : [],
      runningModels: Array.isArray(psData?.models) ? psData.models : [],
    });
  });

  app.post('/api/ollama/show', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    if (!model) return res.status(400).json({ error: 'model is required' });
    try {
      const r = await fetch(`${baseUrl}/api/show`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model }),
        signal: AbortSignal.timeout(15000),
      });
      const data = await r.json();
      return res.status(r.ok ? 200 : r.status).json(data);
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.post('/api/ollama/load', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    const keepAlive = req.body?.keepAlive ?? '10m';
    const numCtx = Number(req.body?.numCtx) || undefined;
    if (!model) return res.status(400).json({ error: 'model is required' });
    try {
      const payload: Record<string, unknown> = { model, prompt: '', keep_alive: keepAlive };
      if (numCtx) payload.options = { num_ctx: numCtx };
      const r = await fetch(`${baseUrl}/api/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: AbortSignal.timeout(90000),
      });
      const data = await r.json();
      return res.status(r.ok ? 200 : r.status).json(data);
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.post('/api/ollama/unload', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    if (!model) return res.status(400).json({ error: 'model is required' });
    try {
      const r = await fetch(`${baseUrl}/api/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, prompt: '', keep_alive: 0 }),
        signal: AbortSignal.timeout(15000),
      });
      const data = await r.json();
      return res.status(r.ok ? 200 : r.status).json(data);
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.post('/api/ollama/copy', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const { source, destination } = req.body ?? {};
    if (!source || !destination) return res.status(400).json({ error: 'source and destination are required' });
    try {
      const r = await fetch(`${baseUrl}/api/copy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source, destination }),
        signal: AbortSignal.timeout(30000),
      });
      const text = await r.text();
      return res.status(r.ok ? 200 : r.status).json(text ? JSON.parse(text) : { ok: true });
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.post('/api/ollama/create', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const { model, from, system, parameters, modelfile } = req.body ?? {};
    if (!model) return res.status(400).json({ error: 'model name is required' });
    try {
      const payload: Record<string, unknown> = { model, stream: false };
      if (from) payload.from = from;
      if (system) payload.system = system;
      if (parameters) payload.parameters = parameters;
      if (modelfile) payload.modelfile = modelfile;
      const r = await fetch(`${baseUrl}/api/create`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: AbortSignal.timeout(120000),
      });
      const data = await r.json();
      return res.status(r.ok ? 200 : r.status).json(data);
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.post('/api/ollama/embed', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const { model, input } = req.body ?? {};
    if (!model || !input) return res.status(400).json({ error: 'model and input are required' });
    const t0 = Date.now();
    try {
      const r = await fetch(`${baseUrl}/api/embed`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, input }),
        signal: AbortSignal.timeout(60000),
      });
      const data = (await r.json()) as Record<string, unknown>;
      return res.status(r.ok ? 200 : r.status).json({ ...data, latencyMs: Date.now() - t0 });
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.delete('/api/ollama/model', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    if (!model) return res.status(400).json({ error: 'model is required' });
    try {
      const r = await fetch(`${baseUrl}/api/delete`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model }),
        signal: AbortSignal.timeout(30000),
      });
      const text = await r.text();
      return res.status(r.ok ? 200 : r.status).json(text ? JSON.parse(text) : { ok: true });
    } catch (err) {
      return res.status(503).json({ error: String(err) });
    }
  });

  app.post('/api/ollama/pull', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    if (!model) return res.status(400).json({ error: 'model is required' });

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');

    const sendEvent = (event: string, data: unknown) => {
      res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
    };

    try {
      const upstream = await fetch(`${baseUrl}/api/pull`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, stream: true }),
      });
      if (!upstream.ok || !upstream.body) {
        sendEvent('error', { error: `Pull failed (${upstream.status})` });
        return res.end();
      }
      const reader = upstream.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';
        for (const ln of lines) {
          if (!ln.trim()) continue;
          try {
            sendEvent('progress', JSON.parse(ln));
          } catch {
            // ignore partial line
          }
        }
      }
      sendEvent('done', { model });
      return res.end();
    } catch (err) {
      sendEvent('error', { error: String(err) });
      return res.end();
    }
  });

  // --- Complete Kilo CLI & Config APIs ---
  app.get('/api/kilo/status', async (_req: Request, res: Response) => {
    const [globalPath, projectPath, rules, skills, cli] = await Promise.all([
      resolveKiloPath('global'),
      resolveKiloPath('project'),
      discoverKiloRules(),
      discoverKiloSkills(),
      detectKiloCli(),
    ]);

    const globalData = await readJsonSafe(globalPath);
    const projectData = await readJsonSafe(projectPath);
    const activeData = projectData || globalData;
    const activePath = projectData ? projectPath : globalData ? globalPath : null;

    const mcpServers: Array<{
      scope: 'project' | 'global';
      name: string;
      type: string;
      target: string;
      enabled: boolean;
    }> = [];
    for (const [scope, data] of [
      ['project', projectData],
      ['global', globalData],
    ] as const) {
      const mcp = data?.mcp;
      if (mcp && typeof mcp === 'object') {
        for (const [name, rawCfg] of Object.entries(mcp as Record<string, unknown>)) {
          if (!rawCfg || typeof rawCfg !== 'object') continue;
          const cfg = rawCfg as Record<string, unknown>;
          const type = String(cfg.type || (cfg.url ? 'remote' : 'local'));
          const target =
            type === 'remote'
              ? String(cfg.url || '')
              : Array.isArray(cfg.command)
              ? cfg.command.join(' ')
              : String(cfg.command || '');
          mcpServers.push({
            scope,
            name,
            type,
            target,
            enabled: cfg.enabled !== false,
          });
        }
      }
    }

    res.json({
      configured: Boolean(activeData),
      configPath: activePath,
      globalPath,
      projectPath,
      globalIsJsonc: globalPath.toLowerCase().endsWith('.jsonc'),
      projectIsJsonc: projectPath.toLowerCase().endsWith('.jsonc'),
      defaultModel: typeof activeData?.model === 'string' ? activeData.model : null,
      mcpServers,
      rules,
      skills,
      cli,
    });
  });

  app.post('/api/kilo/apply-ollama', async (req: Request, res: Response) => {
    const scope = req.body?.scope === 'project' ? 'project' : 'global';
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl) + '/v1';
    const context = Number(req.body?.context) || 32768;
    const output = Number(req.body?.output) || 8192;
    const allowSidecar = Boolean(req.body?.allowSidecarForJsonc);
    if (!model) return res.status(400).json({ error: 'model is required' });

    try {
      const cfgPath = await resolveKiloPath(scope);
      const data = (await readJsonSafe(cfgPath)) || {};
      const provider = (data.provider && typeof data.provider === 'object' ? data.provider : {}) as Record<
        string,
        unknown
      >;
      const ollama = (provider.ollama && typeof provider.ollama === 'object' ? provider.ollama : {}) as Record<
        string,
        unknown
      >;
      const models = (ollama.models && typeof ollama.models === 'object' ? ollama.models : {}) as Record<
        string,
        unknown
      >;
      const shortModel = model.replace(/^ollama\//, '');
      ollama.baseURL = baseUrl;
      models[shortModel] = {
        name: shortModel,
        tool_call: true,
        limit: { context, output },
      };
      ollama.models = models;
      provider.ollama = ollama;
      data.provider = provider;
      data.model = `ollama/${shortModel}`;

      const result = await saveKiloConfig(cfgPath, data, allowSidecar);
      return res.json({ ok: true, ...result });
    } catch (err) {
      return res.status(400).json({ error: err instanceof Error ? err.message : String(err) });
    }
  });

  app.post('/api/kilo/mcp', async (req: Request, res: Response) => {
    const scope = req.body?.scope === 'project' ? 'project' : 'global';
    const action = req.body?.action === 'remove' ? 'remove' : 'upsert';
    const name = typeof req.body?.name === 'string' ? req.body.name.trim() : '';
    const allowSidecar = Boolean(req.body?.allowSidecarForJsonc);
    if (!name) return res.status(400).json({ error: 'Server name is required' });

    try {
      const cfgPath = await resolveKiloPath(scope);
      const data = (await readJsonSafe(cfgPath)) || {};
      const mcp = (data.mcp && typeof data.mcp === 'object' ? data.mcp : {}) as Record<string, unknown>;
      if (action === 'remove') {
        delete mcp[name];
      } else {
        const type = req.body?.type === 'remote' ? 'remote' : 'local';
        const target = typeof req.body?.target === 'string' ? req.body.target.trim() : '';
        if (!target) return res.status(400).json({ error: 'Command or URL is required' });
        const enabled = req.body?.enabled !== false;
        mcp[name] =
          type === 'remote'
            ? { type: 'remote', url: target, enabled }
            : { type: 'local', command: target.split(/\s+/).filter(Boolean), enabled };
      }
      data.mcp = mcp;
      const result = await saveKiloConfig(cfgPath, data, allowSidecar);
      return res.json({ ok: true, ...result });
    } catch (err) {
      return res.status(400).json({ error: err instanceof Error ? err.message : String(err) });
    }
  });

  app.post('/api/kilo/rules', async (req: Request, res: Response) => {
    const fileName = typeof req.body?.name === 'string' ? req.body.name.trim() : '';
    const content = typeof req.body?.content === 'string' ? req.body.content : '';
    if (!fileName) return res.status(400).json({ error: 'Rule file name is required' });
    const safeName = fileName === '.kilorules' || fileName === 'AGENTS.md'
      ? fileName
      : path.join('.kilocode', 'rules', fileName.endsWith('.md') ? path.basename(fileName) : `${path.basename(fileName)}.md`);
    const target = resolveInsideWorkspace(safeName);
    if (!target) return res.status(403).json({ error: 'Invalid rule path' });
    try {
      await fs.mkdir(path.dirname(target), { recursive: true });
      await fs.writeFile(target, content, 'utf-8');
      return res.json({ ok: true, path: toRelWorkspace(target) });
    } catch (err) {
      return res.status(500).json({ error: String(err) });
    }
  });

  app.post('/api/kilo/auto-sync', async (req: Request, res: Response) => {
    const scope = req.body?.scope === 'global' ? 'global' : 'project';
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const v1BaseUrl = `${baseUrl}/v1`;
    const context = Number(req.body?.context) || 32768;
    const output = Number(req.body?.output) || 8192;
    const allowSidecar = Boolean(req.body?.allowSidecarForJsonc);

    try {
      const tagsData = await fetchJsonWithTimeout(`${baseUrl}/api/tags`, 2500);
      const installed = Array.isArray(tagsData?.models)
        ? tagsData.models
            .map((m: Record<string, unknown>) => String(m?.name || m?.model || '').trim())
            .filter(Boolean)
        : [];
      const requestedModel =
        typeof req.body?.model === 'string' && req.body.model.trim()
          ? req.body.model.trim().replace(/^ollama\//, '')
          : '';
      const modelsToRegister = Array.from(
        new Set([...(requestedModel ? [requestedModel] : []), ...installed])
      ).filter((m) => !m.includes('embed'));

      if (modelsToRegister.length === 0) {
        return res.status(400).json({
          ok: false,
          error: `No chat-capable Ollama models found at ${baseUrl}. Pull a model (e.g. qwen2.5-coder:7b) or pass a model name.`,
        });
      }

      const cfgPath = await resolveKiloPath(scope);
      const data = (await readJsonSafe(cfgPath)) || {};
      const provider = (data.provider && typeof data.provider === 'object' ? data.provider : {}) as Record<
        string,
        unknown
      >;
      const ollama = (provider.ollama && typeof provider.ollama === 'object' ? provider.ollama : {}) as Record<
        string,
        unknown
      >;
      const models = (ollama.models && typeof ollama.models === 'object' ? ollama.models : {}) as Record<
        string,
        unknown
      >;

      ollama.baseURL = v1BaseUrl;
      for (const shortName of modelsToRegister) {
        models[shortName] = {
          name: shortName,
          tool_call: true,
          limit: { context, output },
        };
      }
      ollama.models = models;
      provider.ollama = ollama;
      data.provider = provider;
      if (!data.model || typeof data.model !== 'string') {
        data.model = `ollama/${modelsToRegister[0]}`;
      }

      const result = await saveKiloConfig(cfgPath, data, allowSidecar);
      return res.json({
        ok: true,
        syncedModels: modelsToRegister,
        defaultModel: data.model,
        ...result,
      });
    } catch (err) {
      return res.status(400).json({ ok: false, error: err instanceof Error ? err.message : String(err) });
    }
  });

  // --- AI Chatting: Prompt Enhancer, Cancel, Tool Approval Execution, Hybrid Streaming Agent Loop & Kilo CLI ---
  app.post('/api/chat/cancel', (req: Request, res: Response) => {
    const requestId = typeof req.body?.requestId === 'string' ? req.body.requestId.trim() : '';
    if (!requestId) return res.status(400).json({ error: 'requestId is required' });
    const ctrl = ACTIVE_CHAT_REQUESTS.get(requestId);
    if (!ctrl) return res.json({ ok: false, cancelled: false });
    ctrl.abort();
    ACTIVE_CHAT_REQUESTS.delete(requestId);
    recordAudit('chat.cancel', requestId, true, 'Cancelled active stream request');
    return res.json({ ok: true, cancelled: true });
  });

  app.post('/api/chat/enhance', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const privacyMode = req.body?.privacyMode === 'local_only' ? 'local_only' : 'standard';
    const fastModel = typeof req.body?.fastModel === 'string' ? req.body.fastModel.trim() : '';
    const model = fastModel || (typeof req.body?.model === 'string' ? req.body.model.trim() : '');
    const prompt = typeof req.body?.prompt === 'string' ? req.body.prompt.trim() : '';
    const workspaceSummary = typeof req.body?.workspaceSummary === 'string' ? req.body.workspaceSummary.trim() : '';
    if (!prompt) return res.status(400).json({ error: 'Prompt is empty' });

    const started = Date.now();
    const allowRemoteEndpoint = privacyMode !== 'local_only' || isLocalEndpointUrl(baseUrl);
    if (model && !model.startsWith('kilo/') && allowRemoteEndpoint) {
      try {
        const userContent = workspaceSummary
          ? `Workspace context:\n${workspaceSummary.slice(0, 1200)}\n\nDraft prompt:\n${prompt}`
          : prompt;
        const upstream = await fetch(`${baseUrl}/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            model: model.replace(/^ollama\//, ''),
            stream: false,
            messages: [
              {
                role: 'system',
                content:
                  'Rewrite the developer prompt into a crisp, concrete engineering instruction with exact file scope, edge cases, and expected verification checks. Return only the enhanced prompt.',
              },
              { role: 'user', content: userContent },
            ],
            options: { temperature: 0.2 },
          }),
          signal: AbortSignal.timeout(25000),
        });
        if (upstream.ok) {
          const data = (await upstream.json()) as Record<string, unknown>;
          const msg = (data.message && typeof data.message === 'object' ? data.message : {}) as Record<string, unknown>;
          const enhanced = String(msg.content || '').trim();
          if (enhanced) {
            return res.json({
              enhanced,
              source: 'ollama',
              modelUsed: model.replace(/^ollama\//, ''),
              latencyMs: Date.now() - started,
            });
          }
        }
      } catch {
        // Fallback to structured template below
      }
    }
    const structured =
      `${prompt}\n\nRequirements:\n- Inspect the relevant files before proposing changes.\n- Preserve existing public interfaces and handle error states cleanly.\n- Run targeted checks (e.g. tsc, lint, or unit tests) to verify after edits.`;
    return res.json({ enhanced: structured, source: 'template', latencyMs: Date.now() - started });
  });

  app.post('/api/chat/apply-tool', async (req: Request, res: Response) => {
    const { name, arguments: rawArgs } = req.body ?? {};
    const args = rawArgs && typeof rawArgs === 'object' ? (rawArgs as Record<string, unknown>) : {};
    const prep = await prepareMutatingTool(String(name || ''), args);
    if (!prep.ok) {
      recordAudit('chat.apply_tool', String(args.path || name || 'unknown'), false, prep.error || 'Failed to prepare');
      return res.status(400).json({ ok: false, error: prep.error || 'Failed to prepare edit' });
    }
    try {
      const snapshot = await applyPreparedEdit(prep.relPath, prep.afterText);
      recordAudit('chat.apply_tool', prep.relPath, true, `Applied approved ${String(name)}`);
      return res.json({
        ok: true,
        path: prep.relPath,
        diff: prep.diff,
        snapshot,
      });
    } catch (err) {
      return res.status(500).json({ ok: false, error: String(err) });
    }
  });

  app.post('/api/chat/stream', async (req: Request, res: Response) => {
    const {
      requestId: rawRequestId,
      sessionId: rawSessionId,
      messageId: rawMessageId,
      privacyMode: rawPrivacyMode = 'standard',
      backend = 'hybrid',
      baseUrl: rawBaseUrl,
      model,
      roleModels = {},
      messages,
      mode = 'code',
      role = 'code',
      permissionMode = 'trusted',
      enableTools = true,
      numCtx = 32768,
      temperature = 0.2,
      keepAlive = '10m',
      activeFilePath,
      workspaceSummary,
    } = req.body ?? {};

    if (!Array.isArray(messages) || messages.length === 0) {
      return res.status(400).json({ error: 'messages array is required' });
    }

    const requestId =
      typeof rawRequestId === 'string' && rawRequestId.trim()
        ? rawRequestId.trim()
        : `req-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    if (ACTIVE_CHAT_REQUESTS.has(requestId)) {
      return res.status(409).json({ error: `Duplicate active requestId: ${requestId}` });
    }

    const privacyMode = rawPrivacyMode === 'local_only' ? 'local_only' : 'standard';
    const requestedBackend: 'hybrid' | 'ollama' | 'kilo' =
      backend === 'kilo' || backend === 'ollama' ? backend : 'hybrid';

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');

    const sendEvent = (event: string, data: unknown) => {
      if (!res.writableEnded) {
        res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
      }
    };
    const emitUnified = (type: string, detail?: string) => {
      sendEvent('unified_event', {
        id: `ue-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        requestId,
        sessionId: typeof rawSessionId === 'string' ? rawSessionId : undefined,
        messageId: typeof rawMessageId === 'string' ? rawMessageId : undefined,
        type,
        timestamp: new Date().toISOString(),
        detail,
      });
    };

    const streamStartedAt = Date.now();
    const controller = new AbortController();
    ACTIVE_CHAT_REQUESTS.set(requestId, controller);
    res.on('close', () => {
      ACTIVE_CHAT_REQUESTS.delete(requestId);
      if (!res.writableFinished) controller.abort();
    });

    emitUnified('request_started', `${requestedBackend} · ${mode}/${role} (${privacyMode})`);
    emitUnified('context_preparing', 'Collecting workspace rules and file context');

    const baseUrl = normalizeOllamaBase(rawBaseUrl);
    if (privacyMode === 'local_only' && !isLocalEndpointUrl(baseUrl)) {
      emitUnified('response_failed', `Blocked non-local Ollama URL ${baseUrl} in Local-Only mode`);
      sendEvent('error', {
        error: `Local-Only Privacy Mode blocked non-local endpoint "${baseUrl}". Use a localhost Ollama URL or switch to Standard mode.`,
      });
      ACTIVE_CHAT_REQUESTS.delete(requestId);
      return res.end();
    }

    const rules = await discoverKiloRules();
    const rulesSummary = rules.length
      ? `\n\nActive Kilo/AGENTS project rules:\n${rules
          .slice(0, 4)
          .map((r) => `- [${r.scope}] ${r.name}: ${redactSecrets(r.preview).text}`)
          .join('\n')}`
      : '';

    const envHintParts: string[] = [];
    if (typeof activeFilePath === 'string' && activeFilePath.trim()) {
      envHintParts.push(`Active editor file: ${activeFilePath.trim()}`);
    }
    if (typeof workspaceSummary === 'string' && workspaceSummary.trim()) {
      envHintParts.push(`Top workspace paths:\n${workspaceSummary.trim().slice(0, 1200)}`);
    }
    const envHint = envHintParts.length ? `\n\n${envHintParts.join('\n')}` : '';
    emitUnified('context_ready', `${rules.length} rule file(s) loaded`);

    const systemPrompt =
      (ROLE_SYSTEM_PROMPTS[role] || ROLE_SYSTEM_PROMPTS[mode] || ROLE_SYSTEM_PROMPTS.code) +
      rulesSummary +
      envHint;

    // Lightweight parallel runtime availability probe for Hybrid decision
    const [tagsData, kiloInstalled] = await Promise.all([
      fetchJsonWithTimeout(`${baseUrl}/api/tags`, 1500),
      execFileAsync('kilo', ['--version'], { timeout: 1500 })
        .then(() => true)
        .catch(() => false),
    ]);
    const installedOllamaModels: string[] = Array.isArray(tagsData?.models)
      ? tagsData.models
          .map((m: Record<string, unknown>) => String(m?.name || m?.model || '').trim())
          .filter(Boolean)
      : [];
    const ollamaReachable = tagsData !== null;

    const rMap = (roleModels && typeof roleModels === 'object' ? roleModels : {}) as Record<string, unknown>;
    const rolePreferredRaw = (() => {
      if (role === 'code_review' && typeof rMap.code_review === 'string') return rMap.code_review.trim();
      if (role === 'documentation' && typeof rMap.documentation === 'string') return rMap.documentation.trim();
      if (mode === 'ask' && typeof rMap.fast_assistant === 'string') return rMap.fast_assistant.trim();
      if (typeof rMap.coding_agent === 'string') return rMap.coding_agent.trim();
      return '';
    })();

    const requestedModelStr = typeof model === 'string' ? model.trim() : '';
    const pickOllamaModel = (): string => {
      if (requestedModelStr && !requestedModelStr.startsWith('kilo/')) {
        return requestedModelStr.replace(/^ollama\//, '');
      }
      if (rolePreferredRaw && !rolePreferredRaw.startsWith('kilo/')) {
        return rolePreferredRaw.replace(/^ollama\//, '');
      }
      return installedOllamaModels[0] || 'qwen2.5-coder:7b';
    };
    const pickKiloModel = (): string => {
      if (requestedModelStr) {
        if (requestedModelStr.includes('/')) return requestedModelStr;
        return `ollama/${requestedModelStr}`;
      }
      if (rolePreferredRaw) {
        return rolePreferredRaw.includes('/') ? rolePreferredRaw : `ollama/${rolePreferredRaw}`;
      }
      return 'kilo/kilo-auto/free';
    };

    type EngineRunResult = { ok: boolean; streamedAny: boolean; errorMessage?: string };

    const runKiloEngine = async (targetModel: string): Promise<EngineRunResult> => {
      // Auto-sync Ollama config to project kilo.json when invoking an ollama/* model through Kilo CLI
      if (targetModel.startsWith('ollama/')) {
        try {
          const shortName = targetModel.replace(/^ollama\//, '');
          const cfgPath = await resolveKiloPath('project');
          if (!cfgPath.toLowerCase().endsWith('.jsonc')) {
            const existing = (await readJsonSafe(cfgPath)) || {};
            const provider = (existing.provider && typeof existing.provider === 'object'
              ? existing.provider
              : {}) as Record<string, unknown>;
            const ollamaCfg = (provider.ollama && typeof provider.ollama === 'object'
              ? provider.ollama
              : {}) as Record<string, unknown>;
            const modelsCfg = (ollamaCfg.models && typeof ollamaCfg.models === 'object'
              ? ollamaCfg.models
              : {}) as Record<string, unknown>;
            if (ollamaCfg.baseURL !== `${baseUrl}/v1` || !modelsCfg[shortName]) {
              ollamaCfg.baseURL = `${baseUrl}/v1`;
              modelsCfg[shortName] = {
                name: shortName,
                tool_call: true,
                limit: { context: Number(numCtx) || 32768, output: 8192 },
              };
              ollamaCfg.models = modelsCfg;
              provider.ollama = ollamaCfg;
              existing.provider = provider;
              await saveKiloConfig(cfgPath, existing, false);
            }
          }
        } catch {
          // Non-fatal; continue launching Kilo CLI
        }
      }

      const recentHistory = messages
        .slice(-6, -1)
        .map((m: Record<string, unknown>) => `${String(m.role || 'user').toUpperCase()}: ${String(m.content || '').slice(0, 1500)}`)
        .join('\n\n');
      const userLast = [...messages].reverse().find((m: Record<string, unknown>) => m.role === 'user');
      const userText = String(userLast?.content || '');
      const promptParts = [
        `Mode: ${mode} | Role: ${role}`,
        activeFilePath ? `Active editor file: ${String(activeFilePath)}` : '',
        rules.length ? `Project rules: ${rules.slice(0, 3).map((r) => r.name).join(', ')}` : '',
        recentHistory ? `Recent conversation:\n${recentHistory}` : '',
        `Current request:\n${userText}`,
      ].filter(Boolean);
      const kiloPrompt = promptParts.join('\n\n');

      const kiloArgs = ['run', '--format', 'json'];
      if (targetModel.trim()) {
        kiloArgs.push('--model', targetModel.trim());
      }
      if (permissionMode === 'autonomous') {
        kiloArgs.push('--auto');
      }
      kiloArgs.push(kiloPrompt);

      let streamedAny = false;
      const seenToolIds = new Set<string>();

      const processKiloJsonEvent = (evt: Record<string, unknown>) => {
        const evtType = String(evt.type || '').toLowerCase();
        const part = (evt.part && typeof evt.part === 'object' ? evt.part : null) as Record<string, unknown> | null;

        if (typeof evt.thought === 'string' && evt.thought) {
          sendEvent('thought', { delta: evt.thought });
          streamedAny = true;
        } else if (typeof evt.reasoning === 'string' && evt.reasoning) {
          sendEvent('thought', { delta: evt.reasoning });
          streamedAny = true;
        } else if (part && String(part.type || '') === 'reasoning' && typeof part.text === 'string') {
          sendEvent('thought', { delta: part.text });
          streamedAny = true;
        }

        // Structured tool call / update parsing from Kilo CLI JSON stream
        if (
          evtType.includes('tool') ||
          (part && String(part.type || '') === 'tool') ||
          evt.tool_call ||
          evt.tool
        ) {
          const toolObj = (part?.type === 'tool' ? part : evt.tool_call || evt.tool || evt) as Record<string, unknown>;
          const callId = String(toolObj.callID || toolObj.id || evt.id || `kilo-tc-${Date.now()}`);
          const toolName = String(toolObj.tool || toolObj.name || 'kilo_tool');
          const state = (toolObj.state && typeof toolObj.state === 'object'
            ? toolObj.state
            : {}) as Record<string, unknown>;
          const argsObj = (state.input && typeof state.input === 'object'
            ? state.input
            : toolObj.input && typeof toolObj.input === 'object'
            ? toolObj.input
            : {}) as Record<string, unknown>;

          if (!seenToolIds.has(callId)) {
            seenToolIds.add(callId);
            emitUnified('tool_call_started', `Kilo · ${toolName}`);
            sendEvent('tool_call', { id: callId, name: toolName, arguments: argsObj });
            streamedAny = true;
          }

          const stateStatus = String(state.status || toolObj.status || '').toLowerCase();
          if (stateStatus === 'completed' || stateStatus === 'error' || state.output !== undefined || evt.output !== undefined) {
            const output = String(state.output ?? evt.output ?? state.error ?? '');
            const modifiedPath = typeof argsObj.filePath === 'string'
              ? argsObj.filePath
              : typeof argsObj.path === 'string'
              ? argsObj.path
              : undefined;
            const ok = stateStatus !== 'error';
            emitUnified(ok ? 'tool_call_completed' : 'tool_call_failed', `Kilo · ${toolName}`);
            if (ok && modifiedPath) {
              emitUnified('file_changed', modifiedPath);
              recordAudit('kilo.file_change', modifiedPath, true, `Kilo tool ${toolName}`);
            }
            sendEvent('tool_result', {
              id: callId,
              name: toolName,
              ok,
              output: output.slice(0, 12000),
              modifiedPath,
            });
          }
        }

        if (Array.isArray(evt.plan) || Array.isArray(evt.steps) || Array.isArray(evt.todos)) {
          const rawSteps = (evt.plan || evt.steps || evt.todos) as Array<Record<string, unknown>>;
          const normalized = rawSteps
            .map((s) => ({
              content: String(s.content || s.title || s.text || '').trim(),
              status:
                s.status === 'completed' || s.status === 'done'
                  ? 'completed'
                  : s.status === 'in_progress' || s.status === 'running'
                  ? 'in_progress'
                  : 'pending',
              priority: typeof s.priority === 'string' ? s.priority : undefined,
            }))
            .filter((s) => s.content);
          if (normalized.length > 0) {
            sendEvent('plan_steps', { steps: normalized });
            streamedAny = true;
          }
        }

        if (typeof evt.text === 'string' && evt.text) {
          sendEvent('token', { delta: evt.text });
          streamedAny = true;
        } else if (typeof evt.content === 'string' && evt.content) {
          sendEvent('token', { delta: evt.content });
          streamedAny = true;
        } else if (typeof evt.delta === 'string' && evt.delta) {
          sendEvent('token', { delta: evt.delta });
          streamedAny = true;
        } else if (part && String(part.type || '') === 'text' && typeof part.text === 'string' && part.text) {
          sendEvent('token', { delta: part.text });
          streamedAny = true;
        }
      };

      return new Promise<EngineRunResult>((resolve) => {
        let settled = false;
        const finish = (result: EngineRunResult) => {
          if (settled) return;
          settled = true;
          resolve(result);
        };

        let child;
        try {
          child = spawn('kilo', kiloArgs, {
            cwd: WORKSPACE_ROOT,
            shell: false,
            stdio: ['ignore', 'pipe', 'pipe'],
          });
        } catch (err) {
          finish({
            ok: false,
            streamedAny: false,
            errorMessage: `Kilo CLI unavailable or failed: ${err instanceof Error ? err.message : String(err)}`,
          });
          return;
        }

        const onAbort = () => {
          try {
            child.kill('SIGTERM');
          } catch {
            // ignore
          }
        };
        controller.signal.addEventListener('abort', onAbort, { once: true });

        let outBuf = '';
        child.stdout.setEncoding('utf-8');
        child.stdout.on('data', (chunk: string) => {
          outBuf += chunk;
          const lines = outBuf.split(/\r?\n/);
          outBuf = lines.pop() ?? '';
          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed) continue;
            try {
              processKiloJsonEvent(JSON.parse(trimmed) as Record<string, unknown>);
            } catch {
              sendEvent('token', { delta: line + '\n' });
              streamedAny = true;
            }
          }
        });

        let stderrBuf = '';
        child.stderr.setEncoding('utf-8');
        child.stderr.on('data', (chunk: string) => {
          stderrBuf += chunk;
        });

        child.on('error', (err) => {
          finish({
            ok: false,
            streamedAny,
            errorMessage: `Kilo CLI unavailable: ${err.message}`,
          });
        });

        child.on('close', (code) => {
          if (outBuf.trim()) {
            try {
              processKiloJsonEvent(JSON.parse(outBuf.trim()) as Record<string, unknown>);
            } catch {
              sendEvent('token', { delta: outBuf });
              streamedAny = true;
            }
          }
          if (stderrBuf.trim() && streamedAny) {
            sendEvent('thought', { delta: stderrBuf.trim().slice(0, 4000) });
          }
          if (code !== 0 && code !== null && !controller.signal.aborted) {
            finish({
              ok: false,
              streamedAny,
              errorMessage: `Kilo CLI exited with code ${code}${stderrBuf.trim() ? `: ${stderrBuf.trim().slice(0, 300)}` : ''}`,
            });
          } else {
            sendEvent('done', {
              stopReason: controller.signal.aborted ? 'cancelled' : 'kilo_finished',
              model: targetModel || 'kilo/kilo-auto/free',
              usage: { latencyMs: Date.now() - streamStartedAt },
              backups: [],
            });
            finish({ ok: true, streamedAny });
          }
        });
      });
    };

    const runOllamaEngine = async (selectedModel: string): Promise<EngineRunResult> => {
      const readOnlyMode =
        mode === 'plan' ||
        mode === 'ask' ||
        role === 'architect' ||
        role === 'code_review' ||
        role === 'documentation';
      const availableTools = enableTools
        ? readOnlyMode
          ? AGENT_TOOLS.filter((t) => !['write_file', 'edit_file'].includes(t.function.name))
          : AGENT_TOOLS
        : undefined;

      const conv: Array<Record<string, unknown>> = [
        { role: 'system', content: systemPrompt },
        ...messages.map((m: Record<string, unknown>) => ({
          role: m.role,
          content: m.content,
        })),
      ];

      const backups: BackupSnapshot[] = [];
      let totalPromptTokens = 0;
      let totalEvalTokens = 0;
      let totalEvalNs = 0;
      let streamedAny = false;

      const finishUsage = () => {
        const latencyMs = Date.now() - streamStartedAt;
        const tokensPerSec =
          totalEvalTokens > 0 && totalEvalNs > 0
            ? Number(((totalEvalTokens / totalEvalNs) * 1e9).toFixed(1))
            : totalEvalTokens > 0 && latencyMs > 0
            ? Number(((totalEvalTokens / latencyMs) * 1000).toFixed(1))
            : undefined;
        return {
          promptTokens: totalPromptTokens,
          evalTokens: totalEvalTokens,
          latencyMs,
          tokensPerSec,
        };
      };

      try {
        for (let step = 0; step < 8; step++) {
          const payload: Record<string, unknown> = {
            model: selectedModel,
            messages: conv,
            stream: true,
            keep_alive: keepAlive,
            options: {
              temperature: Number(temperature) || 0.2,
              num_ctx: Number(numCtx) || 32768,
            },
          };
          if (availableTools && availableTools.length > 0) {
            payload.tools = availableTools;
          }

          const upstream = await fetch(`${baseUrl}/api/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
            signal: controller.signal,
          });

          if (!upstream.ok || !upstream.body) {
            const errText = await upstream.text().catch(() => '');
            return {
              ok: false,
              streamedAny,
              errorMessage: errText || `Ollama returned HTTP ${upstream.status} at ${baseUrl}`,
            };
          }

          const reader = upstream.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';
          let assistantContent = '';
          const collectedToolCalls: Array<Record<string, unknown>> = [];
          const thinkState = { inThink: false, carry: '' };

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() ?? '';
            for (const line of lines) {
              if (!line.trim()) continue;
              let evt: Record<string, unknown>;
              try {
                evt = JSON.parse(line) as Record<string, unknown>;
              } catch {
                continue;
              }
              const msg = (evt.message && typeof evt.message === 'object' ? evt.message : {}) as Record<string, unknown>;
              if (typeof msg.thinking === 'string' && msg.thinking) {
                sendEvent('thought', { delta: msg.thinking });
                streamedAny = true;
              }
              if (typeof msg.content === 'string' && msg.content) {
                const { contentDelta, thinkingDelta } = splitThinkingStream(msg.content, thinkState);
                if (thinkingDelta) {
                  sendEvent('thought', { delta: thinkingDelta });
                  streamedAny = true;
                }
                if (contentDelta) {
                  assistantContent += contentDelta;
                  sendEvent('token', { delta: contentDelta });
                  streamedAny = true;
                }
              }
              if (Array.isArray(msg.tool_calls) && msg.tool_calls.length > 0) {
                for (const tc of msg.tool_calls) {
                  if (tc && typeof tc === 'object') collectedToolCalls.push(tc as Record<string, unknown>);
                }
              }
              if (evt.done) {
                totalPromptTokens += Number(evt.prompt_eval_count) || 0;
                totalEvalTokens += Number(evt.eval_count) || 0;
                totalEvalNs += Number(evt.eval_duration) || 0;
              }
            }
          }

          if (thinkState.carry) {
            if (thinkState.inThink) sendEvent('thought', { delta: thinkState.carry });
            else {
              assistantContent += thinkState.carry;
              sendEvent('token', { delta: thinkState.carry });
              streamedAny = true;
            }
          }

          if (collectedToolCalls.length === 0) {
            const finalUsage = finishUsage();
            emitUnified('usage_updated', `${finalUsage.promptTokens}+${finalUsage.evalTokens} tok · ${finalUsage.latencyMs}ms`);
            sendEvent('done', {
              stopReason: 'end_turn',
              model: selectedModel,
              usage: finalUsage,
              backups,
            });
            return { ok: true, streamedAny };
          }

          conv.push({
            role: 'assistant',
            content: assistantContent,
            tool_calls: collectedToolCalls,
          });

          const parsedCalls = collectedToolCalls.map((tc, idx) => {
            const fn = (tc.function && typeof tc.function === 'object' ? tc.function : {}) as Record<string, unknown>;
            const toolName = String(fn.name || '');
            let args: Record<string, unknown> = {};
            if (typeof fn.arguments === 'string') {
              try {
                args = JSON.parse(fn.arguments) as Record<string, unknown>;
              } catch {
                args = {};
              }
            } else if (fn.arguments && typeof fn.arguments === 'object') {
              args = fn.arguments as Record<string, unknown>;
            }
            const callId = String(tc.id || `tc_${step}_${idx}`);
            return { callId, toolName, args };
          });

          const READ_ONLY_PARALLEL_SET = new Set(['list_files', 'read_file', 'search_code', 'git_status', 'git_diff']);
          const allParallelReads =
            parsedCalls.length > 1 && parsedCalls.every((c) => READ_ONLY_PARALLEL_SET.has(c.toolName));

          if (allParallelReads) {
            for (const c of parsedCalls) {
              emitUnified('tool_call_started', c.toolName);
              sendEvent('tool_call', { id: c.callId, name: c.toolName, arguments: c.args });
              streamedAny = true;
            }
            const readResults = await Promise.all(
              parsedCalls.map(async (c) => {
                const t0 = Date.now();
                const out = await executeReadOnlyTool(c.toolName, c.args);
                return { ...c, ...out, durationMs: Date.now() - t0 };
              })
            );
            for (const r of readResults) {
              emitUnified(r.ok ? 'tool_call_completed' : 'tool_call_failed', `${r.toolName} (${r.durationMs}ms)`);
              sendEvent('tool_result', {
                id: r.callId,
                name: r.toolName,
                ok: r.ok,
                output: r.output,
                durationMs: r.durationMs,
              });
              conv.push({ role: 'tool', name: r.toolName, content: r.output });
            }
            continue;
          }

          let awaitingApproval = false;
          for (const c of parsedCalls) {
            const { callId, toolName, args } = c;
            emitUnified('tool_call_started', toolName);
            sendEvent('tool_call', { id: callId, name: toolName, arguments: args });
            streamedAny = true;
            const t0 = Date.now();

            if (toolName === 'write_file' || toolName === 'edit_file') {
              if (readOnlyMode) {
                const deniedMsg = `Blocked ${toolName} in read-only ${mode}/${role} mode.`;
                emitUnified('tool_call_failed', deniedMsg);
                sendEvent('tool_result', {
                  id: callId,
                  name: toolName,
                  ok: false,
                  output: deniedMsg,
                  durationMs: Date.now() - t0,
                });
                conv.push({ role: 'tool', name: toolName, content: deniedMsg });
                continue;
              }
              const prep = await prepareMutatingTool(toolName, args);
              if (!prep.ok) {
                const errMsg = prep.error || 'Could not prepare edit';
                emitUnified('tool_call_failed', `${toolName}: ${errMsg}`);
                sendEvent('tool_result', {
                  id: callId,
                  name: toolName,
                  ok: false,
                  output: errMsg,
                  durationMs: Date.now() - t0,
                });
                conv.push({ role: 'tool', name: toolName, content: errMsg });
                continue;
              }
              if (permissionMode === 'supervised') {
                awaitingApproval = true;
                emitUnified('permission_requested', `${toolName} -> ${prep.relPath}`);
                sendEvent('approval_required', {
                  id: callId,
                  name: toolName,
                  path: prep.relPath,
                  arguments: args,
                  diff: prep.diff,
                });
                conv.push({
                  role: 'tool',
                  name: toolName,
                  content: `Pending user approval to modify ${prep.relPath}.`,
                });
                continue;
              }
              const snapshot = await applyPreparedEdit(prep.relPath, prep.afterText);
              backups.push(snapshot);
              const dur = Date.now() - t0;
              emitUnified('file_changed', prep.relPath);
              emitUnified('tool_call_completed', `${toolName} -> ${prep.relPath} (${dur}ms)`);
              recordAudit('agent.autonomous_edit', prep.relPath, true, `${toolName} via ${selectedModel}`);
              const appliedMsg = `Applied ${toolName} to ${prep.relPath}\n${prep.diff}`;
              sendEvent('tool_result', {
                id: callId,
                name: toolName,
                ok: true,
                output: appliedMsg,
                modifiedPath: prep.relPath,
                durationMs: dur,
              });
              conv.push({ role: 'tool', name: toolName, content: appliedMsg });
            } else {
              const toolRes = await executeReadOnlyTool(toolName, args);
              const dur = Date.now() - t0;
              emitUnified(toolRes.ok ? 'tool_call_completed' : 'tool_call_failed', `${toolName} (${dur}ms)`);
              sendEvent('tool_result', {
                id: callId,
                name: toolName,
                ok: toolRes.ok,
                output: toolRes.output,
                durationMs: dur,
              });
              conv.push({ role: 'tool', name: toolName, content: toolRes.output });
            }
          }

          if (awaitingApproval) {
            const finalUsage = finishUsage();
            emitUnified('usage_updated', `${finalUsage.promptTokens}+${finalUsage.evalTokens} tok · ${finalUsage.latencyMs}ms`);
            sendEvent('done', {
              stopReason: 'approval_pending',
              model: selectedModel,
              usage: finalUsage,
              backups,
            });
            return { ok: true, streamedAny };
          }
        }

        sendEvent('done', {
          stopReason: 'max_steps',
          model: selectedModel,
          usage: finishUsage(),
          backups,
        });
        return { ok: true, streamedAny };
      } catch (err) {
        if ((err as { name?: string })?.name === 'AbortError') {
          sendEvent('done', { stopReason: 'cancelled', model: selectedModel, usage: finishUsage(), backups });
          return { ok: true, streamedAny };
        }
        const detail = err instanceof Error ? err.message : String(err);
        return {
          ok: false,
          streamedAny,
          errorMessage: `Ollama unavailable at ${baseUrl}: ${detail}`,
        };
      }
    };

    // Route Selection (Hybrid Auto vs Explicit) with Local-Only Privacy enforcement
    let primary: 'ollama' | 'kilo' = requestedBackend === 'kilo' ? 'kilo' : 'ollama';
    let primaryModel = primary === 'kilo' ? pickKiloModel() : pickOllamaModel();
    let routeReason =
      requestedBackend === 'kilo'
        ? 'Explicit Kilo CLI runtime'
        : 'Explicit Ollama Native runtime';
    let fallbackEngine: 'ollama' | 'kilo' | null = null;
    let fallbackModel = '';

    if (requestedBackend === 'hybrid') {
      if (requestedModelStr.startsWith('kilo/') && kiloInstalled && privacyMode !== 'local_only') {
        primary = 'kilo';
        primaryModel = requestedModelStr;
        routeReason = 'Hybrid selected Kilo model';
        if (ollamaReachable) {
          fallbackEngine = 'ollama';
          fallbackModel = installedOllamaModels[0] || 'qwen2.5-coder:7b';
        }
      } else if (ollamaReachable && installedOllamaModels.length > 0) {
        primary = 'ollama';
        primaryModel = pickOllamaModel();
        routeReason = 'Hybrid local-first (Ollama Native + supervised workspace tools)';
        if (kiloInstalled && privacyMode !== 'local_only') {
          fallbackEngine = 'kilo';
          fallbackModel = 'kilo/kilo-auto/free';
        }
      } else if (kiloInstalled && privacyMode !== 'local_only') {
        primary = 'kilo';
        primaryModel = requestedModelStr.startsWith('kilo/') ? requestedModelStr : 'kilo/kilo-auto/free';
        routeReason = 'Hybrid cloud-free fallback (Ollama offline, routing via Kilo CLI)';
      } else {
        primary = 'ollama';
        primaryModel = pickOllamaModel();
        routeReason =
          privacyMode === 'local_only'
            ? 'Local-Only Privacy Mode (cloud fallbacks disabled)'
            : 'Hybrid local target (neither Ollama nor Kilo CLI responded yet)';
      }
    }

    const isPrimaryCloud = primary === 'kilo' && !primaryModel.startsWith('ollama/');
    if (privacyMode === 'local_only' && isPrimaryCloud) {
      emitUnified('response_failed', `Blocked cloud model "${primaryModel}" in Local-Only Privacy Mode`);
      sendEvent('error', {
        error: `Local-Only Privacy Mode blocked cloud model "${primaryModel}". Select a local Ollama model or switch privacy mode to Standard.`,
      });
      ACTIVE_CHAT_REQUESTS.delete(requestId);
      return res.end();
    }

    // Secret redaction pass before outbound cloud calls
    if (isPrimaryCloud || !isLocalEndpointUrl(baseUrl)) {
      let redactedTotal = 0;
      for (const m of messages as Array<Record<string, unknown>>) {
        if (typeof m.content === 'string') {
          const r = redactSecrets(m.content);
          if (r.redactedCount > 0) {
            m.content = r.text;
            redactedTotal += r.redactedCount;
          }
        }
      }
      if (redactedTotal > 0) {
        emitUnified('context_ready', `Redacted ${redactedTotal} secret/token pattern(s) before outbound dispatch`);
      }
    }

    const locality: 'local' | 'cloud' = isPrimaryCloud ? 'cloud' : 'local';
    emitUnified('model_selected', `${primary} · ${primaryModel} (${locality})`);
    sendEvent('route_info', {
      requestedBackend,
      activeBackend: primary,
      model: primaryModel,
      reason: routeReason,
      locality,
      requestId,
    });

    const firstResult =
      primary === 'kilo' ? await runKiloEngine(primaryModel) : await runOllamaEngine(primaryModel);

    if (firstResult.ok) {
      emitUnified(
        controller.signal.aborted ? 'response_cancelled' : 'response_completed',
        `${primary} finished in ${Date.now() - streamStartedAt}ms`
      );
    } else if (!controller.signal.aborted) {
      if (
        requestedBackend === 'hybrid' &&
        !firstResult.streamedAny &&
        fallbackEngine
      ) {
        const fbLocality: 'local' | 'cloud' =
          fallbackEngine === 'kilo' && !fallbackModel.startsWith('ollama/') ? 'cloud' : 'local';
        emitUnified('model_selected', `Fallback -> ${fallbackEngine} · ${fallbackModel}`);
        sendEvent('route_info', {
          requestedBackend,
          activeBackend: fallbackEngine,
          model: fallbackModel,
          fallbackFrom: primary,
          locality: fbLocality,
          requestId,
          reason: `Auto-fallback to ${fallbackEngine === 'kilo' ? 'Kilo CLI' : 'Ollama Native'} after ${primary} error`,
        });
        const secondResult =
          fallbackEngine === 'kilo'
            ? await runKiloEngine(fallbackModel)
            : await runOllamaEngine(fallbackModel);
        if (!secondResult.ok) {
          emitUnified('response_failed', secondResult.errorMessage || 'Fallback failed');
          sendEvent('error', {
            error: `${secondResult.errorMessage || 'Fallback failed'}\nPrimary (${primary}) also reported: ${firstResult.errorMessage || 'error'}`,
          });
        } else {
          emitUnified('response_completed', `${fallbackEngine} fallback finished`);
        }
      } else {
        const hint =
          primary === 'kilo' && !kiloInstalled
            ? " Install 'kilo' CLI or switch backend to Hybrid Auto / Ollama Native."
            : primary === 'ollama' && !ollamaReachable
            ? ' Start `ollama serve` or configure a reachable Ollama URL in Ollama & Kilo (or install Kilo CLI for Hybrid fallback).'
            : '';
        emitUnified('response_failed', firstResult.errorMessage || 'Execution failed');
        sendEvent('error', { error: `${firstResult.errorMessage || 'Execution failed'}${hint}` });
      }
    }

    ACTIVE_CHAT_REQUESTS.delete(requestId);
    if (!res.writableEnded) {
      res.end();
    }
  });

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.join(WORKSPACE_ROOT, 'dist');
    app.use(express.static(distDir));
    app.get('/{*splat}', (_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, HOST, () => {
    console.log(`KALI IDE dev server listening on http://${HOST}:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start KALI IDE server:', err);
  process.exit(1);
});
