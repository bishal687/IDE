import { type DragEvent, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeftRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  FileCode2,
  Files,
  GitBranch,
  GitFork,
  ListChecks,
  Lock,
  Paperclip,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Square,
  Terminal,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';
import type {
  AgentMode,
  AgentRole,
  BackupSnapshot,
  ChatBackend,
  ChatMessage,
  ContextAttachment,
  DiagnosticItem,
  KiloStatus,
  ModelRoleKey,
  OllamaStatus,
  OpenTab,
  PermissionMode,
  PlanStepItem,
  PrivacyMode,
  RoleModelsMap,
  RouteInfo,
  ToolCardItem,
  TreeEntry,
  UnifiedStreamEvent,
  WorkspaceCommandResult,
} from '../types/ide';
import {
  estimateTokens,
  parseProseBlocks,
  splitMarkdownSegments,
  tokenizeInlineMarkdown,
} from '../utils/markdown';
import { syntaxClassForKind, tokenizeCodeLine } from '../utils/syntax';
import { redactSecrets } from '../utils/workspaceSecurity';

interface ChatAgentPaneProps {
  ollamaBaseUrl: string;
  ollamaStatus: OllamaStatus | null;
  kiloStatus: KiloStatus | null;
  activeTab: OpenTab | null;
  tree: TreeEntry[];
  workspaceRootName: string;
  workspaceSummary: string;
  attachments: ContextAttachment[];
  onAttachQuick: (kind: 'active_file' | 'git_diff' | 'tree' | 'kilo_rules') => Promise<void>;
  onAttachFile: (path: string) => void;
  onAttachCustom?: (attachment: ContextAttachment) => void;
  onAttachOpenTabs?: () => void;
  onAttachDiagnostics?: () => void;
  openTabsCount?: number;
  latestDiagnostics?: DiagnosticItem[];
  onDiagnosticsUpdate?: (items: DiagnosticItem[], command: string) => void;
  onRemoveAttachment: (id: string) => void;
  onClearAttachments: () => void;
  roleModels: RoleModelsMap;
  privacyMode?: PrivacyMode;
  onTogglePrivacyMode?: () => void;
  inspectorOpen: boolean;
  onToggleInspector: () => void;
  onOpenModelsView: () => void;
  backend: ChatBackend;
  onChangeBackend: (backend: ChatBackend) => void;
  model: string;
  onChangeModel: (model: string) => void;
  mode: AgentMode;
  onChangeMode: (mode: AgentMode) => void;
  role: AgentRole;
  onChangeRole: (role: AgentRole) => void;
  permissionMode: PermissionMode;
  onChangePermissionMode: (perm: PermissionMode) => void;
  messages: ChatMessage[];
  onChangeMessages: (updater: (prev: ChatMessage[]) => ChatMessage[]) => void;
  onNewSession: () => void;
  onForkSession: () => void;
  onBranchFromMessage?: (msgIndex: number) => void;
  onOpenFile: (path: string) => void;
  onOpenDiff: (path?: string) => void;
  onInsertIntoEditor: (code: string) => void;
  onWorkspaceMutated: (paths?: string[]) => Promise<void>;
  externalQueuedPrompt: { id: string; text: string; role?: AgentRole; attachment?: ContextAttachment } | null;
  onConsumeQueuedPrompt: () => void;
}

const MODE_LIST: Array<{ id: AgentMode; label: string }> = [
  { id: 'code', label: 'Code' },
  { id: 'plan', label: 'Plan' },
  { id: 'ask', label: 'Ask' },
  { id: 'debug', label: 'Debug' },
];

const ROLE_OPTIONS: Array<{ id: AgentRole; label: string }> = [
  { id: 'code', label: 'Coding Agent' },
  { id: 'architect', label: 'Architect' },
  { id: 'orchestrator', label: 'Orchestrator' },
  { id: 'code_review', label: 'Code Review' },
  { id: 'documentation', label: 'Docs Writer' },
];

const PERMISSION_OPTIONS: Array<{ id: PermissionMode; label: string }> = [
  { id: 'supervised', label: 'Supervised' },
  { id: 'trusted', label: 'Trusted' },
  { id: 'autonomous', label: 'Autonomous' },
];

const SLASH_COMMANDS: Array<{ cmd: string; args?: string; desc: string }> = [
  { cmd: '/hybrid', desc: 'Use Hybrid Auto (Ollama local-first + Kilo CLI fallback)' },
  { cmd: '/ollama', desc: 'Switch runtime exclusively to Local Ollama Native' },
  { cmd: '/kilo', desc: 'Switch runtime exclusively to Kilo CLI' },
  { cmd: '/code', desc: 'Switch to Code mode (workspace edits + verification)' },
  { cmd: '/plan', desc: 'Switch to Plan mode (numbered file-level blueprint)' },
  { cmd: '/ask', desc: 'Switch to Ask mode (read-only Q&A and explanations)' },
  { cmd: '/debug', desc: 'Switch to Debug mode (root-cause trace and minimal fix)' },
  { cmd: '/review', desc: 'Set Code Review role and audit uncommitted Git changes' },
  { cmd: '/diff', desc: 'Attach uncommitted Git diff to prompt context' },
  { cmd: '/enhance', desc: 'Refine your current draft prompt with the fast local model' },
  { cmd: '/check', args: 'tsc | lint | build | py_tests', desc: 'Run safe workspace verification check' },
  { cmd: '/context', desc: 'Toggle Context & Checks inspector drawer' },
  { cmd: '/new', desc: 'Start a fresh chat session' },
  { cmd: '/fork', desc: 'Fork the current chat session' },
  { cmd: '/clear', desc: 'Clear messages in the current chat session' },
  { cmd: '/help', desc: 'Show slash command & @file reference help' },
];

const STARTER_TASKS: Array<{ label: string; mode: AgentMode; role: AgentRole; prompt: string }> = [
  {
    label: 'Inspect architecture',
    mode: 'ask',
    role: 'architect',
    prompt: 'Map the main modules and data flow across this workspace, citing exact file paths.',
  },
  {
    label: 'Review Git changes',
    mode: 'ask',
    role: 'code_review',
    prompt: 'Inspect git_status and git_diff, then report potential bugs or edge cases by severity.',
  },
  {
    label: 'Plan an implementation',
    mode: 'plan',
    role: 'orchestrator',
    prompt: 'Break down the next high-value improvement for this project into concrete file-level steps.',
  },
  {
    label: 'Explain active file',
    mode: 'ask',
    role: 'code',
    prompt: 'Read and explain the currently open file, its responsibilities, and dependencies.',
  },
];

function flattenTreeFiles(entries: TreeEntry[], limit = 300): string[] {
  const files: string[] = [];
  const walk = (nodes: TreeEntry[]) => {
    for (const n of nodes) {
      if (files.length >= limit) return;
      if (n.type === 'file') files.push(n.path);
      else if (n.children) walk(n.children);
    }
  };
  walk(entries);
  return files;
}

function renderInlineText(line: string) {
  const tokens = tokenizeInlineMarkdown(line);
  return tokens.map((tok, i) => {
    if (tok.type === 'code') {
      return (
        <code
          key={i}
          className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-1 py-0.5 font-mono text-[11px] text-[var(--kali-accent-soft)]"
        >
          {tok.value}
        </code>
      );
    }
    if (tok.type === 'link' && tok.href) {
      return (
        <a
          key={i}
          href={tok.href}
          target="_blank"
          rel="noopener noreferrer"
          className="text-[var(--kali-accent-soft)] underline underline-offset-2 hover:text-[var(--kali-accent)]"
        >
          {tok.value}
        </a>
      );
    }
    if (tok.type === 'bold') {
      return (
        <strong key={i} className="font-semibold text-[var(--kali-text)]">
          {tok.value}
        </strong>
      );
    }
    if (tok.type === 'italic') {
      return (
        <em key={i} className="italic">
          {tok.value}
        </em>
      );
    }
    return <span key={i}>{tok.value}</span>;
  });
}

function ProseBlock({ text }: { text: string }) {
  const blocks = parseProseBlocks(text);
  return (
    <div className="space-y-1.5 text-[13px] leading-6 text-[var(--kali-text)]">
      {blocks.map((block, idx) => {
        if (block.kind === 'spacer') return <div key={idx} className="h-1" />;
        if (block.kind === 'heading') {
          return (
            <div
              key={idx}
              className={`font-display pt-1 font-semibold text-[var(--kali-text)] ${
                block.level === 1 ? 'text-sm' : 'text-[13px]'
              }`}
            >
              {renderInlineText(block.content)}
            </div>
          );
        }
        if (block.kind === 'bullet') {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="text-[var(--kali-text-faint)]">•</span>
              <span className="min-w-0 flex-1">{renderInlineText(block.content)}</span>
            </div>
          );
        }
        if (block.kind === 'numbered') {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="font-mono text-xs text-[var(--kali-text-muted)]">{block.num}</span>
              <span className="min-w-0 flex-1">{renderInlineText(block.content)}</span>
            </div>
          );
        }
        if (block.kind === 'table') {
          return (
            <div
              key={idx}
              className="my-2 overflow-x-auto rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)]"
            >
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--kali-border)] bg-[var(--kali-surface)]">
                    {block.headers.map((h, hIdx) => (
                      <th key={hIdx} className="px-2.5 py-1.5 font-semibold text-[var(--kali-text)]">
                        {renderInlineText(h)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--kali-border)]">
                  {block.rows.map((row, rIdx) => (
                    <tr key={rIdx}>
                      {block.headers.map((_, cIdx) => (
                        <td key={cIdx} className="px-2.5 py-1.5 text-[var(--kali-text-muted)]">
                          {renderInlineText(row[cIdx] ?? '')}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        return <p key={idx}>{renderInlineText(block.content)}</p>;
      })}
    </div>
  );
}

export function ChatAgentPane({
  ollamaBaseUrl,
  ollamaStatus,
  kiloStatus,
  activeTab,
  tree,
  workspaceRootName,
  workspaceSummary,
  attachments,
  onAttachQuick,
  onAttachFile,
  onAttachCustom,
  onAttachOpenTabs,
  onAttachDiagnostics,
  openTabsCount = 0,
  latestDiagnostics = [],
  onDiagnosticsUpdate,
  onRemoveAttachment,
  onClearAttachments,
  roleModels,
  privacyMode = 'standard',
  onTogglePrivacyMode,
  inspectorOpen,
  onToggleInspector,
  onOpenModelsView,
  backend,
  onChangeBackend,
  model,
  onChangeModel,
  mode,
  onChangeMode,
  role,
  onChangeRole,
  permissionMode,
  onChangePermissionMode,
  messages,
  onChangeMessages,
  onNewSession,
  onForkSession,
  onBranchFromMessage,
  onOpenFile,
  onOpenDiff,
  onInsertIntoEditor,
  onWorkspaceMutated,
  externalQueuedPrompt,
  onConsumeQueuedPrompt,
}: ChatAgentPaneProps) {
  const [composer, setComposer] = useState('');
  const [contextMenuOpen, setContextMenuOpen] = useState(false);
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [customModelOpen, setCustomModelOpen] = useState(false);
  const [customModelDraft, setCustomModelDraft] = useState('');
  const [slashIndex, setSlashIndex] = useState(0);
  const [mentionIndex, setMentionIndex] = useState(0);
  const [helpOpen, setHelpOpen] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  const [numCtx, setNumCtx] = useState(32768);
  const [temperature, setTemperature] = useState(0.2);
  const [keepAlive, setKeepAlive] = useState('10m');
  const [enableTools, setEnableTools] = useState(true);

  const [streaming, setStreaming] = useState(false);
  const [enhancing, setEnhancing] = useState(false);
  const [syncingKilo, setSyncingKilo] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedThinking, setExpandedThinking] = useState<Record<string, boolean>>({});
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const [expandedEvents, setExpandedEvents] = useState<Record<string, boolean>>({});
  const [confirmRestoreMsgId, setConfirmRestoreMsgId] = useState<string | null>(null);
  const [restoringMsgId, setRestoringMsgId] = useState<string | null>(null);
  const [applyingToolId, setApplyingToolId] = useState<string | null>(null);
  const [inlineCheckLoading, setInlineCheckLoading] = useState<string | null>(null);
  const [inlineCheckResult, setInlineCheckResult] = useState<WorkspaceCommandResult | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const activeRequestIdRef = useRef<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const allFiles = useMemo(() => flattenTreeFiles(tree, 300), [tree]);

  const modelGroups = useMemo(() => {
    const installedOllama = (ollamaStatus?.models ?? [])
      .map((m) => m.name || m.model || '')
      .filter(Boolean);
    const kiloFree = kiloStatus?.cli?.freeModels ?? [];
    const kiloOllama = kiloStatus?.cli?.ollamaModels ?? [];
    const kiloOther = kiloStatus?.cli?.otherModels ?? [];

    if (backend === 'kilo') {
      const mergedOllama = Array.from(
        new Set([...kiloOllama, ...installedOllama.map((n) => `ollama/${n}`)])
      );
      const all = Array.from(new Set([...kiloFree, ...mergedOllama, ...kiloOther]));
      return { kiloFree, ollama: mergedOllama, other: kiloOther, all };
    }

    if (backend === 'hybrid') {
      const mergedOllama = Array.from(
        new Set([...installedOllama, ...kiloOllama.map((m) => m.replace(/^ollama\//, ''))])
      );
      const all = Array.from(new Set([...mergedOllama, ...kiloFree, ...kiloOther]));
      return { kiloFree, ollama: mergedOllama, other: kiloOther, all };
    }

    return {
      kiloFree: [] as string[],
      ollama: installedOllama,
      other: [] as string[],
      all: installedOllama,
    };
  }, [backend, kiloStatus, ollamaStatus]);

  const activeRoleKey: ModelRoleKey = useMemo(() => {
    if (role === 'code_review') return 'code_review';
    if (role === 'documentation') return 'documentation';
    if (mode === 'ask') return 'fast_assistant';
    return 'coding_agent';
  }, [mode, role]);

  const mappedRoleModel = roleModels[activeRoleKey]?.trim() || '';

  // Slash command detection when composer starts with "/" on a single line
  const slashMatch = useMemo(() => {
    if (!composer.startsWith('/') || composer.includes('\n')) return null;
    const token = composer.split(/\s+/)[0].toLowerCase();
    if (composer.includes(' ') && token !== '/') return null;
    return SLASH_COMMANDS.filter((c) => c.cmd.startsWith(token));
  }, [composer]);

  // @file mention detection at the end of composer text
  const mentionQuery = useMemo(() => {
    const m = composer.match(/(?:^|\s)@([^\s]*)$/);
    return m ? m[1] : null;
  }, [composer]);

  const mentionResults = useMemo(() => {
    if (mentionQuery === null) return null;
    const q = mentionQuery.toLowerCase();
    const special = [
      { kind: 'quick' as const, id: 'active_file', label: 'Active Editor File', detail: activeTab?.path || 'none open' },
      { kind: 'quick' as const, id: 'git_diff', label: 'Uncommitted Git Diff', detail: 'git diff' },
      { kind: 'quick' as const, id: 'tree', label: 'Workspace Structure', detail: workspaceRootName },
      { kind: 'quick' as const, id: 'kilo_rules', label: 'Kilo Rules & AGENTS.md', detail: `${kiloStatus?.rules?.length ?? 0} file(s)` },
    ].filter((s) => s.label.toLowerCase().includes(q) || s.id.includes(q));

    const matchedFiles = allFiles
      .filter((f) => f.toLowerCase().includes(q))
      .slice(0, 8)
      .map((path) => ({ kind: 'file' as const, path }));

    return { special, files: matchedFiles };
  }, [mentionQuery, allFiles, activeTab, workspaceRootName, kiloStatus]);

  useEffect(() => {
    setSlashIndex(0);
  }, [slashMatch?.length]);

  useEffect(() => {
    setMentionIndex(0);
  }, [mentionQuery]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, streaming]);

  useEffect(() => {
    if (!externalQueuedPrompt) return;
    if (externalQueuedPrompt.role) onChangeRole(externalQueuedPrompt.role);
    setComposer(externalQueuedPrompt.text);
    onConsumeQueuedPrompt();
  }, [externalQueuedPrompt, onChangeRole, onConsumeQueuedPrompt]);

  const addContextAttachment = async (kind: 'active_file' | 'git_diff' | 'tree' | 'kilo_rules') => {
    setContextMenuOpen(false);
    if (kind === 'active_file' && !activeTab) {
      setStatusNotice('Open a file in the editor first to attach it.');
      return;
    }
    await onAttachQuick(kind);
  };

  const handleCopy = (id: string, text: string) => {
    void navigator.clipboard.writeText(text);
    setCopiedId(id);
    window.setTimeout(() => setCopiedId((cur) => (cur === id ? null : cur)), 1600);
  };

  const handleSyncOllamaToKilo = async () => {
    setSyncingKilo(true);
    setStatusNotice(null);
    try {
      const res = await fetch('/api/kilo/auto-sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model, scope: 'project', numCtx }),
      });
      const data = (await res.json()) as { ok?: boolean; syncedModels?: string[]; error?: string };
      if (res.ok && data.ok) {
        setStatusNotice(`Synced ${data.syncedModels?.length ?? 1} Ollama model(s) into project Kilo config.`);
      } else {
        setStatusNotice(data.error || 'Could not sync Ollama into Kilo config.');
      }
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncingKilo(false);
    }
  };

  const composerBudget = useMemo(() => {
    const attTok = attachments.reduce((sum, a) => sum + estimateTokens(a.content), 0);
    const histTok = messages.reduce((sum, m) => sum + estimateTokens(m.content), 0);
    const draftTok = estimateTokens(composer);
    const total = attTok + histTok + draftTok;
    const pct = Math.min(100, Math.round((total / Math.max(1, numCtx)) * 100));
    let secretCount = redactSecrets(composer).redactedCount;
    for (const a of attachments) {
      secretCount += redactSecrets(a.content).redactedCount;
    }
    return { total, pct, secretCount };
  }, [attachments, messages, composer, numCtx]);

  const handleRunInlineCheck = async (preset: string) => {
    setInlineCheckLoading(preset);
    try {
      const res = await fetch('/api/workspace/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preset }),
      });
      const data = (await res.json()) as WorkspaceCommandResult;
      setInlineCheckResult(data);
      if (onDiagnosticsUpdate) {
        onDiagnosticsUpdate(data.diagnostics || [], data.command);
      }
      setStatusNotice(
        data.ok
          ? `Check "${preset}" passed (${data.durationMs}ms)`
          : `Check "${preset}" failed (exit ${data.exitCode})`
      );
    } finally {
      setInlineCheckLoading(null);
    }
  };

  const handleEnhance = async () => {
    const raw = composer.trim();
    if (!raw || enhancing) return;
    setEnhancing(true);
    setStatusNotice(null);
    const fastCandidate = (
      roleModels.prompt_enhancement ||
      roleModels.fast_assistant ||
      model
    ).replace(/^ollama\//, '');
    try {
      const res = await fetch('/api/chat/enhance', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          baseUrl: ollamaBaseUrl,
          model: model.replace(/^ollama\//, ''),
          fastModel: fastCandidate,
          workspaceSummary,
          prompt: raw,
          privacyMode,
        }),
      });
      if (res.ok) {
        const data = (await res.json()) as {
          enhanced?: string;
          source?: string;
          modelUsed?: string;
          latencyMs?: number;
        };
        if (data.enhanced) {
          setComposer(data.enhanced);
          setStatusNotice(
            `Enhanced via ${data.modelUsed || data.source || 'template'}${
              typeof data.latencyMs === 'number' ? ` (${data.latencyMs}ms)` : ''
            }`
          );
        }
      } else {
        const err = (await res.json().catch(() => ({}))) as { error?: string };
        if (err.error) setStatusNotice(err.error);
      }
    } finally {
      setEnhancing(false);
    }
  };

  const handleExportMarkdown = () => {
    const lines = messages.map((m) => {
      const head =
        m.role === 'user'
          ? '## Developer'
          : m.role === 'assistant'
          ? `## Assistant (${m.model || model})`
          : '## Error';
      return `${head}\n\n${m.content}\n`;
    });
    const blob = new Blob([`# KALI IDE Session\n\n${lines.join('\n')}`], {
      type: 'text/markdown;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `kali-session-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleExportSingleMessage = (msg: ChatMessage) => {
    const blob = new Blob([`# KALI Assistant Reply (${msg.model || model})\n\n${msg.content}\n`], {
      type: 'text/markdown;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `kali-reply-${msg.id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleStop = () => {
    const reqId = activeRequestIdRef.current;
    abortRef.current?.abort();
    if (reqId) {
      void fetch('/api/chat/cancel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ requestId: reqId }),
      }).catch(() => undefined);
    }
  };

  const runStreamTurn = async ({
    userPrompt,
    historyMessages,
    targetBackend,
    targetModel,
    targetMode,
    targetRole,
  }: {
    userPrompt: string;
    historyMessages: ChatMessage[];
    targetBackend: ChatBackend;
    targetModel: string;
    targetMode: AgentMode;
    targetRole: AgentRole;
  }) => {
    const fullUserContent = attachments.length
      ? `${attachments.map((a) => `[Attached ${a.label}]\n${a.content}`).join('\n\n')}\n\n${userPrompt}`
      : userPrompt;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: userPrompt,
      mode: targetMode,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    const assistantId = `a-${Date.now() + 1}`;
    const requestId = `req-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    activeRequestIdRef.current = requestId;

    const assistantStub: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      thinking: '',
      tools: [],
      backups: [],
      events: [],
      mode: targetMode,
      model: targetModel,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    const historyPayload = [
      ...historyMessages
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .map((m) => ({ role: m.role, content: m.content })),
      { role: 'user', content: fullUserContent },
    ];

    onChangeMessages(() => [...historyMessages, userMsg, assistantStub]);
    setStatusNotice(null);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    const patchAssistant = (fn: (m: ChatMessage) => ChatMessage) => {
      onChangeMessages((prev) => prev.map((m) => (m.id === assistantId ? fn(m) : m)));
    };

    const mutatedPaths: string[] = [];

    try {
      const response = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          requestId,
          messageId: assistantId,
          privacyMode,
          backend: targetBackend,
          baseUrl: ollamaBaseUrl,
          model: targetModel,
          roleModels,
          messages: historyPayload,
          mode: targetMode,
          role: targetRole,
          permissionMode,
          enableTools,
          numCtx,
          temperature,
          keepAlive,
          activeFilePath: activeTab?.path,
          workspaceSummary,
        }),
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        const errBody = await response.text().catch(() => `HTTP ${response.status}`);
        patchAssistant((m) => ({ ...m, role: 'error', content: errBody }));
        setStreaming(false);
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      const dispatchEvent = (evtName: string, payload: Record<string, unknown>) => {
        if (evtName === 'unified_event') {
          const uEvt = payload as unknown as UnifiedStreamEvent;
          patchAssistant((m) => ({
            ...m,
            events: [...(m.events || []).slice(-39), uEvt],
          }));
        } else if (evtName === 'route_info') {
          const info: RouteInfo = {
            requestedBackend: (payload.requestedBackend as ChatBackend) || targetBackend,
            activeBackend: payload.activeBackend === 'kilo' ? 'kilo' : 'ollama',
            model: String(payload.model || targetModel),
            reason: String(payload.reason || ''),
            locality:
              payload.locality === 'cloud' || payload.locality === 'local'
                ? payload.locality
                : undefined,
            requestId: typeof payload.requestId === 'string' ? payload.requestId : undefined,
            fallbackFrom:
              payload.fallbackFrom === 'ollama' || payload.fallbackFrom === 'kilo'
                ? payload.fallbackFrom
                : undefined,
          };
          patchAssistant((m) => ({
            ...m,
            routeInfo: info,
            model: info.model || m.model,
          }));
        } else if (evtName === 'token') {
          const delta = String(payload.delta ?? '');
          patchAssistant((m) => ({ ...m, content: m.content + delta }));
        } else if (evtName === 'thought') {
          const delta = String(payload.delta ?? '');
          patchAssistant((m) => ({ ...m, thinking: (m.thinking || '') + delta }));
        } else if (evtName === 'plan_steps') {
          const steps = Array.isArray(payload.steps) ? (payload.steps as PlanStepItem[]) : [];
          if (steps.length > 0) {
            patchAssistant((m) => ({ ...m, planSteps: steps }));
          }
        } else if (evtName === 'tool_call') {
          const item: ToolCardItem = {
            id: String(payload.id || `tc-${Date.now()}`),
            name: String(payload.name || 'tool'),
            arguments: (payload.arguments as Record<string, unknown>) || {},
            status: 'running',
          };
          patchAssistant((m) => ({ ...m, tools: [...(m.tools || []), item] }));
        } else if (evtName === 'tool_result') {
          const callId = String(payload.id || '');
          const ok = Boolean(payload.ok);
          const output = String(payload.output ?? '');
          const modifiedPath = typeof payload.modifiedPath === 'string' ? payload.modifiedPath : undefined;
          const durationMs = typeof payload.durationMs === 'number' ? payload.durationMs : undefined;
          if (modifiedPath) mutatedPaths.push(modifiedPath);
          patchAssistant((m) => ({
            ...m,
            tools: (m.tools || []).map((t) =>
              t.id === callId
                ? { ...t, status: ok ? 'done' : 'fail', output, modifiedPath, durationMs }
                : t
            ),
          }));
        } else if (evtName === 'approval_required') {
          const callId = String(payload.id || '');
          const diff = String(payload.diff || '');
          const modifiedPath = String(payload.path || '');
          patchAssistant((m) => ({
            ...m,
            tools: (m.tools || []).map((t) =>
              t.id === callId ? { ...t, status: 'pending_approval', diff, modifiedPath } : t
            ),
          }));
        } else if (evtName === 'done') {
          const usage = payload.usage as ChatMessage['usage'] | undefined;
          const backups = Array.isArray(payload.backups) ? (payload.backups as BackupSnapshot[]) : [];
          patchAssistant((m) => ({
            ...m,
            model: typeof payload.model === 'string' ? payload.model : m.model,
            usage,
            backups: backups.length > 0 ? backups : m.backups,
          }));
        } else if (evtName === 'error') {
          const errText = String(payload.error || 'Agent error');
          patchAssistant((m) => ({
            ...m,
            role: m.content ? 'assistant' : 'error',
            content: m.content ? `${m.content}\n\nError: ${errText}` : errText,
          }));
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split('\n\n');
        buffer = frames.pop() ?? '';
        for (const frame of frames) {
          let evtName = 'message';
          const dataLines: string[] = [];
          for (const line of frame.split('\n')) {
            if (line.startsWith('event:')) evtName = line.slice(6).trim();
            else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
          }
          if (dataLines.length > 0) {
            try {
              const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
              dispatchEvent(evtName, parsed);
            } catch {
              // ignore malformed frame
            }
          }
        }
      }

      if (mutatedPaths.length > 0) {
        await onWorkspaceMutated(mutatedPaths);
      }
    } catch (err) {
      if ((err as { name?: string })?.name !== 'AbortError') {
        patchAssistant((m) => ({
          ...m,
          role: 'error',
          content: err instanceof Error ? err.message : String(err),
        }));
      }
    } finally {
      abortRef.current = null;
      activeRequestIdRef.current = null;
      setStreaming(false);
    }
  };

  const executeSlashCommand = async (rawLine: string): Promise<boolean> => {
    const parts = rawLine.trim().split(/\s+/);
    const cmd = parts[0].toLowerCase();
    const arg = parts.slice(1).join(' ').trim();

    if (cmd === '/hybrid') {
      onChangeBackend('hybrid');
      setComposer('');
      setStatusNotice('Switched to Hybrid Auto (Ollama local-first + Kilo CLI fallback).');
      return true;
    }
    if (cmd === '/ollama') {
      onChangeBackend('ollama');
      setComposer('');
      setStatusNotice('Switched to Ollama Native.');
      return true;
    }
    if (cmd === '/kilo') {
      onChangeBackend('kilo');
      setComposer('');
      setStatusNotice('Switched to Kilo CLI.');
      return true;
    }
    if (cmd === '/code' || cmd === '/plan' || cmd === '/ask' || cmd === '/debug') {
      const nextMode = cmd.slice(1) as AgentMode;
      onChangeMode(nextMode);
      setComposer(arg);
      if (arg) {
        await runStreamTurn({
          userPrompt: arg,
          historyMessages: messages,
          targetBackend: backend,
          targetModel: model,
          targetMode: nextMode,
          targetRole: role,
        });
        setComposer('');
        onClearAttachments();
      } else {
        setStatusNotice(`Mode switched to ${nextMode.toUpperCase()}.`);
      }
      return true;
    }
    if (cmd === '/review') {
      onChangeMode('ask');
      onChangeRole('code_review');
      setComposer('');
      await onAttachQuick('git_diff');
      const reviewPrompt =
        arg || 'Review the current uncommitted Git diff for bugs, regressions, and security issues.';
      await runStreamTurn({
        userPrompt: reviewPrompt,
        historyMessages: messages,
        targetBackend: backend,
        targetModel: model,
        targetMode: 'ask',
        targetRole: 'code_review',
      });
      onClearAttachments();
      return true;
    }
    if (cmd === '/diff') {
      setComposer('');
      await onAttachQuick('git_diff');
      setStatusNotice('Attached uncommitted Git diff to prompt context.');
      return true;
    }
    if (cmd === '/context') {
      setComposer('');
      onToggleInspector();
      return true;
    }
    if (cmd === '/enhance') {
      setComposer(arg);
      if (arg) await handleEnhance();
      else setStatusNotice('Provide draft text after /enhance to refine it.');
      return true;
    }
    if (cmd === '/check') {
      const preset = ['tsc', 'lint', 'build', 'py_tests', 'git_status', 'git_diff'].includes(arg)
        ? arg
        : 'tsc';
      setComposer('');
      await handleRunInlineCheck(preset);
      return true;
    }
    if (cmd === '/new') {
      setComposer('');
      onNewSession();
      return true;
    }
    if (cmd === '/fork') {
      setComposer('');
      onForkSession();
      return true;
    }
    if (cmd === '/clear') {
      setComposer('');
      onChangeMessages(() => []);
      setStatusNotice('Cleared current chat transcript.');
      return true;
    }
    if (cmd === '/help') {
      setComposer('');
      setHelpOpen((v) => !v);
      return true;
    }
    return false;
  };

  const handleSend = async (overrideText?: string, overrideMode?: AgentMode, overrideRole?: AgentRole) => {
    const rawText = (overrideText ?? composer).trim();
    if (!rawText || streaming) return;

    if (!overrideText && rawText.startsWith('/')) {
      const handled = await executeSlashCommand(rawText);
      if (handled) return;
    }

    if (!overrideText) {
      setComposer('');
      onClearAttachments();
    }

    await runStreamTurn({
      userPrompt: rawText,
      historyMessages: messages,
      targetBackend: backend,
      targetModel: model,
      targetMode: overrideMode || mode,
      targetRole: overrideRole || role,
    });
  };

  const handleRegenerateMessage = async (
    msgIndex: number,
    overrideBackend?: ChatBackend
  ) => {
    if (streaming) return;
    let userIdx = -1;
    for (let i = msgIndex - 1; i >= 0; i--) {
      if (messages[i].role === 'user') {
        userIdx = i;
        break;
      }
    }
    if (userIdx === -1) return;
    const promptText = messages[userIdx].content;
    const prior = messages.slice(0, userIdx);
    const chosenBackend = overrideBackend || backend;
    let chosenModel = model;
    if (overrideBackend === 'kilo' && !model.startsWith('kilo/') && !model.startsWith('ollama/')) {
      chosenModel = kiloStatus?.cli?.freeModels?.[0] || `ollama/${model}`;
    } else if (overrideBackend === 'ollama' && model.startsWith('kilo/')) {
      chosenModel = ollamaStatus?.models?.[0]?.name || 'qwen2.5-coder:7b';
    }
    if (overrideBackend) {
      onChangeBackend(overrideBackend);
      onChangeModel(chosenModel);
    }
    await runStreamTurn({
      userPrompt: promptText,
      historyMessages: prior,
      targetBackend: chosenBackend,
      targetModel: chosenModel,
      targetMode: mode,
      targetRole: role,
    });
  };

  const handleEditUserMessage = (msgIndex: number) => {
    if (streaming) return;
    const target = messages[msgIndex];
    if (!target || target.role !== 'user') return;
    onChangeMessages((prev) => prev.slice(0, msgIndex));
    setComposer(target.content);
    textareaRef.current?.focus();
    setStatusNotice('Loaded message into composer. Edit and press Send.');
  };

  const handleDeleteMessage = (msgId: string) => {
    if (streaming) return;
    onChangeMessages((prev) => prev.filter((m) => m.id !== msgId));
  };

  const handleDropContext = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const repoPath = e.dataTransfer.getData('application/x-kali-path');
    if (repoPath) {
      onAttachFile(repoPath);
      setStatusNotice(`Attached ${repoPath}`);
      return;
    }
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length > 0 && onAttachCustom) {
      for (const file of files.slice(0, 3)) {
        if (file.size > 80_000) {
          setStatusNotice(`Skipped ${file.name} (exceeds 80 KB preview cap)`);
          continue;
        }
        const reader = new FileReader();
        reader.onload = () => {
          const text = typeof reader.result === 'string' ? reader.result : '';
          if (text) {
            onAttachCustom({
              id: `drop-${Date.now()}-${file.name}`,
              label: file.name,
              kind: 'file',
              content: text.slice(0, 24000),
            });
            setStatusNotice(`Attached dropped file ${file.name}`);
          }
        };
        reader.readAsText(file);
      }
    }
  };

  const handleApproveTool = async (msgId: string, tool: ToolCardItem) => {
    setApplyingToolId(tool.id);
    try {
      const res = await fetch('/api/chat/apply-tool', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: tool.name, arguments: tool.arguments }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        path?: string;
        diff?: string;
        snapshot?: BackupSnapshot;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        onChangeMessages((prev) =>
          prev.map((m) =>
            m.id === msgId
              ? {
                  ...m,
                  tools: (m.tools || []).map((t) =>
                    t.id === tool.id
                      ? { ...t, status: 'fail', output: data.error || 'Failed to apply edit' }
                      : t
                  ),
                }
              : m
          )
        );
        return;
      }
      onChangeMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? {
                ...m,
                tools: (m.tools || []).map((t) =>
                  t.id === tool.id
                    ? {
                        ...t,
                        status: 'done',
                        modifiedPath: data.path,
                        output: `Approved & applied edit to ${data.path}\n${data.diff || ''}`,
                      }
                    : t
                ),
                backups: data.snapshot ? [...(m.backups || []), data.snapshot] : m.backups,
              }
            : m
        )
      );
      await onWorkspaceMutated(data.path ? [data.path] : undefined);
    } finally {
      setApplyingToolId(null);
    }
  };

  const handleDenyTool = (msgId: string, toolId: string) => {
    onChangeMessages((prev) =>
      prev.map((m) =>
        m.id === msgId
          ? {
              ...m,
              tools: (m.tools || []).map((t) =>
                t.id === toolId ? { ...t, status: 'fail', output: 'Denied by user.' } : t
              ),
            }
          : m
      )
    );
  };

  const handleRestoreBackups = async (msgId: string, snapshots: BackupSnapshot[]) => {
    setRestoringMsgId(msgId);
    try {
      const res = await fetch('/api/workspace/restore', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ snapshots }),
      });
      if (res.ok) {
        const data = (await res.json()) as { restored?: string[] };
        setStatusNotice(
          `Restored ${data.restored?.length ?? snapshots.length} file(s) to pre-task state.`
        );
        onChangeMessages((prev) =>
          prev.map((m) => (m.id === msgId ? { ...m, backups: [] } : m))
        );
        await onWorkspaceMutated(snapshots.map((s) => s.path));
      }
    } finally {
      setRestoringMsgId(null);
      setConfirmRestoreMsgId(null);
    }
  };

  const applyMentionSelection = async (
    item:
      | { kind: 'quick'; id: string; label: string }
      | { kind: 'file'; path: string }
  ) => {
    if (item.kind === 'quick') {
      setComposer((prev) => prev.replace(/@[^\s]*$/, '').trimEnd());
      await addContextAttachment(item.id as 'active_file' | 'git_diff' | 'tree' | 'kilo_rules');
    } else {
      setComposer((prev) => prev.replace(/@[^\s]*$/, `@${item.path} `));
      onAttachFile(item.path);
    }
    textareaRef.current?.focus();
  };

  const flatMentionItems = useMemo(() => {
    if (!mentionResults) return [];
    return [
      ...mentionResults.special.map((s) => ({ kind: 'quick' as const, id: s.id, label: s.label, detail: s.detail })),
      ...mentionResults.files.map((f) => ({ kind: 'file' as const, path: f.path })),
    ];
  }, [mentionResults]);

  const hybridSummaryText = useMemo(() => {
    const oText = ollamaStatus?.reachable
      ? `Ollama ${ollamaStatus.models.length} local`
      : 'Ollama offline';
    const kText = kiloStatus?.cli?.installed
      ? `Kilo CLI ${kiloStatus.cli.freeModels?.length || 0} free`
      : 'Kilo CLI missing';
    if (backend === 'hybrid') return `Hybrid Auto · ${oText} · ${kText}`;
    if (backend === 'ollama') {
      return ollamaStatus?.reachable
        ? `Ollama ${ollamaStatus.version || ''} · ${ollamaStatus.models.length} models · ${ollamaStatus.runningModels.length} loaded`
        : `Ollama unreachable at ${ollamaBaseUrl}`;
    }
    return kiloStatus?.cli?.installed
      ? `Kilo CLI ${kiloStatus.cli.version || ''} · ${kiloStatus.cli.freeModels?.length || 0} free · ${kiloStatus.cli.authStatus}`
      : 'Kilo CLI not detected in container PATH';
  }, [backend, ollamaStatus, kiloStatus, ollamaBaseUrl]);

  return (
    <section className="flex min-w-0 flex-1 flex-col border-r border-[var(--kali-border)] bg-[var(--kali-bg)]">
      {/* Agent configuration & session toolbar */}
      <div className="relative flex flex-wrap items-center justify-between gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-3.5 py-2">
        <div className="flex flex-wrap items-center gap-2">
          {/* 3-Mode Backend Switch */}
          <div className="flex items-center rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-0.5">
            {(
              [
                { id: 'hybrid', label: 'Hybrid Auto' },
                { id: 'ollama', label: 'Ollama Native' },
                { id: 'kilo', label: 'Kilo CLI' },
              ] as const
            ).map((b) => (
              <button
                key={b.id}
                type="button"
                onClick={() => onChangeBackend(b.id)}
                className={`rounded px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  backend === b.id
                    ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                    : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                }`}
              >
                {b.label}
              </button>
            ))}
          </div>

          {/* Unified Model selector */}
          {customModelOpen ? (
            <div className="flex items-center gap-1">
              <input
                value={customModelDraft}
                onChange={(e) => setCustomModelDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && customModelDraft.trim()) {
                    onChangeModel(customModelDraft.trim());
                    setCustomModelOpen(false);
                  } else if (e.key === 'Escape') {
                    setCustomModelOpen(false);
                  }
                }}
                placeholder="e.g. qwen2.5-coder:14b"
                className="w-44 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-1 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
              />
              <button
                type="button"
                onClick={() => {
                  if (customModelDraft.trim()) onChangeModel(customModelDraft.trim());
                  setCustomModelOpen(false);
                }}
                className="rounded-md bg-[var(--kali-accent)] px-2 py-1 text-xs font-medium text-white"
              >
                Use
              </button>
              <button
                type="button"
                onClick={() => setCustomModelOpen(false)}
                className="rounded p-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <select
              value={modelGroups.all.includes(model) ? model : '__current__'}
              onChange={(e) => {
                if (e.target.value === '__custom__') {
                  setCustomModelDraft(model);
                  setCustomModelOpen(true);
                } else if (e.target.value !== '__current__') {
                  onChangeModel(e.target.value);
                }
              }}
              className="max-w-[205px] rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
            >
              {!modelGroups.all.includes(model) && (
                <option value="__current__">{model || 'Select model'}</option>
              )}
              {modelGroups.ollama.length > 0 && (
                <optgroup label="Local Ollama">
                  {modelGroups.ollama.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </optgroup>
              )}
              {modelGroups.kiloFree.length > 0 && (
                <optgroup label="Kilo Free Models">
                  {modelGroups.kiloFree.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </optgroup>
              )}
              {modelGroups.other.length > 0 && (
                <optgroup label="Kilo Cloud / Other">
                  {modelGroups.other.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </optgroup>
              )}
              <option value="__custom__">Enter custom model...</option>
            </select>
          )}

          {/* Mode tabs */}
          <div className="flex items-center rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-0.5">
            {MODE_LIST.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => onChangeMode(m.id)}
                className={`rounded px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  mode === m.id
                    ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                    : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {/* Role selector */}
          <select
            value={role}
            onChange={(e) => onChangeRole(e.target.value as AgentRole)}
            className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-1 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
          >
            {ROLE_OPTIONS.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>

          {/* Permission selector */}
          <select
            value={permissionMode}
            onChange={(e) => onChangePermissionMode(e.target.value as PermissionMode)}
            title="Edit permission policy"
            className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-1 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
          >
            {PERMISSION_OPTIONS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>

        {/* Session & runtime options actions */}
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setOptionsOpen((v) => !v)}
            title="Runtime parameters"
            className={`flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium whitespace-nowrap shrink-0 transition-colors ${
              optionsOpen
                ? 'border-[var(--kali-accent)] bg-[var(--kali-selection)] text-[var(--kali-text)]'
                : 'border-[var(--kali-border)] bg-[var(--kali-surface)] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>Params</span>
          </button>

          <button
            type="button"
            onClick={onNewSession}
            title="New chat session"
            className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-1 text-xs font-medium whitespace-nowrap shrink-0 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New</span>
          </button>

          <button
            type="button"
            onClick={onForkSession}
            disabled={messages.length === 0}
            title="Fork current session"
            className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-40"
          >
            <GitFork className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={handleExportMarkdown}
            disabled={messages.length === 0}
            title="Export transcript as Markdown"
            className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Runtime tuning drawer */}
        {optionsOpen && (
          <div className="absolute top-full right-3 z-30 mt-1.5 w-80 rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)] p-3.5 shadow-xl space-y-3">
            <div className="flex items-center justify-between">
              <span className="font-display text-xs font-semibold text-[var(--kali-text)]">
                Runtime & Hybrid Parameters
              </span>
              <button
                type="button"
                onClick={() => setOptionsOpen(false)}
                className="rounded p-0.5 text-[var(--kali-text-faint)] hover:text-[var(--kali-text)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <label className="space-y-1">
                <span className="block text-[11px] text-[var(--kali-text-muted)]">Context (num_ctx)</span>
                <select
                  value={numCtx}
                  onChange={(e) => setNumCtx(Number(e.target.value))}
                  className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1 font-mono text-xs text-[var(--kali-text)]"
                >
                  {[8192, 16384, 32768, 65536, 131072].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="block text-[11px] text-[var(--kali-text-muted)]">Keep-Alive</span>
                <select
                  value={keepAlive}
                  onChange={(e) => setKeepAlive(e.target.value)}
                  className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1 font-mono text-xs text-[var(--kali-text)]"
                >
                  <option value="5m">5m</option>
                  <option value="10m">10m</option>
                  <option value="30m">30m</option>
                  <option value="1h">1h</option>
                  <option value="-1">Pin (-1)</option>
                </select>
              </label>
            </div>
            <label className="block space-y-1 text-xs">
              <div className="flex items-center justify-between text-[11px] text-[var(--kali-text-muted)]">
                <span>Temperature</span>
                <span className="font-mono tabular-nums text-[var(--kali-text)]">{temperature.toFixed(1)}</span>
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.1}
                value={temperature}
                onChange={(e) => setTemperature(Number(e.target.value))}
                className="w-full accent-[var(--kali-accent)]"
              />
            </label>
            <label className="flex items-center gap-2 text-xs text-[var(--kali-text)]">
              <input
                type="checkbox"
                checked={enableTools}
                onChange={(e) => setEnableTools(e.target.checked)}
                className="accent-[var(--kali-accent)]"
              />
              <span>Enable Workspace & Git Tool Loop</span>
            </label>
            <div className="flex items-center justify-between border-t border-[var(--kali-border)] pt-2.5 text-xs">
              <button
                type="button"
                disabled={syncingKilo}
                onClick={() => void handleSyncOllamaToKilo()}
                className="text-[var(--kali-accent-soft)] hover:underline disabled:opacity-50"
              >
                {syncingKilo ? 'Syncing...' : 'Sync Ollama → Kilo Config'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setOptionsOpen(false);
                  onOpenModelsView();
                }}
                className="text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
              >
                Open Setup
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Connection summary + Role routing strip */}
      <div className="flex items-center justify-between gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-bg)] px-4 py-1.5 text-[11px] text-[var(--kali-text-muted)]">
        <span className="truncate font-mono">{hybridSummaryText}</span>
        <div className="flex shrink-0 items-center gap-2.5">
          {statusNotice && (
            <span className="max-w-[260px] truncate text-[var(--kali-accent-soft)]">{statusNotice}</span>
          )}
          {mappedRoleModel && mappedRoleModel !== model && (
            <button
              type="button"
              onClick={() => onChangeModel(mappedRoleModel)}
              className="font-mono text-[var(--kali-accent-soft)] hover:underline whitespace-nowrap shrink-0"
              title={`Switch to assigned ${activeRoleKey} model`}
            >
              Use {mappedRoleModel}
            </button>
          )}
          <button
            type="button"
            onClick={() => setHelpOpen((v) => !v)}
            className="font-mono text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] whitespace-nowrap shrink-0"
          >
            {helpOpen ? 'Hide /help' : '/help'}
          </button>
          <button
            type="button"
            onClick={onToggleInspector}
            className="font-mono text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] whitespace-nowrap shrink-0"
          >
            {inspectorOpen ? 'Hide Context' : `Context (${attachments.length})`}
          </button>
        </div>
      </div>

      {/* Slash Commands Reference Banner (on demand via /help) */}
      {helpOpen && (
        <div className="border-b border-[var(--kali-border)] bg-[var(--kali-surface)] px-4 py-2.5 text-xs">
          <div className="flex items-center justify-between mb-1.5">
            <span className="font-display font-semibold text-[var(--kali-text)]">
              Slash Commands & @File Context Reference
            </span>
            <button
              type="button"
              onClick={() => setHelpOpen(false)}
              className="text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-3 text-[11px]">
            {SLASH_COMMANDS.slice(0, 12).map((c) => (
              <div key={c.cmd} className="truncate">
                <span className="font-mono text-[var(--kali-accent-soft)]">{c.cmd}</span>
                <span className="text-[var(--kali-text-muted)]"> — {c.desc}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Inline Verification Check Banner when triggered via /check or post-edit */}
      {inlineCheckResult && (
        <div className="border-b border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-4 py-2 text-xs">
          <div className="flex items-center justify-between gap-2 font-mono text-[11px] tabular-nums">
            <span className="truncate text-[var(--kali-text)]">$ {inlineCheckResult.command}</span>
            <div className="flex items-center gap-2 shrink-0">
              <span
                className={
                  inlineCheckResult.ok
                    ? 'text-[var(--kali-success)]'
                    : 'text-[var(--kali-error)]'
                }
              >
                exit {inlineCheckResult.exitCode} · {inlineCheckResult.durationMs}ms
              </span>
              <button
                type="button"
                onClick={() => setInlineCheckResult(null)}
                className="text-[var(--kali-text-faint)] hover:text-[var(--kali-text)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
          {(inlineCheckResult.stdout || inlineCheckResult.stderr) && (
            <pre className="mt-1.5 max-h-32 overflow-auto whitespace-pre-wrap rounded border border-[var(--kali-border)] bg-[var(--kali-editor-bg)] p-2 font-mono text-[11px] text-[var(--kali-text-muted)]">
              {[inlineCheckResult.stdout, inlineCheckResult.stderr].filter(Boolean).join('\n').trim()}
            </pre>
          )}
        </div>
      )}

      {/* Transcript area */}
      <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
        {messages.length === 0 ? (
          <div className="mx-auto max-w-xl py-8 space-y-5">
            <div className="space-y-1.5">
              <h2 className="font-display text-base font-semibold text-[var(--kali-text)]">
                KALI Hybrid Coding Agent
              </h2>
              <p className="text-xs leading-5 text-[var(--kali-text-muted)]">
                Orchestrates local Ollama tool calling with Kilo CLI fallback,{' '}
                {kiloStatus?.rules?.length ?? 0} discovered rule file(s), and{' '}
                {kiloStatus?.mcpServers?.length ?? 0} MCP server(s). Type{' '}
                <span className="font-mono text-[var(--kali-text)]">/</span> for commands or{' '}
                <span className="font-mono text-[var(--kali-text)]">@</span> to attach any repo file.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {STARTER_TASKS.map((task) => (
                <button
                  key={task.label}
                  type="button"
                  onClick={() => {
                    onChangeMode(task.mode);
                    onChangeRole(task.role);
                    void handleSend(task.prompt, task.mode, task.role);
                  }}
                  className="kali-card-3d kali-card-3d-hover rounded-lg border border-[var(--kali-border)] p-3 text-left hover:border-[var(--kali-border-strong)]"
                >
                  <div className="text-xs font-semibold text-[var(--kali-text)]">{task.label}</div>
                  <div className="mt-1 line-clamp-2 text-[11px] leading-4 text-[var(--kali-text-muted)]">
                    {task.prompt}
                  </div>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg, msgIdx) => {
            if (msg.role === 'user') {
              return (
                <div key={msg.id} className="group flex justify-end">
                  <div className="kali-panel-3d max-w-[85%] rounded-lg border border-[var(--kali-user-border)] bg-[var(--kali-user-bg)] px-3.5 py-2.5 text-[13px] leading-5 text-[var(--kali-text)]">
                    <div className="whitespace-pre-wrap">{msg.content}</div>
                    <div className="mt-1.5 flex items-center justify-end gap-2.5 font-mono text-[10px] text-[var(--kali-text-faint)]">
                      {!streaming && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleEditUserMessage(msgIdx)}
                            className="flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100 hover:text-[var(--kali-text)]"
                            title="Edit and resend from this turn"
                          >
                            <Pencil className="h-2.5 w-2.5" />
                            <span>Edit</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteMessage(msg.id)}
                            className="flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100 hover:text-[var(--kali-error)]"
                            title="Delete turn"
                          >
                            <Trash2 className="h-2.5 w-2.5" />
                          </button>
                        </>
                      )}
                      <span>{msg.timestamp}</span>
                    </div>
                  </div>
                </div>
              );
            }

            if (msg.role === 'error') {
              return (
                <div
                  key={msg.id}
                  className="rounded-lg border border-[var(--kali-error)]/40 bg-[var(--kali-error)]/10 px-3.5 py-3 text-xs text-[var(--kali-error)] space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">Execution Error</span>
                    {!streaming && (
                      <div className="flex items-center gap-2 text-[11px]">
                        <button
                          type="button"
                          onClick={() => void handleRegenerateMessage(msgIdx, 'kilo')}
                          className="font-medium text-[var(--kali-text)] hover:underline"
                        >
                          Retry with Kilo CLI
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleRegenerateMessage(msgIdx, 'ollama')}
                          className="font-medium text-[var(--kali-text)] hover:underline"
                        >
                          Retry with Ollama
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteMessage(msg.id)}
                          title="Delete error message"
                          className="text-[var(--kali-text-faint)] hover:text-[var(--kali-error)]"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    )}
                  </div>
                  <div className="whitespace-pre-wrap font-mono text-[11px]">{msg.content}</div>
                </div>
              );
            }

            const segments = splitMarkdownSegments(msg.content);
            const thinkOpen = Boolean(expandedThinking[msg.id]);
            const eventsOpen = Boolean(expandedEvents[msg.id]);
            const isLastMsg = msg.id === messages[messages.length - 1]?.id;
            const alternateBackend: ChatBackend =
              msg.routeInfo?.activeBackend === 'kilo' ? 'ollama' : 'kilo';
            const alternateLabel =
              alternateBackend === 'kilo' ? 'Retry via Kilo' : 'Retry via Ollama';
            const showExecutePlan =
              !streaming &&
              (msg.mode === 'plan' || (msg.planSteps && msg.planSteps.length > 0)) &&
              msg.content.trim().length > 20;

            return (
              <div
                key={msg.id}
                className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3"
              >
                {/* Header metadata (plain unboxed text) */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--kali-text-muted)]">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-display font-semibold text-[var(--kali-text)]">
                      Assistant
                    </span>
                    {msg.routeInfo && (
                      <>
                        <span>·</span>
                        <span className="font-mono text-[var(--kali-accent-soft)]">
                          {msg.routeInfo.requestedBackend === 'hybrid' ? 'Hybrid → ' : ''}
                          {msg.routeInfo.activeBackend === 'kilo' ? 'Kilo CLI' : 'Ollama'}
                          {msg.routeInfo.fallbackFrom
                            ? ` (fallback from ${msg.routeInfo.fallbackFrom})`
                            : ''}
                        </span>
                        {msg.routeInfo.locality && (
                          <>
                            <span>·</span>
                            <span
                              className={
                                msg.routeInfo.locality === 'local'
                                  ? 'font-mono text-[var(--kali-success)]'
                                  : 'font-mono text-[var(--kali-warning)]'
                              }
                            >
                              {msg.routeInfo.locality === 'local' ? 'Local' : 'Cloud'}
                            </span>
                          </>
                        )}
                      </>
                    )}
                    {msg.model && (
                      <>
                        <span>·</span>
                        <span className="font-mono">{msg.model}</span>
                      </>
                    )}
                    <span>·</span>
                    <span className="font-mono tabular-nums">{msg.timestamp}</span>
                  </div>
                  <div className="flex items-center gap-2.5">
                    {(msg.usage?.promptTokens || msg.usage?.evalTokens || msg.usage?.latencyMs) ? (
                      <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-faint)]">
                        {msg.usage.promptTokens || 0} in / {msg.usage.evalTokens || 0} out
                        {typeof msg.usage.tokensPerSec === 'number'
                          ? ` · ${msg.usage.tokensPerSec} tok/s`
                          : ''}
                        {typeof msg.usage.latencyMs === 'number'
                          ? ` · ${msg.usage.latencyMs}ms`
                          : ''}
                      </span>
                    ) : null}
                    {msg.content && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleCopy(`${msg.id}-full`, msg.content)}
                          className="flex items-center gap-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                          title="Copy full reply"
                        >
                          {copiedId === `${msg.id}-full` ? (
                            <Check className="h-3 w-3 text-[var(--kali-success)]" />
                          ) : (
                            <Copy className="h-3 w-3" />
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleExportSingleMessage(msg)}
                          className="flex items-center gap-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                          title="Download reply as Markdown"
                        >
                          <Download className="h-3 w-3" />
                        </button>
                      </>
                    )}
                    {!streaming && (
                      <>
                        {onBranchFromMessage && (
                          <button
                            type="button"
                            onClick={() => onBranchFromMessage(msgIdx)}
                            className="flex items-center gap-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                            title="Branch new session up to this turn"
                          >
                            <GitFork className="h-3 w-3" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleRegenerateMessage(msgIdx)}
                          className="flex items-center gap-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                          title="Regenerate response"
                        >
                          <RefreshCw className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleRegenerateMessage(msgIdx, alternateBackend)}
                          className="flex items-center gap-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-accent-soft)] whitespace-nowrap shrink-0"
                          title={`Re-run this prompt using ${alternateLabel}`}
                        >
                          <ArrowLeftRight className="h-3 w-3" />
                          <span>{alternateLabel}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteMessage(msg.id)}
                          className="flex items-center gap-1 text-[11px] text-[var(--kali-text-faint)] hover:text-[var(--kali-error)]"
                          title="Delete response"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* Collapsible Unified Lifecycle Events */}
                {msg.events && msg.events.length > 0 && (
                  <div className="border-b border-[var(--kali-border)] pb-2">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedEvents((p) => ({ ...p, [msg.id]: !p[msg.id] }))
                      }
                      className="flex items-center gap-1.5 text-[11px] font-mono text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                    >
                      {eventsOpen ? (
                        <ChevronDown className="h-3 w-3" />
                      ) : (
                        <ChevronRight className="h-3 w-3" />
                      )}
                      <span>Execution trace ({msg.events.length} events)</span>
                    </button>
                    {eventsOpen && (
                      <div className="mt-1.5 max-h-36 space-y-0.5 overflow-y-auto rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-2 font-mono text-[10px]">
                        {msg.events.map((ev) => (
                          <div key={ev.id} className="flex items-center justify-between gap-2">
                            <span className="truncate text-[var(--kali-text)]">
                              {ev.type}
                              {ev.detail ? ` — ${ev.detail}` : ''}
                            </span>
                            <span className="shrink-0 tabular-nums text-[var(--kali-text-faint)]">
                              {ev.timestamp.slice(11, 19)}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Live Plan Steps Card (Kilo / Orchestrator structured milestones) */}
                {msg.planSteps && msg.planSteps.length > 0 && (
                  <div className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-2.5 space-y-1.5 text-xs">
                    <div className="flex items-center gap-1.5 font-display font-semibold text-[var(--kali-text)]">
                      <ListChecks className="h-3.5 w-3.5 text-[var(--kali-accent-soft)]" />
                      <span>Execution Plan</span>
                    </div>
                    <div className="space-y-1">
                      {msg.planSteps.map((step, sIdx) => (
                        <div key={sIdx} className="flex items-center gap-2 text-[11px]">
                          {step.status === 'completed' ? (
                            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--kali-success)]" />
                          ) : step.status === 'in_progress' ? (
                            <Play className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                          ) : (
                            <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-[var(--kali-text-faint)]" />
                          )}
                          <span className="text-[var(--kali-text)]">{step.content}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Collapsible Thinking / Reasoning */}
                {msg.thinking && msg.thinking.trim() && (
                  <div className="border-t border-b border-[var(--kali-border)] py-2">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedThinking((p) => ({ ...p, [msg.id]: !p[msg.id] }))
                      }
                      className="flex items-center gap-1.5 text-xs font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                    >
                      {thinkOpen ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                      <span>Reasoning trace</span>
                    </button>
                    {thinkOpen && (
                      <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-5 text-[var(--kali-text-muted)]">
                        {msg.thinking}
                      </pre>
                    )}
                  </div>
                )}

                {/* Tool Execution & Approval Cards */}
                {msg.tools && msg.tools.length > 0 && (
                  <div className="space-y-2">
                    {msg.tools.map((tool) => {
                      const outOpen = Boolean(expandedTools[tool.id]);
                      const statusLabel =
                        tool.status === 'running'
                          ? 'Running'
                          : tool.status === 'pending_approval'
                          ? 'Awaiting Approval'
                          : tool.status === 'done'
                          ? 'Completed'
                          : 'Failed';
                      return (
                        <div
                          key={tool.id}
                          className="kali-well-3d rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-2.5 text-xs space-y-2"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex min-w-0 items-center gap-2">
                              <Wrench className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                              <span className="font-mono font-semibold text-[var(--kali-text)]">
                                {tool.name}
                              </span>
                              <span className="truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
                                {JSON.stringify(tool.arguments)}
                              </span>
                            </div>
                            <span
                              className={`shrink-0 font-mono text-[11px] tabular-nums ${
                                tool.status === 'done'
                                  ? 'text-[var(--kali-success)]'
                                  : tool.status === 'fail'
                                  ? 'text-[var(--kali-error)]'
                                  : tool.status === 'pending_approval'
                                  ? 'text-[var(--kali-warning)]'
                                  : 'text-[var(--kali-accent-soft)]'
                              }`}
                            >
                              {statusLabel}
                              {typeof tool.durationMs === 'number' ? ` · ${tool.durationMs}ms` : ''}
                            </span>
                          </div>

                          {/* Supervised Diff Approval */}
                          {tool.status === 'pending_approval' && tool.diff && (
                            <div className="space-y-2 border-t border-[var(--kali-border)] pt-2">
                              <div className="flex items-center justify-between">
                                <span className="font-mono text-[11px] text-[var(--kali-text)]">
                                  Proposed change to {tool.modifiedPath}
                                </span>
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    disabled={applyingToolId === tool.id}
                                    onClick={() => void handleApproveTool(msg.id, tool)}
                                    className="kali-btn-primary-3d rounded px-2.5 py-1 text-[11px] font-medium text-white disabled:opacity-50"
                                  >
                                    {applyingToolId === tool.id ? 'Applying...' : 'Approve & Apply'}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDenyTool(msg.id, tool.id)}
                                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                                  >
                                    Deny
                                  </button>
                                </div>
                              </div>
                              <div className="max-h-48 overflow-auto rounded border border-[var(--kali-border)] bg-[var(--kali-editor-bg)] p-2 font-mono text-[11px] leading-4">
                                {tool.diff.split('\n').map((ln, idx) => {
                                  const cls =
                                    ln.startsWith('+') && !ln.startsWith('+++')
                                      ? 'text-[var(--kali-success)]'
                                      : ln.startsWith('-') && !ln.startsWith('---')
                                      ? 'text-[var(--kali-error)]'
                                      : 'text-[var(--kali-text-muted)]';
                                  return (
                                    <div key={idx} className={`whitespace-pre ${cls}`}>
                                      {ln || ' '}
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          )}

                          {/* Collapsible tool output */}
                          {tool.output && (
                            <div>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedTools((p) => ({ ...p, [tool.id]: !p[tool.id] }))
                                }
                                className="flex items-center gap-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                              >
                                {outOpen ? (
                                  <ChevronDown className="h-3 w-3" />
                                ) : (
                                  <ChevronRight className="h-3 w-3" />
                                )}
                                <span>{outOpen ? 'Hide output' : 'Show output'}</span>
                              </button>
                              {outOpen && (
                                <pre className="mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap rounded border border-[var(--kali-border)] bg-[var(--kali-editor-bg)] p-2 font-mono text-[11px] text-[var(--kali-text-muted)]">
                                  {tool.output}
                                </pre>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Assistant Markdown Content */}
                <div className="space-y-3">
                  {segments.length === 0 && streaming && isLastMsg ? (
                    <span className="font-mono text-xs text-[var(--kali-text-muted)]">
                      Generating response...
                    </span>
                  ) : (
                    segments.map((seg, idx) =>
                      seg.kind === 'prose' ? (
                        <ProseBlock key={idx} text={seg.content} />
                      ) : (
                        <div
                          key={idx}
                          className="kali-well-3d overflow-hidden rounded-md border border-[var(--kali-border)] bg-[var(--kali-editor-bg)]"
                        >
                          <div className="flex items-center justify-between border-b border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-3 py-1.5 text-[11px]">
                            <span className="font-mono text-[var(--kali-text-muted)]">
                              {seg.lang}
                            </span>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => onInsertIntoEditor(seg.content)}
                                className="flex items-center gap-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                              >
                                <Terminal className="h-3 w-3" />
                                <span>Insert</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => handleCopy(`${msg.id}-${idx}`, seg.content)}
                                className="flex items-center gap-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                              >
                                {copiedId === `${msg.id}-${idx}` ? (
                                  <Check className="h-3 w-3 text-[var(--kali-success)]" />
                                ) : (
                                  <Copy className="h-3 w-3" />
                                )}
                                <span>{copiedId === `${msg.id}-${idx}` ? 'Copied' : 'Copy'}</span>
                              </button>
                            </div>
                          </div>
                          <pre className="overflow-x-auto p-3 font-mono text-xs leading-5 text-[var(--kali-text)]">
                            {seg.content.split('\n').map((ln, lIdx) => (
                              <div key={lIdx}>
                                {tokenizeCodeLine(ln, seg.lang).map((tok, tIdx) => {
                                  const cls = syntaxClassForKind(tok.kind);
                                  return cls ? (
                                    <span key={tIdx} className={cls}>
                                      {tok.text}
                                    </span>
                                  ) : (
                                    <span key={tIdx}>{tok.text}</span>
                                  );
                                })}
                                {ln.length === 0 ? ' ' : null}
                              </div>
                            ))}
                          </pre>
                        </div>
                      )
                    )
                  )}
                </div>

                {/* Plan-to-Execute Action */}
                {showExecutePlan && isLastMsg && (
                  <div className="flex items-center justify-between gap-2 border-t border-[var(--kali-border)] pt-2.5 text-xs">
                    <span className="text-[var(--kali-text-muted)]">
                      Ready to implement the planned steps in the workspace.
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        onChangeMode('code');
                        onChangeRole('code');
                        void handleSend(
                          'Implement the plan above step by step cleanly, then verify with checks.',
                          'code',
                          'code'
                        );
                      }}
                      className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium text-white whitespace-nowrap shrink-0"
                    >
                      <Play className="h-3 w-3" />
                      <span>Execute Plan in Code Mode</span>
                    </button>
                  </div>
                )}

                {/* File Modification Recovery & Verification Bar */}
                {msg.backups && msg.backups.length > 0 && (
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--kali-border)] pt-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[var(--kali-text-muted)]">Modified:</span>
                      {msg.backups.map((b) => (
                        <button
                          key={b.path}
                          type="button"
                          onClick={() => onOpenFile(b.path)}
                          className="font-mono text-[11px] text-[var(--kali-accent-soft)] hover:underline"
                        >
                          {b.path}
                        </button>
                      ))}
                      <button
                        type="button"
                        onClick={() => onOpenDiff()}
                        className="text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                      >
                        · View Diff
                      </button>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        disabled={Boolean(inlineCheckLoading)}
                        onClick={() => void handleRunInlineCheck('tsc')}
                        className="rounded border border-[var(--kali-border)] px-2 py-1 font-mono text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-50"
                      >
                        {inlineCheckLoading === 'tsc' ? 'Checking...' : 'Run tsc'}
                      </button>
                      <button
                        type="button"
                        disabled={Boolean(inlineCheckLoading)}
                        onClick={() => void handleRunInlineCheck('lint')}
                        className="rounded border border-[var(--kali-border)] px-2 py-1 font-mono text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-50"
                      >
                        {inlineCheckLoading === 'lint' ? 'Linting...' : 'Run lint'}
                      </button>
                      {confirmRestoreMsgId === msg.id ? (
                        <>
                          <button
                            type="button"
                            disabled={restoringMsgId === msg.id}
                            onClick={() => void handleRestoreBackups(msg.id, msg.backups!)}
                            className="rounded bg-[var(--kali-error)] px-2 py-1 text-[11px] font-medium text-white"
                          >
                            {restoringMsgId === msg.id ? 'Restoring...' : 'Confirm Restore'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmRestoreMsgId(null)}
                            className="rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)]"
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmRestoreMsgId(msg.id)}
                          className="flex items-center gap-1 rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                        >
                          <RotateCcw className="h-3 w-3" />
                          <span>Restore</span>
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {/* Contextual Next-Step Follow-up Actions */}
                {!streaming && isLastMsg && msg.content.trim().length > 20 && (
                  <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--kali-border)] pt-2.5">
                    {[
                      { label: 'Review for edge cases', prompt: 'Review the solution above for bugs, edge cases, and regressions.' },
                      { label: 'Add unit tests', prompt: 'Write clean unit tests covering the changes or logic discussed above.' },
                      { label: 'Run tsc check', action: () => void handleRunInlineCheck('tsc') },
                    ].map((sug) => (
                      <button
                        key={sug.label}
                        type="button"
                        onClick={() => {
                          if (sug.action) sug.action();
                          else if (sug.prompt) setComposer(sug.prompt);
                        }}
                        className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-[11px] text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)] whitespace-nowrap shrink-0"
                      >
                        {sug.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      {/* Composer */}
      <div className="relative border-t border-[var(--kali-border)] bg-[var(--kali-sidebar)] p-3.5 space-y-2.5">
        {/* Slash Commands Autocomplete Popup */}
        {slashMatch && slashMatch.length > 0 && (
          <div className="absolute bottom-full left-3.5 right-3.5 z-30 mb-1.5 max-h-60 overflow-y-auto rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)] p-1 shadow-xl">
            {slashMatch.map((item, idx) => (
              <button
                key={item.cmd}
                type="button"
                onClick={() => {
                  const needsArg = item.cmd === '/check' || item.cmd === '/enhance';
                  if (needsArg) {
                    setComposer(`${item.cmd} `);
                    textareaRef.current?.focus();
                  } else {
                    void executeSlashCommand(item.cmd);
                  }
                }}
                className={`flex w-full items-center justify-between gap-3 rounded px-2.5 py-1.5 text-left text-xs ${
                  idx === slashIndex
                    ? 'bg-[var(--kali-selection)] text-[var(--kali-text)]'
                    : 'text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]'
                }`}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-mono font-semibold text-[var(--kali-accent-soft)]">
                    {item.cmd}
                  </span>
                  {item.args && (
                    <span className="font-mono text-[11px] text-[var(--kali-text-faint)]">
                      {item.args}
                    </span>
                  )}
                </div>
                <span className="truncate text-[11px] text-[var(--kali-text-muted)]">{item.desc}</span>
              </button>
            ))}
          </div>
        )}

        {/* @file Mention Autocomplete Popup */}
        {!slashMatch && mentionResults && flatMentionItems.length > 0 && (
          <div className="absolute bottom-full left-3.5 right-3.5 z-30 mb-1.5 max-h-64 overflow-y-auto rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)] p-1 shadow-xl">
            {flatMentionItems.map((item, idx) => {
              const key = item.kind === 'quick' ? `q-${item.id}` : `f-${item.path}`;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => void applyMentionSelection(item)}
                  className={`flex w-full items-center justify-between gap-2 rounded px-2.5 py-1.5 text-left text-xs ${
                    idx === mentionIndex
                      ? 'bg-[var(--kali-selection)] text-[var(--kali-text)]'
                      : 'text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]'
                  }`}
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                    <span className="truncate font-mono">
                      {item.kind === 'quick' ? item.label : item.path}
                    </span>
                  </span>
                  {item.kind === 'quick' && (
                    <span className="truncate font-mono text-[11px] text-[var(--kali-text-faint)]">
                      {item.detail}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {/* Attached Context Items */}
        {attachments.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {attachments.map((att) => (
              <div
                key={att.id}
                className="flex items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1 text-[11px] text-[var(--kali-text)]"
              >
                <FileCode2 className="h-3 w-3 text-[var(--kali-accent-soft)]" />
                <span className="font-mono">{att.label}</span>
                <button
                  type="button"
                  onClick={() => onRemoveAttachment(att.id)}
                  className="text-[var(--kali-text-faint)] hover:text-[var(--kali-text)]"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            ))}
          </div>
        )}

        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!dragActive) setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDropContext}
          className={`kali-card-3d rounded-lg border p-2.5 transition-colors focus-within:border-[var(--kali-accent)] ${
            dragActive ? 'border-[var(--kali-accent)] bg-[var(--kali-selection)]' : 'border-[var(--kali-border)]'
          }`}
        >
          <textarea
            ref={textareaRef}
            rows={3}
            value={composer}
            onChange={(e) => setComposer(e.target.value)}
            onKeyDown={(e) => {
              if (slashMatch && slashMatch.length > 0) {
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setSlashIndex((i) => (i + 1) % slashMatch.length);
                  return;
                }
                if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setSlashIndex((i) => (i - 1 + slashMatch.length) % slashMatch.length);
                  return;
                }
                if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
                  e.preventDefault();
                  const chosen = slashMatch[slashIndex] ?? slashMatch[0];
                  if (chosen) {
                    if (chosen.cmd === '/check' || chosen.cmd === '/enhance') {
                      setComposer(`${chosen.cmd} `);
                    } else {
                      void executeSlashCommand(chosen.cmd);
                    }
                  }
                  return;
                }
              }

              if (!slashMatch && flatMentionItems.length > 0) {
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setMentionIndex((i) => (i + 1) % flatMentionItems.length);
                  return;
                }
                if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setMentionIndex((i) => (i - 1 + flatMentionItems.length) % flatMentionItems.length);
                  return;
                }
                if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.metaKey)) {
                  e.preventDefault();
                  const chosen = flatMentionItems[mentionIndex] ?? flatMentionItems[0];
                  if (chosen) void applyMentionSelection(chosen);
                  return;
                }
              }

              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder={`Ask ${model} (${backend.toUpperCase()} · ${mode.toUpperCase()}) — "/" commands, "@" files, drop files, Enter to send`}
            className="w-full resize-none bg-transparent text-[13px] leading-5 text-[var(--kali-text)] outline-none placeholder:text-[var(--kali-text-faint)]"
          />

          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--kali-border)] pt-2">
            <div className="relative flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setContextMenuOpen((v) => !v)}
                className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
              >
                <Paperclip className="h-3.5 w-3.5" />
                <span>@ Context</span>
              </button>

              {contextMenuOpen && (
                <div className="absolute bottom-full left-0 z-30 mb-1.5 w-56 rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)] p-1 shadow-xl">
                  <button
                    type="button"
                    onClick={() => void addContextAttachment('active_file')}
                    className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                  >
                    <FileCode2 className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
                    <span>Active Editor File</span>
                  </button>
                  {onAttachOpenTabs && (
                    <button
                      type="button"
                      onClick={() => {
                        setContextMenuOpen(false);
                        onAttachOpenTabs();
                      }}
                      className="flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                    >
                      <span className="flex items-center gap-2">
                        <Files className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
                        <span>Open Editor Tabs</span>
                      </span>
                      <span className="font-mono text-[10px] tabular-nums text-[var(--kali-text-faint)]">
                        {openTabsCount}
                      </span>
                    </button>
                  )}
                  {onAttachDiagnostics && (
                    <button
                      type="button"
                      onClick={() => {
                        setContextMenuOpen(false);
                        onAttachDiagnostics();
                      }}
                      className="flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                    >
                      <span className="flex items-center gap-2">
                        <AlertTriangle className="h-3.5 w-3.5 text-[var(--kali-warning)]" />
                        <span>Latest Diagnostics</span>
                      </span>
                      <span className="font-mono text-[10px] tabular-nums text-[var(--kali-text-faint)]">
                        {latestDiagnostics.length}
                      </span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void addContextAttachment('git_diff')}
                    className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                  >
                    <GitBranch className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
                    <span>Uncommitted Git Diff</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void addContextAttachment('tree')}
                    className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                  >
                    <Terminal className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
                    <span>Workspace Structure</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void addContextAttachment('kilo_rules')}
                    className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                  >
                    <Wrench className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
                    <span>Kilo Rules & AGENTS.md</span>
                  </button>
                </div>
              )}

              <button
                type="button"
                disabled={!composer.trim() || enhancing || streaming}
                onClick={() => void handleEnhance()}
                className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-45"
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>{enhancing ? 'Enhancing...' : 'Enhance Prompt'}</span>
              </button>

              {onTogglePrivacyMode && (
                <button
                  type="button"
                  onClick={onTogglePrivacyMode}
                  title="Toggle Local-Only Privacy Mode (blocks cloud endpoints & auto-redacts secrets)"
                  className={`flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium whitespace-nowrap shrink-0 transition-colors ${
                    privacyMode === 'local_only'
                      ? 'border-[var(--kali-success)]/50 bg-[var(--kali-success)]/10 text-[var(--kali-success)]'
                      : 'border-[var(--kali-border)] bg-[var(--kali-surface-alt)] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                  }`}
                >
                  <Lock className="h-3 w-3" />
                  <span>{privacyMode === 'local_only' ? 'Local-Only' : 'Standard'}</span>
                </button>
              )}
            </div>

            <div className="flex items-center gap-2.5">
              {composerBudget.secretCount > 0 && (
                <span
                  title="Secrets will be automatically masked before outbound dispatch"
                  className="flex items-center gap-1 font-mono text-[11px] text-[var(--kali-warning)]"
                >
                  <ShieldAlert className="h-3 w-3" />
                  <span>{composerBudget.secretCount} secret(s)</span>
                </span>
              )}
              <span
                title="Estimated prompt + history + attachment context window usage"
                className={`font-mono text-[11px] tabular-nums ${
                  composerBudget.pct >= 85
                    ? 'text-[var(--kali-error)]'
                    : composerBudget.pct >= 65
                    ? 'text-[var(--kali-warning)]'
                    : 'text-[var(--kali-text-faint)]'
                }`}
              >
                ~{composerBudget.total.toLocaleString()} tok ({composerBudget.pct}%)
              </span>

              {streaming ? (
                <button
                  type="button"
                  onClick={handleStop}
                  className="flex items-center gap-1.5 rounded-md border border-[var(--kali-error)]/50 bg-[var(--kali-error)]/15 px-3 py-1.5 text-xs font-medium text-[var(--kali-error)]"
                >
                  <Square className="h-3 w-3 fill-current" />
                  <span>Stop</span>
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!composer.trim()}
                  onClick={() => void handleSend()}
                  className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-medium text-white disabled:opacity-45"
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>Send</span>
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
