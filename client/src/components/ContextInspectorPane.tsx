import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileCode2,
  Files,
  FolderTree,
  GitBranch,
  Layers,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Terminal,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';
import type {
  ChatMessage,
  ContextAttachment,
  DiagnosticItem,
  KiloStatus,
  OpenTab,
  WorkspaceCommandResult,
  WorkspaceContextSummary,
} from '../types/ide';
import { estimateTokens, formatBytes } from '../utils/markdown';
import { inferLanguageFromPath } from '../utils/syntax';
import { redactSecrets } from '../utils/workspaceSecurity';

interface ContextInspectorPaneProps {
  activeTab: OpenTab | null;
  attachments: ContextAttachment[];
  onAttachQuick: (kind: 'active_file' | 'git_diff' | 'tree' | 'kilo_rules') => Promise<void>;
  onAttachFile: (path: string) => Promise<void>;
  onAttachOpenTabs?: () => void;
  onAttachDiagnostics?: () => void;
  onRemoveAttachment: (id: string) => void;
  onClearAttachments: () => void;
  workspaceContext: WorkspaceContextSummary | null;
  onRefreshContext: () => Promise<void>;
  onOpenFile: (path: string) => void;
  kiloStatus: KiloStatus | null;
  messages: ChatMessage[];
  numCtx?: number;
  diagnostics?: DiagnosticItem[];
  onDiagnosticsUpdate?: (items: DiagnosticItem[], command: string) => void;
  onJumpToDiagnostic?: (d: DiagnosticItem) => void;
  onOpenModelsView: () => void;
  onClose: () => void;
}

type InspectorTab = 'context' | 'timeline' | 'checks';

const VERIFY_PRESET_BUTTONS: Array<{ id: string; label: string; desc: string }> = [
  { id: 'tsc', label: 'TypeScript', desc: 'npx tsc --noEmit' },
  { id: 'lint', label: 'Lint', desc: 'npm run lint' },
  { id: 'build', label: 'Vite Build', desc: 'npm run build' },
  { id: 'py_tests', label: 'Python Tests', desc: 'unittest suite' },
  { id: 'git_status', label: 'Git Status', desc: 'git status' },
  { id: 'git_diff', label: 'Git Diff Stat', desc: 'git diff --stat' },
];

export function ContextInspectorPane({
  activeTab,
  attachments,
  onAttachQuick,
  onAttachFile,
  onAttachOpenTabs,
  onAttachDiagnostics,
  onRemoveAttachment,
  onClearAttachments,
  workspaceContext,
  onRefreshContext,
  onOpenFile,
  kiloStatus,
  messages,
  numCtx = 32768,
  diagnostics = [],
  onDiagnosticsUpdate,
  onJumpToDiagnostic,
  onOpenModelsView,
  onClose,
}: ContextInspectorPaneProps) {
  const [tab, setTab] = useState<InspectorTab>('context');
  const [refreshingCtx, setRefreshingCtx] = useState(false);

  const [customCmd, setCustomCmd] = useState('');
  const [runningCheck, setRunningCheck] = useState<string | null>(null);
  const [checkResult, setCheckResult] = useState<WorkspaceCommandResult | null>(null);

  const attachmentTokens = useMemo(
    () => attachments.reduce((sum, item) => sum + estimateTokens(item.content), 0),
    [attachments]
  );

  const historyTokens = useMemo(
    () => messages.reduce((sum, m) => sum + estimateTokens(m.content), 0),
    [messages]
  );

  const totalBudgetTokens = attachmentTokens + historyTokens;
  const budgetPct = Math.min(100, Math.round((totalBudgetTokens / Math.max(1, numCtx)) * 100));

  const secretHits = useMemo(() => {
    let count = 0;
    for (const att of attachments) {
      count += redactSecrets(att.content).redactedCount;
    }
    return count;
  }, [attachments]);

  const activeDiagnostics = useMemo(
    () => (checkResult?.diagnostics && checkResult.diagnostics.length > 0 ? checkResult.diagnostics : diagnostics),
    [checkResult, diagnostics]
  );

  const timelineEvents = useMemo(() => {
    const items: Array<{
      id: string;
      kind: 'tool' | 'turn' | 'lifecycle';
      title: string;
      detail: string;
      status: string;
      durationMs?: number;
      path?: string;
      timestamp: string;
    }> = [];

    for (const msg of messages) {
      if (msg.role === 'assistant') {
        if (msg.events && msg.events.length > 0) {
          for (const ev of msg.events) {
            items.push({
              id: ev.id,
              kind: 'lifecycle',
              title: ev.type,
              detail: ev.detail || ev.type,
              status:
                ev.type.includes('failed') || ev.type.includes('cancelled')
                  ? 'fail'
                  : 'done',
              timestamp: ev.timestamp.slice(11, 19),
            });
          }
        }
        if (msg.tools && msg.tools.length > 0) {
          for (const t of msg.tools) {
            const pathArg =
              typeof t.arguments?.path === 'string'
                ? t.arguments.path
                : t.modifiedPath;
            items.push({
              id: `${msg.id}-${t.id}`,
              kind: 'tool',
              title: t.name,
              detail: pathArg || JSON.stringify(t.arguments).slice(0, 72),
              status: t.status,
              durationMs: t.durationMs,
              path: pathArg,
              timestamp: msg.timestamp,
            });
          }
        }
        if (msg.usage?.latencyMs || msg.usage?.evalTokens) {
          items.push({
            id: `${msg.id}-turn`,
            kind: 'turn',
            title: msg.model || 'Assistant turn',
            detail: `${msg.usage?.promptTokens ?? 0} in / ${msg.usage?.evalTokens ?? 0} out${
              msg.usage?.tokensPerSec ? ` · ${msg.usage.tokensPerSec} tok/s` : ''
            }`,
            status: 'done',
            durationMs: msg.usage?.latencyMs,
            timestamp: msg.timestamp,
          });
        }
      }
    }
    return items.reverse().slice(0, 50);
  }, [messages]);

  const handleRunCheck = async (payload: { preset?: string; command?: string }, key: string) => {
    setRunningCheck(key);
    try {
      const res = await fetch('/api/workspace/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = (await res.json()) as WorkspaceCommandResult;
      setCheckResult(data);
      if (onDiagnosticsUpdate) {
        onDiagnosticsUpdate(data.diagnostics || [], data.command);
      }
    } catch (err) {
      setCheckResult({
        ok: false,
        command: payload.command || payload.preset || '',
        exitCode: 1,
        durationMs: 0,
        stdout: '',
        stderr: err instanceof Error ? err.message : String(err),
        diagnostics: [],
      });
    } finally {
      setRunningCheck(null);
    }
  };

  return (
    <aside className="kali-panel-3d flex w-80 shrink-0 flex-col border-l border-[var(--kali-border)] bg-[var(--kali-sidebar)]">
      {/* Drawer Header */}
      <div className="flex h-10 shrink-0 items-center justify-between border-b border-[var(--kali-border)] px-3">
        <div className="flex items-center gap-1">
          {(
            [
              { id: 'context', label: `Context${attachments.length ? ` (${attachments.length})` : ''}` },
              { id: 'timeline', label: 'Timeline' },
              {
                id: 'checks',
                label: `Checks${activeDiagnostics.length ? ` (${activeDiagnostics.length})` : ''}`,
              },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`rounded px-2 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                tab === item.id
                  ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                  : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={onClose}
          title="Hide Context & Inspector Drawer"
          className="rounded p-1 text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* CONTEXT TAB */}
      {tab === 'context' && (
        <div className="flex-1 space-y-4 overflow-y-auto p-3">
          {/* Quick Attach Actions */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-display text-[11px] font-semibold text-[var(--kali-text-muted)]">
                Quick Attach
              </span>
              {attachments.length > 0 && (
                <button
                  type="button"
                  onClick={onClearAttachments}
                  className="text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-error)]"
                >
                  Clear All
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                onClick={() => void onAttachQuick('active_file')}
                className="flex items-center gap-1.5 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
              >
                <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                <span className="truncate">Active File</span>
              </button>
              <button
                type="button"
                onClick={() => void onAttachQuick('git_diff')}
                className="flex items-center gap-1.5 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
              >
                <GitBranch className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                <span className="truncate">Git Diff</span>
              </button>
              <button
                type="button"
                onClick={() => void onAttachQuick('tree')}
                className="flex items-center gap-1.5 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
              >
                <FolderTree className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                <span className="truncate">File Tree</span>
              </button>
              <button
                type="button"
                onClick={() => void onAttachQuick('kilo_rules')}
                className="flex items-center gap-1.5 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
              >
                <Wrench className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                <span className="truncate">Kilo Rules</span>
              </button>
              {onAttachOpenTabs && (
                <button
                  type="button"
                  onClick={onAttachOpenTabs}
                  className="flex items-center gap-1.5 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
                >
                  <Files className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                  <span className="truncate">Open Tabs</span>
                </button>
              )}
              {onAttachDiagnostics && (
                <button
                  type="button"
                  onClick={onAttachDiagnostics}
                  className="flex items-center gap-1.5 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left text-xs text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
                >
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--kali-warning)]" />
                  <span className="truncate">Diagnostics</span>
                </button>
              )}
            </div>
          </div>

          {/* Context Token Budget & Secret Guard */}
          <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)] p-3 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-[var(--kali-text)]">Context Window Budget</span>
              <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                ~{totalBudgetTokens.toLocaleString()} / {numCtx.toLocaleString()} ({budgetPct}%)
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded bg-[var(--kali-surface-alt)]">
              <div
                className={`h-full transition-all ${
                  budgetPct >= 85
                    ? 'bg-[var(--kali-error)]'
                    : budgetPct >= 65
                    ? 'bg-[var(--kali-warning)]'
                    : 'bg-[var(--kali-accent)]'
                }`}
                style={{ width: `${budgetPct}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-[11px] font-mono tabular-nums text-[var(--kali-text-muted)]">
              <span>Attachments: ~{attachmentTokens}</span>
              <span>History: ~{historyTokens}</span>
            </div>
            {secretHits > 0 && (
              <div className="flex items-center gap-1.5 border-t border-[var(--kali-border)] pt-2 text-[11px] text-[var(--kali-warning)]">
                <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                <span>{secretHits} secret/token pattern(s) detected; masked before cloud dispatch.</span>
              </div>
            )}
          </div>

          {/* Attached Context Stack */}
          <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)]">
            <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-3 py-2">
              <span className="text-xs font-semibold text-[var(--kali-text)]">
                Attached Prompt Context
              </span>
              <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                ~{attachmentTokens.toLocaleString()} tok
              </span>
            </div>
            {attachments.length === 0 ? (
              <div className="px-3 py-3 text-xs text-[var(--kali-text-faint)]">
                No manual context attached. Use Quick Attach above, drag files from Explorer, or use the paperclip icon.
              </div>
            ) : (
              <div className="divide-y divide-[var(--kali-border)]">
                {attachments.map((att) => {
                  const estTokens = estimateTokens(att.content);
                  return (
                    <div
                      key={att.id}
                      className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          if (att.path) onOpenFile(att.path);
                        }}
                        className="min-w-0 flex-1 text-left"
                      >
                        <div className="truncate font-mono font-medium text-[var(--kali-text)]">
                          {att.label}
                        </div>
                        <div className="truncate font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                          {att.kind || 'context'} · {att.content.length.toLocaleString()} chars (~{estTokens} tok)
                        </div>
                      </button>
                      <button
                        type="button"
                        onClick={() => onRemoveAttachment(att.id)}
                        title="Remove from context"
                        className="rounded p-1 text-[var(--kali-text-faint)] hover:text-[var(--kali-error)]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Active Editor File */}
          <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)] p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[var(--kali-text)]">Active Editor Target</span>
              {activeTab && (
                <button
                  type="button"
                  onClick={() => void onAttachQuick('active_file')}
                  className="flex items-center gap-1 text-[11px] font-medium text-[var(--kali-accent-soft)] hover:underline"
                >
                  <Plus className="h-3 w-3" />
                  <span>Attach</span>
                </button>
              )}
            </div>
            {activeTab ? (
              <div className="space-y-1 font-mono text-[11px]">
                <div className="truncate text-[var(--kali-text)]">{activeTab.path}</div>
                <div className="tabular-nums text-[var(--kali-text-muted)]">
                  {inferLanguageFromPath(activeTab.path)} · {activeTab.content.split('\n').length} lines ·{' '}
                  {activeTab.content !== activeTab.savedContent ? 'Unsaved' : 'Saved'}
                </div>
              </div>
            ) : (
              <div className="text-xs text-[var(--kali-text-faint)]">No file currently focused.</div>
            )}
          </div>

          {/* Workspace Index Summary */}
          <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)] p-3 space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Layers className="h-3.5 w-3.5 text-[var(--kali-accent-soft)]" />
                <span className="text-xs font-semibold text-[var(--kali-text)]">Workspace Index</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  setRefreshingCtx(true);
                  void onRefreshContext().finally(() => setRefreshingCtx(false));
                }}
                title="Refresh workspace index"
                className="rounded p-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
              >
                <RefreshCw className={`h-3 w-3 ${refreshingCtx ? 'animate-spin' : ''}`} />
              </button>
            </div>

            {workspaceContext ? (
              <div className="space-y-2.5 text-xs">
                <div className="grid grid-cols-3 gap-2 border-y border-[var(--kali-border)] py-2 font-mono tabular-nums">
                  <div>
                    <div className="text-[10px] text-[var(--kali-text-faint)]">Files</div>
                    <div className="font-semibold text-[var(--kali-text)]">{workspaceContext.fileCount}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[var(--kali-text-faint)]">Dirs</div>
                    <div className="font-semibold text-[var(--kali-text)]">{workspaceContext.dirCount}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-[var(--kali-text-faint)]">Size</div>
                    <div className="font-semibold text-[var(--kali-text)]">
                      {formatBytes(workspaceContext.totalBytes)}
                    </div>
                  </div>
                </div>

                {workspaceContext.languages.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[11px] text-[var(--kali-text-muted)]">Top Languages</div>
                    <div className="grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px] tabular-nums">
                      {workspaceContext.languages.slice(0, 6).map((lang) => (
                        <div key={lang.ext} className="flex items-center justify-between">
                          <span className="text-[var(--kali-text)]">{lang.ext}</span>
                          <span className="text-[var(--kali-text-muted)]">{lang.files}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {workspaceContext.keyFiles.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[11px] text-[var(--kali-text-muted)]">Key Entrypoints</div>
                    <div className="space-y-1">
                      {workspaceContext.keyFiles.map((kf) => (
                        <div key={kf} className="flex items-center justify-between gap-1 text-[11px]">
                          <button
                            type="button"
                            onClick={() => onOpenFile(kf)}
                            className="min-w-0 flex-1 truncate text-left font-mono text-[var(--kali-accent-soft)] hover:underline"
                          >
                            {kf}
                          </button>
                          <button
                            type="button"
                            onClick={() => void onAttachFile(kf)}
                            title={`Attach ${kf} to prompt`}
                            className="shrink-0 rounded px-1.5 py-0.5 text-[10px] text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
                          >
                            +Ctx
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="text-xs text-[var(--kali-text-faint)]">Indexing workspace files...</div>
            )}
          </div>
        </div>
      )}

      {/* TIMELINE & RULES TAB */}
      {tab === 'timeline' && (
        <div className="flex-1 space-y-4 overflow-y-auto p-3">
          {/* Active Rules, Skills & MCP Summary */}
          <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)] p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[var(--kali-text)]">Kilo Guardrails & Skills</span>
              <button
                type="button"
                onClick={onOpenModelsView}
                className="text-[11px] font-medium text-[var(--kali-accent-soft)] hover:underline"
              >
                Configure
              </button>
            </div>
            <div className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
              {kiloStatus?.rules?.length ?? 0} rule file(s) · {kiloStatus?.skills?.length ?? 0} skill(s) ·{' '}
              {kiloStatus?.mcpServers?.length ?? 0} MCP server(s)
            </div>
            {kiloStatus?.rules && kiloStatus.rules.length > 0 && (
              <div className="space-y-1 border-t border-[var(--kali-border)] pt-2">
                {kiloStatus.rules.map((r) => (
                  <button
                    key={r.path}
                    type="button"
                    onClick={() => onOpenFile(r.relPath)}
                    className="flex w-full items-center justify-between gap-2 text-left font-mono text-[11px] hover:underline"
                  >
                    <span className="truncate text-[var(--kali-accent-soft)]">{r.relPath}</span>
                    <span className="shrink-0 text-[var(--kali-text-faint)]">{r.scope}</span>
                  </button>
                ))}
              </div>
            )}
            {kiloStatus?.skills && kiloStatus.skills.length > 0 && (
              <div className="space-y-1 border-t border-[var(--kali-border)] pt-2">
                {kiloStatus.skills.map((sk) => (
                  <button
                    key={sk.path}
                    type="button"
                    onClick={() => onOpenFile(sk.relPath)}
                    className="flex w-full items-center justify-between gap-2 text-left font-mono text-[11px] hover:underline"
                  >
                    <span className="truncate text-[var(--kali-text)]">{sk.name}</span>
                    <span className="shrink-0 text-[var(--kali-text-faint)]">{sk.scope}</span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Live Execution Timeline */}
          <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)]">
            <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-3 py-2">
              <span className="text-xs font-semibold text-[var(--kali-text)]">Session Execution Trace</span>
              <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                {timelineEvents.length} events
              </span>
            </div>
            {timelineEvents.length === 0 ? (
              <div className="px-3 py-4 text-xs text-[var(--kali-text-faint)]">
                Unified request events, tool calls, file edits, and model latency metrics appear here in real time.
              </div>
            ) : (
              <div className="divide-y divide-[var(--kali-border)]">
                {timelineEvents.map((ev) => (
                  <div key={ev.id} className="space-y-0.5 px-3 py-2 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-mono font-medium text-[var(--kali-text)]">
                        {ev.status === 'done' ? (
                          <CheckCircle2 className="h-3 w-3 shrink-0 text-[var(--kali-success)]" />
                        ) : ev.status === 'fail' ? (
                          <ShieldAlert className="h-3 w-3 shrink-0 text-[var(--kali-error)]" />
                        ) : (
                          <Clock className="h-3 w-3 shrink-0 text-[var(--kali-accent-soft)]" />
                        )}
                        <span className="truncate">{ev.title}</span>
                      </span>
                      <span className="shrink-0 font-mono text-[10px] tabular-nums text-[var(--kali-text-faint)]">
                        {typeof ev.durationMs === 'number' ? `${ev.durationMs}ms` : ev.timestamp}
                      </span>
                    </div>
                    {ev.path ? (
                      <button
                        type="button"
                        onClick={() => onOpenFile(ev.path!)}
                        className="block w-full truncate text-left font-mono text-[11px] text-[var(--kali-accent-soft)] hover:underline"
                      >
                        {ev.detail}
                      </button>
                    ) : (
                      <div className="truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
                        {ev.detail}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* CHECKS & SAFE RUNNER TAB */}
      {tab === 'checks' && (
        <div className="flex-1 space-y-3 overflow-y-auto p-3">
          <div className="space-y-1.5">
            <div className="font-display text-[11px] font-semibold text-[var(--kali-text-muted)]">
              Verification Presets
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              {VERIFY_PRESET_BUTTONS.map((p) => {
                const isRunning = runningCheck === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    disabled={Boolean(runningCheck)}
                    onClick={() => void handleRunCheck({ preset: p.id }, p.id)}
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-left transition-colors hover:border-[var(--kali-border-strong)] disabled:opacity-50"
                  >
                    <div className="flex items-center justify-between text-xs font-medium text-[var(--kali-text)]">
                      <span>{p.label}</span>
                      <Play className="h-3 w-3 text-[var(--kali-accent-soft)]" />
                    </div>
                    <div className="truncate font-mono text-[10px] text-[var(--kali-text-faint)]">
                      {isRunning ? 'Running...' : p.desc}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="font-display text-[11px] font-semibold text-[var(--kali-text-muted)]">
              Allowlisted Command
            </div>
            <div className="flex gap-1.5">
              <input
                value={customCmd}
                onChange={(e) => setCustomCmd(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && customCmd.trim() && !runningCheck) {
                    void handleRunCheck({ command: customCmd.trim() }, 'custom');
                  }
                }}
                placeholder="npm run lint"
                className="min-w-0 flex-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
              />
              <button
                type="button"
                disabled={!customCmd.trim() || Boolean(runningCheck)}
                onClick={() => void handleRunCheck({ command: customCmd.trim() }, 'custom')}
                className="kali-btn-primary-3d rounded px-2.5 py-1 text-xs font-medium text-white disabled:opacity-45"
              >
                Run
              </button>
            </div>
            <p className="text-[11px] text-[var(--kali-text-faint)]">
              Allowed binaries: npm, npx, node, python3, pytest, git, ls, wc.
            </p>
          </div>

          {activeDiagnostics.length > 0 && (
            <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)]">
              <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-3 py-2 text-xs">
                <span className="font-semibold text-[var(--kali-text)]">Parsed Diagnostics</span>
                <span className="font-mono text-[11px] tabular-nums text-[var(--kali-warning)]">
                  {activeDiagnostics.length} issue(s)
                </span>
              </div>
              <div className="max-h-48 divide-y divide-[var(--kali-border)] overflow-y-auto">
                {activeDiagnostics.map((d, idx) => (
                  <button
                    key={`${d.file}-${d.line}-${idx}`}
                    type="button"
                    onClick={() => {
                      if (onJumpToDiagnostic) onJumpToDiagnostic(d);
                      else onOpenFile(d.file);
                    }}
                    className="block w-full px-3 py-2 text-left hover:bg-[var(--kali-surface-alt)]"
                  >
                    <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                      <span className="truncate text-[var(--kali-accent-soft)]">
                        {d.file}:{d.line}:{d.col ?? 1}
                      </span>
                      <span
                        className={
                          d.severity === 'error'
                            ? 'text-[var(--kali-error)]'
                            : 'text-[var(--kali-warning)]'
                        }
                      >
                        {d.code || d.severity}
                      </span>
                    </div>
                    <div className="mt-0.5 line-clamp-2 text-[11px] text-[var(--kali-text-muted)]">
                      {d.message}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {checkResult && (
            <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)]">
              <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-3 py-2 text-[11px] font-mono tabular-nums">
                <span className="flex items-center gap-1.5 truncate text-[var(--kali-text)]">
                  <Terminal className="h-3 w-3 shrink-0 text-[var(--kali-accent-soft)]" />
                  <span className="truncate">$ {checkResult.command}</span>
                </span>
                <span
                  className={
                    checkResult.ok
                      ? 'shrink-0 text-[var(--kali-success)]'
                      : 'shrink-0 text-[var(--kali-error)]'
                  }
                >
                  exit {checkResult.exitCode} · {checkResult.durationMs}ms
                </span>
              </div>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap bg-[var(--kali-editor-bg)] p-2.5 font-mono text-[11px] leading-4 text-[var(--kali-text-muted)]">
                {[checkResult.stdout, checkResult.stderr].filter(Boolean).join('\n').trim() ||
                  '(no output)'}
              </pre>
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
