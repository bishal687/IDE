import express, { type Request, type Response } from 'express';
import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const execFileAsync = promisify(execFile);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WORKSPACE_ROOT = path.resolve(__dirname);
const PORT = Number(process.env.PORT) || 3000;
const HOST = '0.0.0.0';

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

async function detectKiloCli(): Promise<{
  installed: boolean;
  version: string | null;
  authStatus: string;
  models: string[];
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
    return { installed: false, version: null, authStatus: 'not installed', models: [] };
  }
  const versionLine = ver.out.split(/\r?\n/).find((l) => l.trim())?.trim() ?? (ver.ok ? 'detected' : null);

  const auth = await probe(['auth', 'status'], 3500);
  const authStatus = auth.ok && auth.out ? auth.out.split(/\r?\n/)[0].slice(0, 100) : 'unknown';

  const modelsRes = await probe(['models'], 6000);
  const models: string[] = [];
  if (modelsRes.ok && modelsRes.out) {
    for (const line of modelsRes.out.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (trimmed && !trimmed.toLowerCase().startsWith('available') && trimmed.includes('/')) {
        models.push(trimmed.split(/\s+/)[0]);
      }
    }
  }
  return {
    installed: Boolean(versionLine),
    version: versionLine,
    authStatus,
    models: Array.from(new Set(models)).slice(0, 120),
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
      return res.json({ ok: true, path: toRelWorkspace(target), size: Buffer.byteLength(content, 'utf-8') });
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
      return res.json({ ok: true, path: toRelWorkspace(target) });
    } catch (err) {
      return res.status(400).json({ error: String(err) });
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
    res.json({ ok: true, restored });
  });

  app.get('/api/workspace/search', async (req: Request, res: Response) => {
    const q = typeof req.query.q === 'string' ? req.query.q : '';
    const hits = await searchWorkspace(q, 100);
    res.json({ query: q, hits });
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
    const [globalPath, projectPath, rules, cli] = await Promise.all([
      resolveKiloPath('global'),
      resolveKiloPath('project'),
      discoverKiloRules(),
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

  // --- AI Chatting: Prompt Enhancer, Tool Approval Execution, Streaming Agent Loop & Kilo CLI ---
  app.post('/api/chat/enhance', async (req: Request, res: Response) => {
    const baseUrl = normalizeOllamaBase(req.body?.baseUrl);
    const model = typeof req.body?.model === 'string' ? req.body.model.trim() : '';
    const prompt = typeof req.body?.prompt === 'string' ? req.body.prompt.trim() : '';
    if (!prompt) return res.status(400).json({ error: 'Prompt is empty' });

    if (model) {
      try {
        const upstream = await fetch(`${baseUrl}/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            model,
            stream: false,
            messages: [
              {
                role: 'system',
                content:
                  'Rewrite the developer prompt into a crisp, concrete engineering instruction with scope, edge cases, and expected verification. Return only the enhanced prompt.',
              },
              { role: 'user', content: prompt },
            ],
            options: { temperature: 0.2 },
          }),
          signal: AbortSignal.timeout(25000),
        });
        if (upstream.ok) {
          const data = (await upstream.json()) as Record<string, unknown>;
          const msg = (data.message && typeof data.message === 'object' ? data.message : {}) as Record<string, unknown>;
          const enhanced = String(msg.content || '').trim();
          if (enhanced) return res.json({ enhanced, source: 'ollama' });
        }
      } catch {
        // Fallback to structured template below
      }
    }
    const structured =
      `${prompt}\n\nRequirements:\n- Inspect the relevant files before proposing changes.\n- Preserve existing public interfaces and handle error states cleanly.\n- Identify exact verification steps or tests to run after changes.`;
    return res.json({ enhanced: structured, source: 'template' });
  });

  app.post('/api/chat/apply-tool', async (req: Request, res: Response) => {
    const { name, arguments: rawArgs } = req.body ?? {};
    const args = rawArgs && typeof rawArgs === 'object' ? (rawArgs as Record<string, unknown>) : {};
    const prep = await prepareMutatingTool(String(name || ''), args);
    if (!prep.ok) {
      return res.status(400).json({ ok: false, error: prep.error || 'Failed to prepare edit' });
    }
    try {
      const snapshot = await applyPreparedEdit(prep.relPath, prep.afterText);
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
      backend = 'ollama',
      baseUrl: rawBaseUrl,
      model,
      messages,
      mode = 'code',
      role = 'code',
      permissionMode = 'trusted',
      enableTools = true,
      numCtx = 32768,
      temperature = 0.2,
      keepAlive = '10m',
    } = req.body ?? {};

    if (!Array.isArray(messages) || messages.length === 0) {
      return res.status(400).json({ error: 'messages array is required' });
    }

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');

    const sendEvent = (event: string, data: unknown) => {
      if (!res.writableEnded) {
        res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
      }
    };

    const controller = new AbortController();
    req.on('close', () => controller.abort());

    // Optional Kilo CLI execution path
    if (backend === 'kilo') {
      const userLast = [...messages].reverse().find((m) => m.role === 'user');
      const promptText = String(userLast?.content || '');
      try {
        const kiloArgs = ['run', '--format', 'json'];
        if (typeof model === 'string' && model.trim()) {
          kiloArgs.push('--model', model.includes('/') ? model.trim() : `ollama/${model.trim()}`);
        }
        kiloArgs.push(promptText);
        const { stdout, stderr } = await execFileAsync('kilo', kiloArgs, {
          cwd: WORKSPACE_ROOT,
          timeout: 120000,
          signal: controller.signal,
        });
        for (const line of stdout.split(/\r?\n/)) {
          if (!line.trim()) continue;
          try {
            const evt = JSON.parse(line) as Record<string, unknown>;
            if (typeof evt.text === 'string') sendEvent('token', { delta: evt.text });
            else if (typeof evt.content === 'string') sendEvent('token', { delta: evt.content });
          } catch {
            sendEvent('token', { delta: line + '\n' });
          }
        }
        if (stderr.trim()) sendEvent('thought', { delta: stderr.trim() });
        sendEvent('done', { stopReason: 'kilo_finished', backups: [] });
        return res.end();
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        sendEvent('error', {
          error: `Kilo CLI unavailable or failed: ${msg}. Switch backend to Ollama Native or install 'kilo' CLI.`,
        });
        return res.end();
      }
    }

    const baseUrl = normalizeOllamaBase(rawBaseUrl);
    const selectedModel = typeof model === 'string' && model.trim() ? model.trim() : 'qwen2.5-coder:7b';
    const readOnlyMode = mode === 'plan' || mode === 'ask' || role === 'architect' || role === 'code_review' || role === 'documentation';
    const availableTools = enableTools
      ? readOnlyMode
        ? AGENT_TOOLS.filter((t) => !['write_file', 'edit_file'].includes(t.function.name))
        : AGENT_TOOLS
      : undefined;

    const rules = await discoverKiloRules();
    const rulesSummary = rules.length
      ? `\n\nActive Kilo/AGENTS project rules:\n${rules
          .slice(0, 4)
          .map((r) => `- [${r.scope}] ${r.name}: ${r.preview}`)
          .join('\n')}`
      : '';

    const systemPrompt =
      (ROLE_SYSTEM_PROMPTS[role] || ROLE_SYSTEM_PROMPTS[mode] || ROLE_SYSTEM_PROMPTS.code) + rulesSummary;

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

    try {
      for (let step = 0; step < 6; step++) {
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
          sendEvent('error', {
            error: errText || `Ollama returned HTTP ${upstream.status} at ${baseUrl}`,
          });
          return res.end();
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
            }
            if (typeof msg.content === 'string' && msg.content) {
              const { contentDelta, thinkingDelta } = splitThinkingStream(msg.content, thinkState);
              if (thinkingDelta) sendEvent('thought', { delta: thinkingDelta });
              if (contentDelta) {
                assistantContent += contentDelta;
                sendEvent('token', { delta: contentDelta });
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
            }
          }
        }

        if (thinkState.carry) {
          if (thinkState.inThink) sendEvent('thought', { delta: thinkState.carry });
          else {
            assistantContent += thinkState.carry;
            sendEvent('token', { delta: thinkState.carry });
          }
        }

        if (collectedToolCalls.length === 0) {
          sendEvent('done', {
            stopReason: 'end_turn',
            model: selectedModel,
            usage: { promptTokens: totalPromptTokens, evalTokens: totalEvalTokens },
            backups,
          });
          return res.end();
        }

        conv.push({
          role: 'assistant',
          content: assistantContent,
          tool_calls: collectedToolCalls,
        });

        let awaitingApproval = false;
        for (let idx = 0; idx < collectedToolCalls.length; idx++) {
          const tc = collectedToolCalls[idx];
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
          sendEvent('tool_call', { id: callId, name: toolName, arguments: args });

          if (toolName === 'write_file' || toolName === 'edit_file') {
            if (readOnlyMode) {
              const deniedMsg = `Blocked ${toolName} in read-only ${mode}/${role} mode.`;
              sendEvent('tool_result', { id: callId, name: toolName, ok: false, output: deniedMsg });
              conv.push({ role: 'tool', name: toolName, content: deniedMsg });
              continue;
            }
            const prep = await prepareMutatingTool(toolName, args);
            if (!prep.ok) {
              const errMsg = prep.error || 'Could not prepare edit';
              sendEvent('tool_result', { id: callId, name: toolName, ok: false, output: errMsg });
              conv.push({ role: 'tool', name: toolName, content: errMsg });
              continue;
            }
            if (permissionMode === 'supervised') {
              awaitingApproval = true;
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
            const appliedMsg = `Applied ${toolName} to ${prep.relPath}\n${prep.diff}`;
            sendEvent('tool_result', {
              id: callId,
              name: toolName,
              ok: true,
              output: appliedMsg,
              modifiedPath: prep.relPath,
            });
            conv.push({ role: 'tool', name: toolName, content: appliedMsg });
          } else {
            const toolRes = await executeReadOnlyTool(toolName, args);
            sendEvent('tool_result', {
              id: callId,
              name: toolName,
              ok: toolRes.ok,
              output: toolRes.output,
            });
            conv.push({ role: 'tool', name: toolName, content: toolRes.output });
          }
        }

        if (awaitingApproval) {
          sendEvent('done', {
            stopReason: 'approval_pending',
            model: selectedModel,
            usage: { promptTokens: totalPromptTokens, evalTokens: totalEvalTokens },
            backups,
          });
          return res.end();
        }
      }

      sendEvent('done', {
        stopReason: 'max_steps',
        model: selectedModel,
        usage: { promptTokens: totalPromptTokens, evalTokens: totalEvalTokens },
        backups,
      });
      return res.end();
    } catch (err) {
      if ((err as { name?: string })?.name === 'AbortError') {
        sendEvent('done', { stopReason: 'cancelled', backups });
        return res.end();
      }
      const detail = err instanceof Error ? err.message : String(err);
      sendEvent('error', { error: `Ollama unavailable at ${baseUrl}: ${detail}` });
      return res.end();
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
