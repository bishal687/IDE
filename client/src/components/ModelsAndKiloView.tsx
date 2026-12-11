import { useMemo, useState } from 'react';
import {
  Activity,
  BookOpen,
  CheckCircle2,
  Cpu,
  Download,
  FileText,
  HardDrive,
  Layers,
  Play,
  Plus,
  RefreshCw,
  Server,
  Shield,
  ShieldAlert,
  Sparkles,
  Square,
  Trash2,
  Wrench,
  X,
  Zap,
} from 'lucide-react';
import type {
  AuditLogEntry,
  CatalogModelProfile,
  HardwareSnapshot,
  KiloStatus,
  ModelCapabilityReport,
  ModelRoleKey,
  OllamaStatus,
  RoleModelsMap,
  ToolRegistryEntry,
  ToolValidationRecord,
} from '../types/ide';
import { formatBytes } from '../utils/markdown';

interface ModelsAndKiloViewProps {
  ollamaBaseUrl: string;
  onChangeOllamaBaseUrl: (url: string) => void;
  ollamaStatus: OllamaStatus | null;
  kiloStatus: KiloStatus | null;
  hardware: HardwareSnapshot | null;
  catalog: CatalogModelProfile[];
  toolValidations: Record<string, ToolValidationRecord>;
  onSaveToolValidation: (record: ToolValidationRecord) => void;
  capabilityReports?: Record<string, ModelCapabilityReport>;
  onSaveCapabilityReport?: (report: ModelCapabilityReport) => void;
  toolRegistry?: ToolRegistryEntry[];
  auditLogs?: AuditLogEntry[];
  onRefreshGovernance?: () => Promise<void>;
  roleModels: RoleModelsMap;
  onChangeRoleModel: (role: ModelRoleKey, modelName: string) => void;
  activeChatModel: string;
  onUseModelInChat: (model: string, backend: 'ollama' | 'kilo') => void;
  onRefreshAll: () => Promise<void>;
}

const ROLE_DESCRIPTIONS: Array<{ key: ModelRoleKey; label: string; hint: string }> = [
  { key: 'coding_agent', label: 'Coding Agent', hint: 'Multi-file editing & tools' },
  { key: 'fast_assistant', label: 'Fast Ask', hint: 'Quick Q&A & inline lookups' },
  { key: 'code_review', label: 'Code Review', hint: 'Bug & security audits' },
  { key: 'prompt_enhancement', label: 'Prompt Enhancer', hint: 'Fast prompt structuring' },
  { key: 'documentation', label: 'Docs Writer', hint: 'READMEs & docstrings' },
];

export function ModelsAndKiloView({
  ollamaBaseUrl,
  onChangeOllamaBaseUrl,
  ollamaStatus,
  kiloStatus,
  hardware,
  catalog,
  toolValidations,
  onSaveToolValidation,
  capabilityReports = {},
  onSaveCapabilityReport,
  toolRegistry = [],
  auditLogs = [],
  onRefreshGovernance,
  roleModels,
  onChangeRoleModel,
  activeChatModel,
  onUseModelInChat,
  onRefreshAll,
}: ModelsAndKiloViewProps) {
  const [baseUrlDraft, setBaseUrlDraft] = useState(ollamaBaseUrl);
  const [refreshing, setRefreshing] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  // Pull state
  const [pullModelName, setPullModelName] = useState('');
  const [pulling, setPulling] = useState(false);
  const [pullStatusText, setPullStatusText] = useState('');
  const [pullPct, setPullPct] = useState<number | null>(null);

  // Selected model operations
  const [selectedModel, setSelectedModel] = useState<string>(activeChatModel.replace(/^ollama\//, ''));
  const [loadKeepAlive, setLoadKeepAlive] = useState('10m');
  const [busyModelAction, setBusyModelAction] = useState<string | null>(null);
  const [confirmDeleteModel, setConfirmDeleteModel] = useState<string | null>(null);

  // Inspect modal/panel
  const [inspectData, setInspectData] = useState<{ model: string; json: Record<string, unknown> } | null>(null);

  // Copy / Alias form
  const [copyOpen, setCopyOpen] = useState(false);
  const [copyDest, setCopyDest] = useState('');

  // Embed test
  const [embedOpen, setEmbedOpen] = useState(false);
  const [embedInput, setEmbedInput] = useState('KALI IDE semantic code retrieval test');
  const [embedResult, setEmbedResult] = useState<string | null>(null);

  // Create custom model
  const [createOpen, setCreateOpen] = useState(false);
  const [createName, setCreateName] = useState('');
  const [createFrom, setCreateFrom] = useState('');
  const [createSystem, setCreateSystem] = useState('You are a concise software engineering assistant.');
  const [createCtx, setCreateCtx] = useState(32768);
  const [createTemp, setCreateTemp] = useState(0.2);

  // Kilo apply Ollama
  const [kiloScope, setKiloScope] = useState<'project' | 'global'>('project');
  const [kiloModelDraft, setKiloModelDraft] = useState('');
  const [kiloContext, setKiloContext] = useState(32768);
  const [kiloOutput, setKiloOutput] = useState(8192);
  const [allowSidecar, setAllowSidecar] = useState(false);

  // Kilo MCP
  const [mcpName, setMcpName] = useState('');
  const [mcpScope, setMcpScope] = useState<'project' | 'global'>('project');
  const [mcpType, setMcpType] = useState<'local' | 'remote'>('local');
  const [mcpTarget, setMcpTarget] = useState('');
  const [mcpEnabled, setMcpEnabled] = useState(true);

  // Kilo Rules
  const [ruleName, setRuleName] = useState('.kilorules');
  const [ruleContent, setRuleContent] = useState('');

  const installedNames = useMemo(
    () => (ollamaStatus?.models ?? []).map((m) => m.name || m.model || '').filter(Boolean),
    [ollamaStatus]
  );

  const kiloFreeModels = useMemo(() => kiloStatus?.cli?.freeModels ?? [], [kiloStatus]);

  const roleChoices = useMemo(() => {
    const kiloOllama = kiloStatus?.cli?.ollamaModels ?? [];
    return Array.from(
      new Set([
        ...installedNames,
        ...kiloFreeModels,
        ...kiloOllama,
      ])
    );
  }, [installedNames, kiloFreeModels, kiloStatus]);

  const bestLocalCandidate = useMemo(() => {
    const installedMatch = catalog.find(
      (c) => c.installed && c.fitStatus === 'compatible' && c.toolCalling === 'candidate'
    );
    if (installedMatch) return installedMatch;
    return (
      catalog.find((c) => c.fitStatus === 'compatible' && c.toolCalling === 'candidate') ||
      catalog[0] ||
      null
    );
  }, [catalog]);

  const effectiveModel = selectedModel || installedNames[0] || activeChatModel.replace(/^ollama\//, '');
  const targetIsJsonc =
    kiloScope === 'project' ? Boolean(kiloStatus?.projectIsJsonc) : Boolean(kiloStatus?.globalIsJsonc);
  const mcpTargetIsJsonc =
    mcpScope === 'project' ? Boolean(kiloStatus?.projectIsJsonc) : Boolean(kiloStatus?.globalIsJsonc);

  const runRefresh = async () => {
    setRefreshing(true);
    try {
      await onRefreshAll();
    } finally {
      setRefreshing(false);
    }
  };

  const handleApplyBaseUrl = async () => {
    const trimmed = baseUrlDraft.trim();
    if (!trimmed) return;
    onChangeOllamaBaseUrl(trimmed);
    setFeedback({ kind: 'ok', text: `Ollama endpoint set to ${trimmed}` });
    await onRefreshAll();
  };

  const handlePull = async (overrideModel?: string) => {
    const target = (overrideModel ?? pullModelName).trim();
    if (!target || pulling) return;
    setPulling(true);
    setPullStatusText(`Pulling ${target}...`);
    setPullPct(null);
    setFeedback(null);
    try {
      const res = await fetch('/api/ollama/pull', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: target }),
      });
      if (!res.ok || !res.body) {
        setFeedback({ kind: 'err', text: `Failed to start pull (${res.status})` });
        setPulling(false);
        return;
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const frames = buf.split('\n\n');
        buf = frames.pop() ?? '';
        for (const frame of frames) {
          let evt = 'message';
          const dataLines: string[] = [];
          for (const ln of frame.split('\n')) {
            if (ln.startsWith('event:')) evt = ln.slice(6).trim();
            else if (ln.startsWith('data:')) dataLines.push(ln.slice(5).trim());
          }
          if (!dataLines.length) continue;
          try {
            const payload = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
            if (evt === 'progress') {
              setPullStatusText(String(payload.status || 'Downloading...'));
              const completed = Number(payload.completed);
              const total = Number(payload.total);
              if (total > 0 && completed >= 0) {
                setPullPct(Math.min(100, Math.round((completed / total) * 100)));
              }
            } else if (evt === 'done') {
              setFeedback({ kind: 'ok', text: `Pulled ${target}` });
              if (!overrideModel) setPullModelName('');
              await onRefreshAll();
            } else if (evt === 'error') {
              setFeedback({ kind: 'err', text: String(payload.error || 'Pull failed') });
            }
          } catch {
            // ignore partial frame
          }
        }
      }
    } finally {
      setPulling(false);
      setPullStatusText('');
      setPullPct(null);
    }
  };

  const handleValidateTools = async (modelName: string) => {
    setBusyModelAction(`validate:${modelName}`);
    setFeedback(null);
    try {
      const res = await fetch('/api/ollama/validate-tools', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: modelName }),
      });
      const rec = (await res.json()) as ToolValidationRecord;
      if (rec && rec.model) {
        onSaveToolValidation(rec);
        setFeedback({
          kind: rec.ok ? 'ok' : 'err',
          text: rec.ok
            ? `${modelName} verified for function tool calling (${rec.latencyMs}ms)`
            : `${modelName} tool validation failed: ${rec.error || 'No tool_calls returned'}`,
        });
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleCapabilityProbe = async (modelName: string) => {
    setBusyModelAction(`cap:${modelName}`);
    setFeedback(null);
    try {
      const res = await fetch('/api/ollama/capability-test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: modelName }),
      });
      const report = (await res.json()) as ModelCapabilityReport;
      if (report && report.model && onSaveCapabilityReport) {
        onSaveCapabilityReport(report);
      }
      const checks = [
        report.basicChat,
        report.streaming,
        report.structuredOutput,
        report.toolCalling,
        report.toolContinuation,
      ];
      const passed = checks.filter(Boolean).length;
      setFeedback({
        kind: report.basicChat && !report.error ? 'ok' : 'err',
        text: report.error
          ? `${modelName} probe error: ${report.error}`
          : `${modelName} capability probe: ${passed}/5 checks passed (${report.latencyMs}ms)`,
      });
      if (onRefreshGovernance) await onRefreshGovernance();
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleLoadModel = async (modelName: string) => {
    setBusyModelAction(`load:${modelName}`);
    setFeedback(null);
    try {
      const res = await fetch('/api/ollama/load', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: modelName, keepAlive: loadKeepAlive }),
      });
      if (!res.ok) {
        const d = (await res.json().catch(() => ({}))) as { error?: string };
        setFeedback({ kind: 'err', text: d.error || `Failed to load ${modelName}` });
      } else {
        setFeedback({ kind: 'ok', text: `Loaded ${modelName} into memory (${loadKeepAlive})` });
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleUnloadModel = async (modelName: string) => {
    setBusyModelAction(`unload:${modelName}`);
    setFeedback(null);
    try {
      const res = await fetch('/api/ollama/unload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: modelName }),
      });
      if (!res.ok) {
        const d = (await res.json().catch(() => ({}))) as { error?: string };
        setFeedback({ kind: 'err', text: d.error || `Failed to unload ${modelName}` });
      } else {
        setFeedback({ kind: 'ok', text: `Unloaded ${modelName}` });
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleInspectModel = async (modelName: string) => {
    setBusyModelAction(`show:${modelName}`);
    try {
      const res = await fetch('/api/ollama/show', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: modelName }),
      });
      const data = (await res.json()) as Record<string, unknown>;
      if (!res.ok) {
        setFeedback({ kind: 'err', text: String(data.error || 'Inspect failed') });
      } else {
        setInspectData({ model: modelName, json: data });
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleDeleteModel = async (modelName: string) => {
    setBusyModelAction(`delete:${modelName}`);
    try {
      const res = await fetch('/api/ollama/model', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ baseUrl: ollamaBaseUrl, model: modelName }),
      });
      if (!res.ok) {
        const d = (await res.json().catch(() => ({}))) as { error?: string };
        setFeedback({ kind: 'err', text: d.error || `Delete failed for ${modelName}` });
      } else {
        setFeedback({ kind: 'ok', text: `Deleted ${modelName}` });
        setConfirmDeleteModel(null);
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleCopyAlias = async () => {
    if (!effectiveModel || !copyDest.trim()) return;
    setBusyModelAction('copy');
    try {
      const res = await fetch('/api/ollama/copy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          baseUrl: ollamaBaseUrl,
          source: effectiveModel,
          destination: copyDest.trim(),
        }),
      });
      const d = (await res.json().catch(() => ({}))) as { error?: string };
      if (!res.ok) setFeedback({ kind: 'err', text: d.error || 'Copy failed' });
      else {
        setFeedback({ kind: 'ok', text: `Copied ${effectiveModel} -> ${copyDest.trim()}` });
        setCopyDest('');
        setCopyOpen(false);
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleEmbedTest = async () => {
    if (!effectiveModel || !embedInput.trim()) return;
    setBusyModelAction('embed');
    setEmbedResult(null);
    try {
      const res = await fetch('/api/ollama/embed', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          baseUrl: ollamaBaseUrl,
          model: effectiveModel,
          input: embedInput.trim(),
        }),
      });
      const d = (await res.json()) as {
        embeddings?: number[][];
        latencyMs?: number;
        error?: string;
      };
      if (!res.ok) {
        setEmbedResult(d.error || 'Embedding failed');
      } else {
        const dims = Array.isArray(d.embeddings?.[0]) ? d.embeddings[0].length : 0;
        setEmbedResult(
          `${dims} dimensions · ${d.latencyMs ?? 0} ms · sample [${(d.embeddings?.[0] || [])
            .slice(0, 4)
            .map((v) => v.toFixed(4))
            .join(', ')}...]`
        );
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleCreateCustomModel = async () => {
    if (!createName.trim() || !(createFrom.trim() || effectiveModel)) return;
    setBusyModelAction('create');
    try {
      const res = await fetch('/api/ollama/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          baseUrl: ollamaBaseUrl,
          model: createName.trim(),
          from: createFrom.trim() || effectiveModel,
          system: createSystem.trim() || undefined,
          parameters: { num_ctx: createCtx, temperature: createTemp },
        }),
      });
      const d = (await res.json().catch(() => ({}))) as { error?: string };
      if (!res.ok) setFeedback({ kind: 'err', text: d.error || 'Create failed' });
      else {
        setFeedback({ kind: 'ok', text: `Created custom model ${createName.trim()}` });
        setCreateName('');
        setCreateOpen(false);
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleApplyOllamaToKilo = async (overrideModel?: string) => {
    const modelToApply = (overrideModel ?? kiloModelDraft).trim() || effectiveModel;
    if (!modelToApply) {
      setFeedback({ kind: 'err', text: 'Select or enter a model name first.' });
      return;
    }
    setBusyModelAction('kilo-apply');
    try {
      const res = await fetch('/api/kilo/apply-ollama', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope: kiloScope,
          model: modelToApply,
          baseUrl: ollamaBaseUrl,
          context: kiloContext,
          output: kiloOutput,
          allowSidecarForJsonc: allowSidecar,
        }),
      });
      const d = (await res.json()) as {
        ok?: boolean;
        path?: string;
        backupPath?: string | null;
        warnings?: string[];
        error?: string;
      };
      if (!res.ok) {
        setFeedback({ kind: 'err', text: d.error || 'Failed to update Kilo config' });
      } else {
        const warnText = d.warnings?.length ? ` (${d.warnings.join(' ')})` : '';
        setFeedback({
          kind: 'ok',
          text: `Configured Kilo ${kiloScope} default model -> ollama/${modelToApply} at ${d.path}${warnText}`,
        });
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleUpsertMcp = async () => {
    if (!mcpName.trim() || !mcpTarget.trim()) return;
    setBusyModelAction('mcp-add');
    try {
      const res = await fetch('/api/kilo/mcp', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope: mcpScope,
          action: 'upsert',
          name: mcpName.trim(),
          type: mcpType,
          target: mcpTarget.trim(),
          enabled: mcpEnabled,
          allowSidecarForJsonc: allowSidecar,
        }),
      });
      const d = (await res.json()) as { error?: string; path?: string };
      if (!res.ok) setFeedback({ kind: 'err', text: d.error || 'Failed to save MCP server' });
      else {
        setFeedback({ kind: 'ok', text: `Saved MCP server "${mcpName.trim()}" to ${d.path}` });
        setMcpName('');
        setMcpTarget('');
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleRemoveMcp = async (scope: 'project' | 'global', name: string) => {
    setBusyModelAction(`mcp-rm:${name}`);
    try {
      const res = await fetch('/api/kilo/mcp', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope,
          action: 'remove',
          name,
          allowSidecarForJsonc: allowSidecar,
        }),
      });
      const d = (await res.json()) as { error?: string };
      if (!res.ok) setFeedback({ kind: 'err', text: d.error || 'Failed to remove MCP server' });
      else {
        setFeedback({ kind: 'ok', text: `Removed MCP server "${name}"` });
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  const handleSaveRule = async () => {
    if (!ruleName.trim()) return;
    setBusyModelAction('rule-save');
    try {
      const res = await fetch('/api/kilo/rules', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: ruleName.trim(), content: ruleContent }),
      });
      const d = (await res.json()) as { error?: string; path?: string };
      if (!res.ok) setFeedback({ kind: 'err', text: d.error || 'Failed to save rule file' });
      else {
        setFeedback({ kind: 'ok', text: `Saved Kilo rule file to ${d.path}` });
        await onRefreshAll();
      }
    } finally {
      setBusyModelAction(null);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto bg-[var(--kali-bg)] px-6 py-6">
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Top Page Header & Ollama Base URL */}
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--kali-border)] pb-4">
          <div className="space-y-1">
            <h1 className="font-display text-lg font-bold text-[var(--kali-text)]">
              Ollama Runtime & Kilo Code Control
            </h1>
            <p className="text-xs text-[var(--kali-text-muted)]">
              {ollamaStatus?.reachable
                ? `Connected to Ollama ${ollamaStatus.version || ''} · ${ollamaStatus.models.length} installed · ${ollamaStatus.runningModels.length} in memory`
                : ollamaStatus?.error || `Ollama not reachable at ${ollamaBaseUrl}`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={baseUrlDraft}
              onChange={(e) => setBaseUrlDraft(e.target.value)}
              placeholder="http://127.0.0.1:11434"
              className="w-60 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-1.5 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
            />
            <button
              type="button"
              onClick={() => void handleApplyBaseUrl()}
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-1.5 text-xs font-medium text-[var(--kali-text)] hover:bg-[var(--kali-surface-hover)]"
            >
              Apply URL
            </button>
            <button
              type="button"
              onClick={() => void runRefresh()}
              className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium text-white"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {feedback && (
          <div
            className={`flex items-center justify-between rounded-lg border px-4 py-2.5 text-xs ${
              feedback.kind === 'ok'
                ? 'border-[var(--kali-success)]/40 bg-[var(--kali-success)]/10 text-[var(--kali-success)]'
                : 'border-[var(--kali-error)]/40 bg-[var(--kali-error)]/10 text-[var(--kali-error)]'
            }`}
          >
            <span>{feedback.text}</span>
            <button type="button" onClick={() => setFeedback(null)}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Hardware Capabilities Strip */}
        <div className="kali-card-3d grid grid-cols-2 gap-4 rounded-lg border border-[var(--kali-border)] p-4 sm:grid-cols-4">
          <div className="space-y-1">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--kali-text-muted)]">
              Host & CPU
            </div>
            <div className="truncate font-mono text-xs font-semibold text-[var(--kali-text)]">
              {hardware?.os || 'Detecting...'} · {hardware?.cpuCores ?? '—'} cores
            </div>
            <div className="truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
              {hardware?.cpu || '—'}
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--kali-text-muted)]">
              System RAM
            </div>
            <div className="font-mono text-xs font-semibold tabular-nums text-[var(--kali-text)]">
              {formatBytes(hardware?.ramTotalBytes ?? undefined)} total
            </div>
            <div className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
              {formatBytes(hardware?.ramFreeBytes ?? undefined)} free
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--kali-text-muted)]">
              GPU & Acceleration
            </div>
            <div className="truncate font-mono text-xs font-semibold text-[var(--kali-text)]">
              {hardware?.acceleration || 'CPU'}
            </div>
            <div className="truncate font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
              {hardware?.gpuName || 'CPU Fallback'}
              {hardware?.gpuVramBytes ? ` (${formatBytes(hardware.gpuVramBytes)})` : ''}
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--kali-text-muted)]">
              Disk Headroom
            </div>
            <div className="flex items-center gap-1.5 font-mono text-xs font-semibold tabular-nums text-[var(--kali-text)]">
              <HardDrive className="h-3.5 w-3.5 text-[var(--kali-accent-soft)]" />
              <span>{formatBytes(hardware?.diskFreeBytes ?? undefined)} free</span>
            </div>
            <div className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
              {kiloStatus?.cli?.acpSupported ? 'Kilo ACP ready' : 'Ollama tool loop ready'}
            </div>
          </div>
        </div>

        {/* Free & Fast Quick Setup + Role Routing Matrix */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* Free & Fast Coding Agent Quick Connect */}
          <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Zap className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Free & Fast Agent Quick-Setup
                </h2>
              </div>
              <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                {kiloFreeModels.length} free Kilo · {installedNames.length} local Ollama
              </span>
            </div>

            <div className="divide-y divide-[var(--kali-border)] rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)]">
              <div className="flex flex-wrap items-center justify-between gap-2 p-3 text-xs">
                <div className="min-w-0 space-y-0.5">
                  <div className="font-semibold text-[var(--kali-text)]">
                    Zero-Cost Kilo Cloud Runtime
                  </div>
                  <div className="truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
                    {kiloFreeModels[0] || 'kilo/kilo-auto/free'} ·{' '}
                    {kiloStatus?.cli?.installed ? 'Kilo CLI detected' : 'Requires kilo CLI'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onUseModelInChat(kiloFreeModels[0] || 'kilo/kilo-auto/free', 'kilo')}
                  className="kali-btn-primary-3d shrink-0 rounded px-2.5 py-1.5 text-xs font-medium text-white"
                >
                  Use Free Kilo
                </button>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 p-3 text-xs">
                <div className="min-w-0 space-y-0.5">
                  <div className="font-semibold text-[var(--kali-text)]">
                    Best Local Coding Model ({bestLocalCandidate?.id || 'qwen2.5-coder:7b'})
                  </div>
                  <div className="truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
                    {bestLocalCandidate?.installed
                      ? `Installed · ${bestLocalCandidate.diskGb} GB · fit: ${bestLocalCandidate.fitStatus}`
                      : bestLocalCandidate
                      ? `Recommended ${bestLocalCandidate.diskGb} GB · fit: ${bestLocalCandidate.fitStatus}`
                      : 'Local Ollama offline'}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  {bestLocalCandidate && !bestLocalCandidate.installed ? (
                    <button
                      type="button"
                      disabled={pulling}
                      onClick={() => void handlePull(bestLocalCandidate.id)}
                      className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)] disabled:opacity-50"
                    >
                      Pull Model
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        const m = bestLocalCandidate?.id || installedNames[0];
                        if (m) onUseModelInChat(m, 'ollama');
                      }}
                      disabled={!bestLocalCandidate && installedNames.length === 0}
                      className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)] disabled:opacity-50"
                    >
                      Use Local
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={!bestLocalCandidate && installedNames.length === 0}
                    onClick={() =>
                      void handleApplyOllamaToKilo(bestLocalCandidate?.id || installedNames[0])
                    }
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] disabled:opacity-50"
                  >
                    Sync to Kilo
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Role-Based Model Routing Matrix */}
          <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Task Role Model Routing
                </h2>
              </div>
              <span className="text-[11px] text-[var(--kali-text-muted)]">
                Auto-routed in Chat & Enhance
              </span>
            </div>
            <div className="divide-y divide-[var(--kali-border)]">
              {ROLE_DESCRIPTIONS.map((item) => {
                const currentVal = roleModels[item.key] || '';
                return (
                  <div
                    key={item.key}
                    className="flex items-center justify-between gap-3 py-1.5 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-[var(--kali-text)]">{item.label}</div>
                      <div className="truncate text-[11px] text-[var(--kali-text-faint)]">
                        {item.hint}
                      </div>
                    </div>
                    <select
                      value={currentVal}
                      onChange={(e) => onChangeRoleModel(item.key, e.target.value)}
                      className="w-48 shrink-0 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
                    >
                      <option value="">Default chat model</option>
                      {currentVal && !roleChoices.includes(currentVal) && (
                        <option value={currentVal}>{currentVal}</option>
                      )}
                      {roleChoices.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Two-column workspace: Ollama Runtime | Kilo Integration */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* LEFT COLUMN: OLLAMA */}
          <div className="space-y-5">
            {/* Pull Model + Quick Tools */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Download className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                  <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                    Pull Ollama Model
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={() => setCreateOpen((v) => !v)}
                  className="text-xs font-medium text-[var(--kali-accent-soft)] hover:underline"
                >
                  {createOpen ? 'Hide Modelfile Builder' : 'Create Custom Model'}
                </button>
              </div>
              <div className="flex gap-2">
                <input
                  value={pullModelName}
                  onChange={(e) => setPullModelName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void handlePull();
                  }}
                  placeholder="e.g. qwen2.5-coder:7b or deepseek-r1:8b"
                  className="min-w-0 flex-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-3 py-1.5 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
                />
                <button
                  type="button"
                  disabled={pulling || !pullModelName.trim()}
                  onClick={() => void handlePull()}
                  className="kali-btn-primary-3d rounded-md px-3.5 py-1.5 text-xs font-medium text-white disabled:opacity-45"
                >
                  {pulling ? 'Pulling...' : 'Pull'}
                </button>
              </div>
              {pulling && (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                    <span>{pullStatusText}</span>
                    {pullPct !== null && <span>{pullPct}%</span>}
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded bg-[var(--kali-surface-alt)]">
                    <div
                      className="h-full bg-[var(--kali-accent)] transition-all"
                      style={{ width: `${pullPct ?? 25}%` }}
                    />
                  </div>
                </div>
              )}

              {createOpen && (
                <div className="space-y-2.5 border-t border-[var(--kali-border)] pt-3">
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      value={createName}
                      onChange={(e) => setCreateName(e.target.value)}
                      placeholder="New model tag (kali-coder:latest)"
                      className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                    />
                    <input
                      value={createFrom}
                      onChange={(e) => setCreateFrom(e.target.value)}
                      placeholder={`Base (${effectiveModel || 'qwen2.5-coder:7b'})`}
                      className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                    />
                  </div>
                  <textarea
                    rows={2}
                    value={createSystem}
                    onChange={(e) => setCreateSystem(e.target.value)}
                    placeholder="System prompt..."
                    className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-2 text-xs text-[var(--kali-text)]"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-xs text-[var(--kali-text-muted)]">
                      <span>num_ctx:</span>
                      <input
                        type="number"
                        value={createCtx}
                        onChange={(e) => setCreateCtx(Number(e.target.value))}
                        className="w-20 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1 font-mono text-xs text-[var(--kali-text)]"
                      />
                      <span>temp:</span>
                      <input
                        type="number"
                        step={0.1}
                        value={createTemp}
                        onChange={(e) => setCreateTemp(Number(e.target.value))}
                        className="w-16 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1 font-mono text-xs text-[var(--kali-text)]"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={busyModelAction === 'create' || !createName.trim()}
                      onClick={() => void handleCreateCustomModel()}
                      className="kali-btn-primary-3d rounded px-3 py-1.5 text-xs font-medium text-white disabled:opacity-45"
                    >
                      {busyModelAction === 'create' ? 'Creating...' : 'Create Model'}
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Running Models in VRAM */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Loaded in Memory (/api/ps)
                </h2>
              </div>
              {ollamaStatus?.runningModels?.length ? (
                <div className="divide-y divide-[var(--kali-border)]">
                  {ollamaStatus.runningModels.map((rm) => {
                    const name = rm.name || rm.model || 'unknown';
                    return (
                      <div key={name} className="flex items-center justify-between gap-3 py-2 text-xs">
                        <div className="min-w-0">
                          <div className="truncate font-mono font-semibold text-[var(--kali-text)]">
                            {name}
                          </div>
                          <div className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                            {formatBytes(rm.size)} total · {formatBytes(rm.size_vram)} VRAM
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={busyModelAction === `unload:${name}`}
                          onClick={() => void handleUnloadModel(name)}
                          className="flex items-center gap-1 rounded border border-[var(--kali-border)] px-2.5 py-1 text-xs text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                        >
                          <Square className="h-3 w-3" />
                          <span>Unload</span>
                        </button>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-[var(--kali-text-faint)]">
                  No models currently pinned in Ollama memory.
                </p>
              )}
            </div>

            {/* Installed Local Models */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Layers className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                  <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                    Installed Local Models
                  </h2>
                </div>
                <div className="flex items-center gap-2 text-xs text-[var(--kali-text-muted)]">
                  <span>Keep-Alive:</span>
                  <select
                    value={loadKeepAlive}
                    onChange={(e) => setLoadKeepAlive(e.target.value)}
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-0.5 font-mono text-xs text-[var(--kali-text)]"
                  >
                    <option value="5m">5m</option>
                    <option value="10m">10m</option>
                    <option value="30m">30m</option>
                    <option value="1h">1h</option>
                    <option value="-1">-1 (pin)</option>
                  </select>
                </div>
              </div>

              {installedNames.length === 0 ? (
                <p className="text-xs text-[var(--kali-text-faint)]">
                  No local Ollama models detected. Pull a model from the hardware-fit catalog below or point to an active Ollama host.
                </p>
              ) : (
                <div className="divide-y divide-[var(--kali-border)]">
                  {(ollamaStatus?.models ?? []).map((m) => {
                    const name = m.name || m.model || 'unknown';
                    const isSelected = effectiveModel === name;
                    const tv = toolValidations[name];
                    const cap = capabilityReports[name];
                    return (
                      <div key={name} className="py-2.5 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedModel(name)}
                            className="min-w-0 text-left"
                          >
                            <div
                              className={`truncate font-mono text-xs font-semibold ${
                                isSelected ? 'text-[var(--kali-accent-soft)]' : 'text-[var(--kali-text)]'
                              }`}
                            >
                              {name}
                            </div>
                            <div className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                              {formatBytes(m.size)}
                              {m.details?.family ? ` · ${m.details.family}` : ''}
                              {m.details?.parameter_size ? ` · ${m.details.parameter_size}` : ''}
                              {m.details?.quantization_level ? ` · ${m.details.quantization_level}` : ''}
                              {tv
                                ? ` · Tools: ${tv.ok ? `Pass (${tv.latencyMs}ms)` : 'Fail'}`
                                : ''}
                            </div>
                          </button>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => onUseModelInChat(name, 'ollama')}
                              className="kali-btn-primary-3d rounded px-2 py-1 text-[11px] font-medium text-white"
                            >
                              Use in Chat
                            </button>
                            <button
                              type="button"
                              disabled={busyModelAction === `load:${name}`}
                              onClick={() => void handleLoadModel(name)}
                              className="flex items-center gap-1 rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text)] hover:bg-[var(--kali-surface-alt)]"
                            >
                              <Play className="h-3 w-3" />
                              <span>Load</span>
                            </button>
                            <button
                              type="button"
                              disabled={busyModelAction === `validate:${name}`}
                              onClick={() => void handleValidateTools(name)}
                              title="Run live read_file tool-calling benchmark"
                              className="rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                            >
                              {busyModelAction === `validate:${name}` ? 'Testing...' : 'Test Tools'}
                            </button>
                            <button
                              type="button"
                              disabled={busyModelAction === `cap:${name}`}
                              onClick={() => void handleCapabilityProbe(name)}
                              title="Run 5-point live capability matrix (Chat, Stream, JSON, Tool Call, Loop)"
                              className="rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                            >
                              {busyModelAction === `cap:${name}` ? 'Probing...' : '5-Point Probe'}
                            </button>
                            <button
                              type="button"
                              disabled={busyModelAction === `show:${name}`}
                              onClick={() => void handleInspectModel(name)}
                              className="rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                            >
                              Inspect
                            </button>
                            {confirmDeleteModel === name ? (
                              <>
                                <button
                                  type="button"
                                  disabled={busyModelAction === `delete:${name}`}
                                  onClick={() => void handleDeleteModel(name)}
                                  className="rounded bg-[var(--kali-error)] px-2 py-1 text-[11px] font-medium text-white"
                                >
                                  Confirm Delete
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteModel(null)}
                                  className="rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)]"
                                >
                                  Cancel
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteModel(name)}
                                title="Delete model"
                                className="rounded border border-[var(--kali-border)] p-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-error)]"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                        </div>

                        {cap && (
                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-[10px] tabular-nums text-[var(--kali-text-muted)]">
                            {[
                              { key: 'Chat', ok: cap.basicChat },
                              { key: 'Stream', ok: cap.streaming },
                              { key: 'JSON', ok: cap.structuredOutput },
                              { key: 'Tool Call', ok: cap.toolCalling },
                              { key: 'Tool Loop', ok: cap.toolContinuation },
                            ].map((p) => (
                              <span
                                key={p.key}
                                className={
                                  p.ok
                                    ? 'text-[var(--kali-success)]'
                                    : 'text-[var(--kali-error)]'
                                }
                              >
                                {p.key}: {p.ok ? 'Pass' : 'Fail'}
                              </span>
                            ))}
                            <span>· {cap.latencyMs}ms</span>
                            {cap.contextLength ? (
                              <span>· {(cap.contextLength / 1024).toFixed(0)}k ctx</span>
                            ) : null}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Selected Model Utilities: Copy/Alias + Embed Test */}
              {effectiveModel && (
                <div className="flex flex-wrap items-center gap-2 border-t border-[var(--kali-border)] pt-3">
                  <button
                    type="button"
                    onClick={() => setCopyOpen((v) => !v)}
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                  >
                    Copy / Alias ({effectiveModel})
                  </button>
                  <button
                    type="button"
                    onClick={() => setEmbedOpen((v) => !v)}
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                  >
                    Test Embeddings
                  </button>
                </div>
              )}

              {copyOpen && effectiveModel && (
                <div className="flex gap-2 pt-1">
                  <input
                    value={copyDest}
                    onChange={(e) => setCopyDest(e.target.value)}
                    placeholder={`New alias for ${effectiveModel}`}
                    className="min-w-0 flex-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 font-mono text-xs text-[var(--kali-text)]"
                  />
                  <button
                    type="button"
                    onClick={() => void handleCopyAlias()}
                    className="rounded bg-[var(--kali-accent)] px-3 py-1 text-xs font-medium text-white"
                  >
                    Copy
                  </button>
                </div>
              )}

              {embedOpen && effectiveModel && (
                <div className="space-y-2 border-t border-[var(--kali-border)] pt-2">
                  <div className="flex gap-2">
                    <input
                      value={embedInput}
                      onChange={(e) => setEmbedInput(e.target.value)}
                      className="min-w-0 flex-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs text-[var(--kali-text)]"
                    />
                    <button
                      type="button"
                      onClick={() => void handleEmbedTest()}
                      className="rounded bg-[var(--kali-accent)] px-3 py-1 text-xs font-medium text-white"
                    >
                      Run Embed
                    </button>
                  </div>
                  {embedResult && (
                    <div className="font-mono text-[11px] text-[var(--kali-text-muted)]">
                      {embedResult}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Inspect Model Drawer */}
            {inspectData && (
              <div className="rounded-lg border border-[var(--kali-border)] bg-[var(--kali-surface)] p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-semibold text-[var(--kali-text)]">
                    Model Inspection · {inspectData.model}
                  </span>
                  <button
                    type="button"
                    onClick={() => setInspectData(null)}
                    className="text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <pre className="kali-well-3d max-h-64 overflow-auto rounded border border-[var(--kali-border)] bg-[var(--kali-editor-bg)] p-3 font-mono text-[11px] text-[var(--kali-text-muted)]">
                  {JSON.stringify(inspectData.json, null, 2)}
                </pre>
              </div>
            )}
          </div>

          {/* RIGHT COLUMN: KILO CODE INTEGRATION */}
          <div className="space-y-5">
            {/* Kilo CLI & Provider Sync */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Wrench className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                  <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                    Kilo CLI & Ollama Config Sync
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-[var(--kali-text-muted)]">
                  {kiloStatus?.cli?.installed
                    ? `CLI ${kiloStatus.cli.version || ''} · ${kiloStatus.cli.authStatus}`
                    : 'CLI not installed'}
                </span>
              </div>

              <div className="space-y-1 font-mono text-[11px] text-[var(--kali-text-muted)]">
                <div>Active config: {kiloStatus?.configPath || 'Not configured yet'}</div>
                <div>Default model: {kiloStatus?.defaultModel || 'None'}</div>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <label className="space-y-1">
                  <span className="block text-[11px] text-[var(--kali-text-muted)]">Target Scope</span>
                  <select
                    value={kiloScope}
                    onChange={(e) => setKiloScope(e.target.value as 'project' | 'global')}
                    className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 text-xs text-[var(--kali-text)]"
                  >
                    <option value="project">Project (.kilocode/kilo.json)</option>
                    <option value="global">Global (~/.config/kilo/kilo.json)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="block text-[11px] text-[var(--kali-text-muted)]">Ollama Model</span>
                  <input
                    value={kiloModelDraft}
                    onChange={(e) => setKiloModelDraft(e.target.value)}
                    placeholder={effectiveModel || 'qwen2.5-coder:7b'}
                    className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                  />
                </label>
                <label className="space-y-1">
                  <span className="block text-[11px] text-[var(--kali-text-muted)]">Context Limit</span>
                  <input
                    type="number"
                    value={kiloContext}
                    onChange={(e) => setKiloContext(Number(e.target.value))}
                    className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                  />
                </label>
                <label className="space-y-1">
                  <span className="block text-[11px] text-[var(--kali-text-muted)]">Output Limit</span>
                  <input
                    type="number"
                    value={kiloOutput}
                    onChange={(e) => setKiloOutput(Number(e.target.value))}
                    className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                  />
                </label>
              </div>

              {(targetIsJsonc || mcpTargetIsJsonc) && (
                <label className="flex items-center gap-2 text-xs text-[var(--kali-warning)]">
                  <input
                    type="checkbox"
                    checked={allowSidecar}
                    onChange={(e) => setAllowSidecar(e.target.checked)}
                    className="accent-[var(--kali-accent)]"
                  />
                  <span>Target config is JSONC — allow creating safe `.json` sidecar</span>
                </label>
              )}

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busyModelAction === 'kilo-apply'}
                  onClick={() => void handleApplyOllamaToKilo()}
                  className="kali-btn-primary-3d rounded-md px-3 py-1.5 text-xs font-medium text-white"
                >
                  {busyModelAction === 'kilo-apply' ? 'Applying...' : 'Apply Ollama Model to Kilo'}
                </button>
                {kiloStatus?.defaultModel && (
                  <button
                    type="button"
                    onClick={() => onUseModelInChat(kiloStatus.defaultModel!, 'kilo')}
                    className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-3 py-1.5 text-xs font-medium text-[var(--kali-text)]"
                  >
                    Use Default in Kilo Chat
                  </button>
                )}
              </div>
            </div>

            {/* MCP Servers Manager */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex items-center gap-2">
                <Server className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Kilo MCP Servers
                </h2>
              </div>

              {kiloStatus?.mcpServers?.length ? (
                <div className="divide-y divide-[var(--kali-border)]">
                  {kiloStatus.mcpServers.map((srv) => (
                    <div
                      key={`${srv.scope}:${srv.name}`}
                      className="flex items-center justify-between gap-2 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-[var(--kali-text)]">
                          {srv.name}{' '}
                          <span className="font-normal text-[var(--kali-text-muted)]">
                            · {srv.scope} · {srv.type} · {srv.enabled ? 'enabled' : 'disabled'}
                          </span>
                        </div>
                        <div className="truncate font-mono text-[11px] text-[var(--kali-text-faint)]">
                          {srv.target}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleRemoveMcp(srv.scope, srv.name)}
                        className="rounded border border-[var(--kali-border)] p-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-error)]"
                        title="Remove MCP server"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[var(--kali-text-faint)]">
                  No MCP servers configured in project or global Kilo config.
                </p>
              )}

              <div className="space-y-2 border-t border-[var(--kali-border)] pt-3">
                <div className="grid grid-cols-3 gap-2">
                  <input
                    value={mcpName}
                    onChange={(e) => setMcpName(e.target.value)}
                    placeholder="Server name"
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 text-xs text-[var(--kali-text)]"
                  />
                  <select
                    value={mcpScope}
                    onChange={(e) => setMcpScope(e.target.value as 'project' | 'global')}
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1.5 text-xs text-[var(--kali-text)]"
                  >
                    <option value="project">Project</option>
                    <option value="global">Global</option>
                  </select>
                  <select
                    value={mcpType}
                    onChange={(e) => setMcpType(e.target.value as 'local' | 'remote')}
                    className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2 py-1.5 text-xs text-[var(--kali-text)]"
                  >
                    <option value="local">Local Command</option>
                    <option value="remote">Remote URL</option>
                  </select>
                </div>
                <div className="flex gap-2">
                  <input
                    value={mcpTarget}
                    onChange={(e) => setMcpTarget(e.target.value)}
                    placeholder={
                      mcpType === 'local'
                        ? 'npx -y @modelcontextprotocol/server-filesystem .'
                        : 'https://mcp.example.com/sse'
                    }
                    className="min-w-0 flex-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                  />
                  <button
                    type="button"
                    disabled={!mcpName.trim() || !mcpTarget.trim()}
                    onClick={() => void handleUpsertMcp()}
                    className="kali-btn-primary-3d flex items-center gap-1 rounded px-3 py-1.5 text-xs font-medium text-white disabled:opacity-45"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Save MCP</span>
                  </button>
                </div>
                <label className="flex items-center gap-2 text-xs text-[var(--kali-text-muted)]">
                  <input
                    type="checkbox"
                    checked={mcpEnabled}
                    onChange={(e) => setMcpEnabled(e.target.checked)}
                    className="accent-[var(--kali-accent)]"
                  />
                  <span>Enabled by default</span>
                </label>
              </div>
            </div>

            {/* Kilo Rules Manager */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Kilo Rules & AGENTS.md
                </h2>
              </div>

              {kiloStatus?.rules?.length ? (
                <div className="space-y-1">
                  {kiloStatus.rules.map((r) => (
                    <button
                      key={r.path}
                      type="button"
                      onClick={() => {
                        setRuleName(r.name);
                        setRuleContent(r.content);
                      }}
                      className="flex w-full items-center justify-between rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-3 py-1.5 text-left text-xs hover:border-[var(--kali-border-strong)]"
                    >
                      <span className="truncate font-mono text-[var(--kali-text)]">{r.relPath}</span>
                      <span className="ml-2 shrink-0 text-[11px] text-[var(--kali-text-muted)]">
                        {r.scope}
                      </span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[var(--kali-text-faint)]">
                  No rule files found yet. Create `.kilorules`, `AGENTS.md`, or `.kilocode/rules/*.md` below.
                </p>
              )}

              <div className="space-y-2 border-t border-[var(--kali-border)] pt-3">
                <div className="flex gap-2">
                  <input
                    value={ruleName}
                    onChange={(e) => setRuleName(e.target.value)}
                    placeholder=".kilorules, AGENTS.md, or style.md"
                    className="min-w-0 flex-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1.5 font-mono text-xs text-[var(--kali-text)]"
                  />
                  <button
                    type="button"
                    disabled={busyModelAction === 'rule-save' || !ruleName.trim()}
                    onClick={() => void handleSaveRule()}
                    className="kali-btn-primary-3d rounded px-3 py-1.5 text-xs font-medium text-white disabled:opacity-45"
                  >
                    {busyModelAction === 'rule-save' ? 'Saving...' : 'Save Rule'}
                  </button>
                </div>
                <textarea
                  rows={4}
                  value={ruleContent}
                  onChange={(e) => setRuleContent(e.target.value)}
                  placeholder="Write workspace coding conventions and agent guardrails..."
                  className="w-full rounded border border-[var(--kali-border)] bg-[var(--kali-editor-bg)] p-2.5 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
                />
              </div>
            </div>

            {/* Discovered Kilo Skills */}
            <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                  <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                    Kilo Agent Skills
                  </h2>
                </div>
                <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                  {kiloStatus?.skills?.length ?? 0} discovered
                </span>
              </div>
              {kiloStatus?.skills && kiloStatus.skills.length > 0 ? (
                <div className="divide-y divide-[var(--kali-border)]">
                  {kiloStatus.skills.map((sk) => (
                    <div key={sk.path} className="py-2 text-xs space-y-0.5">
                      <div className="flex items-center justify-between gap-2 font-mono">
                        <span className="font-semibold text-[var(--kali-text)]">{sk.name}</span>
                        <span className="text-[11px] text-[var(--kali-text-faint)]">{sk.scope}</span>
                      </div>
                      {sk.description && (
                        <div className="text-[11px] text-[var(--kali-text-muted)]">{sk.description}</div>
                      )}
                      <div className="truncate font-mono text-[10px] text-[var(--kali-text-faint)]">
                        {sk.relPath}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[var(--kali-text-faint)]">
                  Place SKILL.md folders in `.kilocode/skills/`, `.agents/skills/`, or `~/.config/kilo/skills/`.
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Curated Free Coding Model Catalog (Hardware Fit) */}
        <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                Curated Free Coding & Reasoning Catalog (Hardware-Fit)
              </h2>
              <p className="text-xs text-[var(--kali-text-muted)]">
                Scored against detected RAM, GPU VRAM, and disk headroom for optimal speed & tool reliability.
              </p>
            </div>
            <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
              {catalog.length} profiles
            </span>
          </div>

          <div className="divide-y divide-[var(--kali-border)] overflow-x-auto">
            {catalog.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-xs"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-semibold text-[var(--kali-text)]">
                      {item.id}
                    </span>
                    <span className="text-[var(--kali-text-muted)]">· {item.label}</span>
                    <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-faint)]">
                      · {item.diskGb} GB · {item.ramGbMin} GB RAM · {(item.contextLength / 1024).toFixed(0)}k ctx
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--kali-text-muted)]">
                    <span className="flex items-center gap-1">
                      {item.fitStatus === 'compatible' ? (
                        <CheckCircle2 className="h-3 w-3 text-[var(--kali-success)]" />
                      ) : (
                        <ShieldAlert className="h-3 w-3 text-[var(--kali-warning)]" />
                      )}
                      <span
                        className={
                          item.fitStatus === 'compatible'
                            ? 'text-[var(--kali-success)]'
                            : 'text-[var(--kali-warning)]'
                        }
                      >
                        {item.fitStatus === 'compatible' ? 'Compatible' : item.fitStatus === 'too_heavy' ? 'Heavy for host' : 'Unknown fit'}
                      </span>
                    </span>
                    <span>· Tools: {item.toolCalling}</span>
                    <span>· {item.notes}</span>
                    {item.fitReasons.length > 0 && (
                      <span className="text-[var(--kali-warning)]">
                        · {item.fitReasons[0]}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1.5">
                  {item.installed ? (
                    <button
                      type="button"
                      onClick={() => onUseModelInChat(item.id, 'ollama')}
                      className="kali-btn-primary-3d rounded px-2.5 py-1 text-[11px] font-medium text-white"
                    >
                      Use in Chat
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={pulling}
                      onClick={() => void handlePull(item.id)}
                      className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-[11px] font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)] disabled:opacity-50"
                    >
                      Pull ({item.diskGb} GB)
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Agent Tool Registry & Security Audit Log */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Workspace Tool Registry
                </h2>
              </div>
              <span className="font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                {toolRegistry.length} tools
              </span>
            </div>
            {toolRegistry.length > 0 ? (
              <div className="divide-y divide-[var(--kali-border)]">
                {toolRegistry.map((t) => (
                  <div key={t.name} className="py-2 text-xs space-y-0.5">
                    <div className="flex items-center justify-between gap-2 font-mono">
                      <span className="font-semibold text-[var(--kali-text)]">{t.name}</span>
                      <span
                        className={
                          t.scope === 'read'
                            ? 'text-[11px] text-[var(--kali-success)]'
                            : 'text-[11px] text-[var(--kali-warning)]'
                        }
                      >
                        {t.scope}
                      </span>
                    </div>
                    <div className="text-[11px] text-[var(--kali-text-muted)]">{t.description}</div>
                    {t.requiredArgs.length > 0 && (
                      <div className="font-mono text-[10px] text-[var(--kali-text-faint)]">
                        Args: {t.requiredArgs.join(', ')}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-[var(--kali-text-faint)]">Tool registry metadata loading...</p>
            )}
          </div>

          <div className="kali-card-3d rounded-lg border border-[var(--kali-border)] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-[var(--kali-accent-soft)]" />
                <h2 className="font-display text-sm font-semibold text-[var(--kali-text)]">
                  Security & Execution Audit Log
                </h2>
              </div>
              {onRefreshGovernance && (
                <button
                  type="button"
                  onClick={() => void onRefreshGovernance()}
                  className="flex items-center gap-1 rounded border border-[var(--kali-border)] px-2 py-0.5 text-[11px] text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                >
                  <RefreshCw className="h-3 w-3" />
                  <span>Refresh</span>
                </button>
              )}
            </div>
            {auditLogs.length > 0 ? (
              <div className="max-h-72 divide-y divide-[var(--kali-border)] overflow-y-auto">
                {auditLogs.slice(0, 40).map((entry) => (
                  <div key={entry.id} className="py-2 text-xs space-y-0.5">
                    <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                      <span className="truncate font-semibold text-[var(--kali-text)]">
                        {entry.action} · {entry.target}
                      </span>
                      <span
                        className={
                          entry.ok
                            ? 'shrink-0 text-[var(--kali-success)]'
                            : 'shrink-0 text-[var(--kali-error)]'
                        }
                      >
                        {entry.ok ? 'ok' : 'blocked/fail'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-2 font-mono text-[10px] text-[var(--kali-text-faint)]">
                      <span className="truncate">{entry.detail || '-'}</span>
                      <span className="shrink-0 tabular-nums">{entry.timestamp.slice(11, 19)}</span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-[var(--kali-text-faint)]">
                No workspace file mutations, command checks, or capability probes logged yet.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
