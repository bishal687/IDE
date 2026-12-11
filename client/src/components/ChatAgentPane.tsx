import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  FileCode2,
  GitBranch,
  GitFork,
  Paperclip,
  Plus,
  RotateCcw,
  Send,
  SlidersHorizontal,
  Sparkles,
  Square,
  Terminal,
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
  KiloStatus,
  ModelRoleKey,
  OllamaStatus,
  OpenTab,
  PermissionMode,
  RoleModelsMap,
  ToolCardItem,
} from '../types/ide';
import { splitMarkdownSegments, tokenizeInlineMarkdown } from '../utils/markdown';
import { syntaxClassForKind, tokenizeCodeLine } from '../utils/syntax';

interface ChatAgentPaneProps {
  ollamaBaseUrl: string;
  ollamaStatus: OllamaStatus | null;
  kiloStatus: KiloStatus | null;
  activeTab: OpenTab | null;
  workspaceRootName: string;
  workspaceSummary: string;
  attachments: ContextAttachment[];
  onAttachQuick: (kind: 'active_file' | 'git_diff' | 'tree' | 'kilo_rules') => Promise<void>;
  onRemoveAttachment: (id: string) => void;
  onClearAttachments: () => void;
  roleModels: RoleModelsMap;
  inspectorOpen: boolean;
  onToggleInspector: () => void;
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
  const lines = text.split('\n');
  return (
    <div className="space-y-1.5 text-[13px] leading-6 text-[var(--kali-text)]">
      {lines.map((raw, idx) => {
        const line = raw.trimEnd();
        if (!line.trim()) return <div key={idx} className="h-1" />;
        const headingMatch = line.match(/^(#{1,3})\s+(.+)$/);
        if (headingMatch) {
          const level = headingMatch[1].length;
          return (
            <div
              key={idx}
              className={`font-display pt-1 font-semibold text-[var(--kali-text)] ${
                level === 1 ? 'text-sm' : 'text-[13px]'
              }`}
            >
              {renderInlineText(headingMatch[2])}
            </div>
          );
        }
        const bulletMatch = line.match(/^\s*[-*]\s+(.+)$/);
        if (bulletMatch) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="text-[var(--kali-text-faint)]">•</span>
              <span className="min-w-0 flex-1">{renderInlineText(bulletMatch[1])}</span>
            </div>
          );
        }
        const numMatch = line.match(/^\s*(\d+\.)\s+(.+)$/);
        if (numMatch) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="font-mono text-xs text-[var(--kali-text-muted)]">{numMatch[1]}</span>
              <span className="min-w-0 flex-1">{renderInlineText(numMatch[2])}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineText(line)}</p>;
      })}
    </div>
  );
}

export function ChatAgentPane({
  ollamaBaseUrl,
  ollamaStatus,
  kiloStatus,
  activeTab,
  workspaceRootName,
  workspaceSummary,
  attachments,
  onAttachQuick,
  onRemoveAttachment,
  onClearAttachments,
  roleModels,
  inspectorOpen,
  onToggleInspector,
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

  const [numCtx, setNumCtx] = useState(32768);
  const [temperature, setTemperature] = useState(0.2);
  const [keepAlive, setKeepAlive] = useState('10m');
  const [enableTools, setEnableTools] = useState(true);

  const [streaming, setStreaming] = useState(false);
  const [enhancing, setEnhancing] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedThinking, setExpandedThinking] = useState<Record<string, boolean>>({});
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const [confirmRestoreMsgId, setConfirmRestoreMsgId] = useState<string | null>(null);
  const [restoringMsgId, setRestoringMsgId] = useState<string | null>(null);
  const [applyingToolId, setApplyingToolId] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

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
      return {
        kiloFree,
        ollama: mergedOllama,
        other: kiloOther,
        all,
      };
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
      }
    } finally {
      setEnhancing(false);
    }
  };

  const handleExportMarkdown = () => {
    const lines = messages.map((m) => {
      const head = m.role === 'user' ? '## Developer' : m.role === 'assistant' ? `## Assistant (${m.model || model})` : '## Error';
      return `${head}\n\n${m.content}\n`;
    });
    const blob = new Blob([`# KALI IDE Session\n\n${lines.join('\n')}`], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `kali-session-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleSend = async (overrideText?: string) => {
    const rawText = (overrideText ?? composer).trim();
    if (!rawText || streaming) return;

    const fullUserContent = attachments.length
      ? `${attachments.map((a) => `[Attached ${a.label}]\n${a.content}`).join('\n\n')}\n\n${rawText}`
      : rawText;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: rawText,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    const assistantId = `a-${Date.now() + 1}`;
    const assistantStub: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      thinking: '',
      tools: [],
      backups: [],
      model,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    const historyPayload = [
      ...messages
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .map((m) => ({ role: m.role, content: m.content })),
      { role: 'user', content: fullUserContent },
    ];

    onChangeMessages((prev) => [...prev, userMsg, assistantStub]);
    if (!overrideText) {
      setComposer('');
      onClearAttachments();
    }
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
          backend,
          baseUrl: ollamaBaseUrl,
          model,
          messages: historyPayload,
          mode,
          role,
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
        if (evtName === 'token') {
          const delta = String(payload.delta ?? '');
          patchAssistant((m) => ({ ...m, content: m.content + delta }));
        } else if (evtName === 'thought') {
          const delta = String(payload.delta ?? '');
          patchAssistant((m) => ({ ...m, thinking: (m.thinking || '') + delta }));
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
              t.id === callId
                ? { ...t, status: 'pending_approval', diff, modifiedPath }
                : t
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
              // ignore malformed SSE frame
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
      setStreaming(false);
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

  return (
    <section className="flex min-w-0 flex-1 flex-col border-r border-[var(--kali-border)] bg-[var(--kali-bg)]">
      {/* Agent configuration & session toolbar */}
      <div className="relative flex flex-wrap items-center justify-between gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-3.5 py-2">
        <div className="flex flex-wrap items-center gap-2">
          {/* Backend toggle */}
          <div className="flex items-center rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-0.5">
            {(
              [
                { id: 'ollama', label: 'Ollama Native' },
                { id: 'kilo', label: 'Kilo CLI' },
              ] as const
            ).map((b) => (
              <button
                key={b.id}
                type="button"
                onClick={() => onChangeBackend(b.id)}
                className={`rounded px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                  backend === b.id
                    ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                    : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                }`}
              >
                {b.label}
              </button>
            ))}
          </div>

          {/* Model selector */}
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
            <div className="flex items-center gap-1">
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
                className="max-w-[210px] rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
              >
                {!modelGroups.all.includes(model) && (
                  <option value="__current__">{model || 'Select model'}</option>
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
                {modelGroups.ollama.length > 0 && (
                  <optgroup label="Local Ollama">
                    {modelGroups.ollama.map((m) => (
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
            </div>
          )}

          {/* Mode tabs */}
          <div className="flex items-center rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-0.5">
            {MODE_LIST.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => onChangeMode(m.id)}
                className={`rounded px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap ${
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
            className={`flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium transition-colors ${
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
            className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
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
                Ollama Runtime Parameters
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
                <span className="font-mono text-[var(--kali-text)]">{temperature.toFixed(1)}</span>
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
          </div>
        )}
      </div>

      {/* Connection summary + Role routing strip */}
      <div className="flex items-center justify-between gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-bg)] px-4 py-1.5 text-[11px] text-[var(--kali-text-muted)]">
        <span className="truncate font-mono">
          {backend === 'ollama'
            ? ollamaStatus?.reachable
              ? `Ollama ${ollamaStatus.version || ''} · ${ollamaStatus.models.length} models · ${ollamaStatus.runningModels.length} loaded`
              : `Ollama unreachable at ${ollamaBaseUrl} (configure in Ollama & Kilo)`
            : kiloStatus?.cli?.installed
            ? `Kilo CLI ${kiloStatus.cli.version || ''} · ${kiloStatus.cli.freeModels?.length || 0} free · ${kiloStatus.cli.authStatus}`
            : 'Kilo CLI not detected in container PATH'}
        </span>
        <div className="flex shrink-0 items-center gap-2.5">
          {statusNotice && (
            <span className="truncate text-[var(--kali-accent-soft)]">{statusNotice}</span>
          )}
          {mappedRoleModel && mappedRoleModel !== model && (
            <button
              type="button"
              onClick={() => onChangeModel(mappedRoleModel)}
              className="font-mono text-[var(--kali-accent-soft)] hover:underline whitespace-nowrap"
              title={`Switch to assigned ${activeRoleKey} model`}
            >
              Switch to {mappedRoleModel}
            </button>
          )}
          <button
            type="button"
            onClick={onToggleInspector}
            className="font-mono text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] whitespace-nowrap"
          >
            {inspectorOpen ? 'Hide Context' : `Context (${attachments.length})`}
          </button>
        </div>
      </div>

      {/* Transcript area */}
      <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
        {messages.length === 0 ? (
          <div className="mx-auto max-w-xl py-8 space-y-5">
            <div className="space-y-1.5">
              <h2 className="font-display text-base font-semibold text-[var(--kali-text)]">
                KALI Coding Agent
              </h2>
              <p className="text-xs leading-5 text-[var(--kali-text-muted)]">
                Connected to {backend === 'ollama' ? 'local Ollama chat + tool calling' : 'Kilo CLI'} with{' '}
                {kiloStatus?.rules?.length ?? 0} discovered project rule file(s) and{' '}
                {kiloStatus?.mcpServers?.length ?? 0} MCP server(s).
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
                    void handleSend(task.prompt);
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
          messages.map((msg) => {
            if (msg.role === 'user') {
              return (
                <div key={msg.id} className="flex justify-end">
                  <div className="kali-panel-3d max-w-[85%] rounded-lg border border-[var(--kali-user-border)] bg-[var(--kali-user-bg)] px-3.5 py-2.5 text-[13px] leading-5 text-[var(--kali-text)]">
                    <div className="whitespace-pre-wrap">{msg.content}</div>
                    <div className="mt-1 text-right font-mono text-[10px] text-[var(--kali-text-faint)]">
                      {msg.timestamp}
                    </div>
                  </div>
                </div>
              );
            }

            if (msg.role === 'error') {
              return (
                <div
                  key={msg.id}
                  className="rounded-lg border border-[var(--kali-error)]/40 bg-[var(--kali-error)]/10 px-3.5 py-3 text-xs text-[var(--kali-error)]"
                >
                  <div className="font-semibold">Execution Error</div>
                  <div className="mt-1 whitespace-pre-wrap font-mono text-[11px]">{msg.content}</div>
                </div>
              );
            }

            const segments = splitMarkdownSegments(msg.content);
            const thinkOpen = Boolean(expandedThinking[msg.id]);

            return (
              <div
                key={msg.id}
                className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3"
              >
                {/* Header metadata (plain unboxed text) */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--kali-text-muted)]">
                  <div className="flex items-center gap-2">
                    <span className="font-display font-semibold text-[var(--kali-text)]">
                      Assistant
                    </span>
                    {msg.model && (
                      <>
                        <span>·</span>
                        <span className="font-mono">{msg.model}</span>
                      </>
                    )}
                    <span>·</span>
                    <span className="font-mono">{msg.timestamp}</span>
                  </div>
                  {(msg.usage?.promptTokens || msg.usage?.evalTokens || msg.usage?.latencyMs) ? (
                    <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-faint)]">
                      {msg.usage.promptTokens || 0} in / {msg.usage.evalTokens || 0} out
                      {typeof msg.usage.tokensPerSec === 'number' ? ` · ${msg.usage.tokensPerSec} tok/s` : ''}
                      {typeof msg.usage.latencyMs === 'number' ? ` · ${msg.usage.latencyMs}ms` : ''}
                    </span>
                  ) : null}
                </div>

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
                  {segments.length === 0 && streaming && msg.id === messages[messages.length - 1]?.id ? (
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

                {/* File Modification Recovery Bar */}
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
                    {confirmRestoreMsgId === msg.id ? (
                      <div className="flex items-center gap-1.5">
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
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmRestoreMsgId(msg.id)}
                        className="flex items-center gap-1 rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                      >
                        <RotateCcw className="h-3 w-3" />
                        <span>Restore Pre-Task Files</span>
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      {/* Composer */}
      <div className="border-t border-[var(--kali-border)] bg-[var(--kali-sidebar)] p-3.5 space-y-2.5">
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

        <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-2.5 focus-within:border-[var(--kali-accent)]">
          <textarea
            rows={3}
            value={composer}
            onChange={(e) => setComposer(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder={`Ask ${model} in ${mode.toUpperCase()} mode... (Ctrl+Enter to send)`}
            className="w-full resize-none bg-transparent text-[13px] leading-5 text-[var(--kali-text)] outline-none placeholder:text-[var(--kali-text-faint)]"
          />

          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--kali-border)] pt-2">
            <div className="relative flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setContextMenuOpen((v) => !v)}
                className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
              >
                <Paperclip className="h-3.5 w-3.5" />
                <span>@ Context</span>
              </button>

              {contextMenuOpen && (
                <div className="absolute bottom-full left-0 z-30 mb-1.5 w-52 rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)] p-1 shadow-xl">
                  <button
                    type="button"
                    onClick={() => void addContextAttachment('active_file')}
                    className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                  >
                    <FileCode2 className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
                    <span>Active Editor File</span>
                  </button>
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
                className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-45"
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>{enhancing ? 'Enhancing...' : 'Enhance Prompt'}</span>
              </button>
            </div>

            <div className="flex items-center gap-1.5">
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
