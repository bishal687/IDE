import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Archive,
  Check,
  Download,
  GitBranch,
  GitFork,
  Lock,
  MessageSquarePlus,
  Pencil,
  Pin,
  Trash2,
  Upload,
} from 'lucide-react';
import { ChatAgentPane } from './components/ChatAgentPane';
import { CodeEditorPane } from './components/CodeEditorPane';
import { CommandPalette, type PaletteCommand } from './components/CommandPalette';
import { ContextInspectorPane } from './components/ContextInspectorPane';
import { ModelsAndKiloView } from './components/ModelsAndKiloView';
import { SidebarExplorer } from './components/SidebarExplorer';
import { TopBar } from './components/TopBar';
import type {
  AgentMode,
  AgentRole,
  AuditLogEntry,
  CatalogModelProfile,
  ChatBackend,
  ChatMessage,
  ChatSession,
  ContextAttachment,
  DiagnosticItem,
  GitStatusState,
  HardwareSnapshot,
  KiloStatus,
  ModelCapabilityReport,
  ModelRoleKey,
  OllamaStatus,
  OpenTab,
  PermissionMode,
  PrivacyMode,
  RoleModelsMap,
  ThemeMode,
  ToolRegistryEntry,
  ToolValidationRecord,
  TreeEntry,
  WorkspaceContextSummary,
  WorkspaceView,
} from './types/ide';

const WorkspaceArchitecture3D = lazy(() =>
  import('./components/WorkspaceArchitecture3D').then((m) => ({
    default: m.WorkspaceArchitecture3D,
  }))
);

const STORAGE_SESSIONS_KEY = 'kali_ide_sessions_v1';
const STORAGE_THEME_KEY = 'kali_ide_theme';
const STORAGE_PRIVACY_KEY = 'kali_ide_privacy_mode';
const STORAGE_OLLAMA_URL_KEY = 'kali_ide_ollama_url';
const STORAGE_ROLE_MODELS_KEY = 'kali_ide_role_models_v1';
const STORAGE_TOOL_VALIDATIONS_KEY = 'kali_ide_tool_validations_v1';
const STORAGE_CAPABILITY_REPORTS_KEY = 'kali_ide_capability_reports_v1';

function createEmptySession(
  model = 'qwen2.5-coder:7b',
  backend: ChatBackend = 'hybrid'
): ChatSession {
  return {
    id: `sess-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    title: 'New Agent Session',
    updatedAt: new Date().toISOString(),
    mode: 'code',
    role: 'code',
    model,
    backend,
    messages: [],
  };
}

function summarizeTree(nodes: TreeEntry[], limit = 60): string {
  const lines: string[] = [];
  const walk = (items: TreeEntry[]) => {
    for (const n of items) {
      if (lines.length >= limit) return;
      lines.push(n.type === 'dir' ? `${n.path}/` : n.path);
      if (n.children) walk(n.children);
    }
  };
  walk(nodes);
  return lines.join('\n');
}

export default function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_THEME_KEY);
      if (saved === 'light' || saved === 'system') return saved;
      return 'dark';
    } catch {
      return 'dark';
    }
  });

  const [systemPrefersDark, setSystemPrefersDark] = useState<boolean>(() =>
    typeof window !== 'undefined' && window.matchMedia
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : true
  );

  const resolvedTheme: 'dark' | 'light' =
    theme === 'system' ? (systemPrefersDark ? 'dark' : 'light') : theme;

  const [privacyMode, setPrivacyMode] = useState<PrivacyMode>(() => {
    try {
      return localStorage.getItem(STORAGE_PRIVACY_KEY) === 'local_only' ? 'local_only' : 'standard';
    } catch {
      return 'standard';
    }
  });

  const [ollamaBaseUrl, setOllamaBaseUrl] = useState<string>(() => {
    try {
      return localStorage.getItem(STORAGE_OLLAMA_URL_KEY) || 'http://127.0.0.1:11434';
    } catch {
      return 'http://127.0.0.1:11434';
    }
  });

  const [activeView, setActiveView] = useState<WorkspaceView>('agent');
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1280 : true
  );

  const [workspaceRootName, setWorkspaceRootName] = useState('IDE');
  const [tree, setTree] = useState<TreeEntry[]>([]);
  const [gitStatus, setGitStatus] = useState<GitStatusState>({
    isRepo: false,
    branch: null,
    entries: [],
  });
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatus | null>(null);
  const [kiloStatus, setKiloStatus] = useState<KiloStatus | null>(null);
  const [hardware, setHardware] = useState<HardwareSnapshot | null>(null);
  const [catalog, setCatalog] = useState<CatalogModelProfile[]>([]);
  const [workspaceContext, setWorkspaceContext] = useState<WorkspaceContextSummary | null>(null);
  const [toolRegistry, setToolRegistry] = useState<ToolRegistryEntry[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);

  const [latestDiagnostics, setLatestDiagnostics] = useState<DiagnosticItem[]>([]);
  const [jumpTarget, setJumpTarget] = useState<{ path: string; line: number; token: number } | null>(
    null
  );

  const [roleModels, setRoleModels] = useState<RoleModelsMap>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_ROLE_MODELS_KEY);
      return raw ? (JSON.parse(raw) as RoleModelsMap) : {};
    } catch {
      return {};
    }
  });
  const [toolValidations, setToolValidations] = useState<Record<string, ToolValidationRecord>>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_TOOL_VALIDATIONS_KEY);
      return raw ? (JSON.parse(raw) as Record<string, ToolValidationRecord>) : {};
    } catch {
      return {};
    }
  });
  const [capabilityReports, setCapabilityReports] = useState<Record<string, ModelCapabilityReport>>(
    () => {
      try {
        const raw = localStorage.getItem(STORAGE_CAPABILITY_REPORTS_KEY);
        return raw ? (JSON.parse(raw) as Record<string, ModelCapabilityReport>) : {};
      } catch {
        return {};
      }
    }
  );

  const [attachments, setAttachments] = useState<ContextAttachment[]>([]);

  const [tabs, setTabs] = useState<OpenTab[]>([]);
  const [activeTabPath, setActiveTabPath] = useState<string | null>(null);
  const [diffView, setDiffView] = useState<{ title: string; content: string } | null>(null);

  const [permissionMode, setPermissionMode] = useState<PermissionMode>('supervised');
  const [sessions, setSessions] = useState<ChatSession[]>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_SESSIONS_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as ChatSession[];
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      }
    } catch {
      // fallback
    }
    return [createEmptySession()];
  });
  const [activeSessionId, setActiveSessionId] = useState<string>(() => sessions[0]?.id || '');
  const [queuedPrompt, setQueuedPrompt] = useState<{
    id: string;
    text: string;
    role?: AgentRole;
    attachment?: ContextAttachment;
  } | null>(null);

  // Sessions view management state
  const [sessionSearch, setSessionSearch] = useState('');
  const [sessionFilter, setSessionFilter] = useState<'all' | 'pinned' | 'archived'>('all');
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingSessionTitle, setEditingSessionTitle] = useState('');
  const [confirmDeleteSessionId, setConfirmDeleteSessionId] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? sessions[0],
    [sessions, activeSessionId]
  );

  useEffect(() => {
    if (!window.matchMedia) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = (e: MediaQueryListEvent) => setSystemPrefersDark(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', resolvedTheme === 'dark');
    try {
      localStorage.setItem(STORAGE_THEME_KEY, theme);
    } catch {
      // ignore
    }
  }, [theme, resolvedTheme]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_PRIVACY_KEY, privacyMode);
    } catch {
      // ignore
    }
  }, [privacyMode]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_OLLAMA_URL_KEY, ollamaBaseUrl);
    } catch {
      // ignore
    }
  }, [ollamaBaseUrl]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_SESSIONS_KEY, JSON.stringify(sessions.slice(0, 40)));
    } catch {
      // ignore
    }
  }, [sessions]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_ROLE_MODELS_KEY, JSON.stringify(roleModels));
    } catch {
      // ignore
    }
  }, [roleModels]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_TOOL_VALIDATIONS_KEY, JSON.stringify(toolValidations));
    } catch {
      // ignore
    }
  }, [toolValidations]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_CAPABILITY_REPORTS_KEY, JSON.stringify(capabilityReports));
    } catch {
      // ignore
    }
  }, [capabilityReports]);

  const cycleTheme = useCallback(() => {
    setTheme((t) => (t === 'dark' ? 'light' : t === 'light' ? 'system' : 'dark'));
  }, []);

  const togglePrivacyMode = useCallback(() => {
    setPrivacyMode((p) => (p === 'local_only' ? 'standard' : 'local_only'));
  }, []);

  const fetchTree = useCallback(async () => {
    const res = await fetch('/api/workspace/tree');
    if (res.ok) {
      const data = (await res.json()) as { rootName?: string; tree?: TreeEntry[] };
      if (data.rootName) setWorkspaceRootName(data.rootName);
      if (Array.isArray(data.tree)) setTree(data.tree);
    }
  }, []);

  const fetchWorkspaceContext = useCallback(async () => {
    const res = await fetch('/api/workspace/context');
    if (res.ok) {
      setWorkspaceContext((await res.json()) as WorkspaceContextSummary);
    }
  }, []);

  const fetchGit = useCallback(async () => {
    const res = await fetch('/api/git/status');
    if (res.ok) {
      const data = (await res.json()) as GitStatusState;
      setGitStatus(data);
    }
  }, []);

  const fetchGovernance = useCallback(async () => {
    const [toolsRes, logsRes] = await Promise.all([
      fetch('/api/tools/registry'),
      fetch('/api/audit/logs'),
    ]);
    if (toolsRes.ok) {
      const data = (await toolsRes.json()) as { tools?: ToolRegistryEntry[] };
      if (Array.isArray(data.tools)) setToolRegistry(data.tools);
    }
    if (logsRes.ok) {
      const data = (await logsRes.json()) as { logs?: AuditLogEntry[] };
      if (Array.isArray(data.logs)) setAuditLogs(data.logs);
    }
  }, []);

  const fetchOllamaAndKilo = useCallback(async () => {
    const [oRes, kRes, cRes] = await Promise.all([
      fetch(`/api/ollama/status?baseUrl=${encodeURIComponent(ollamaBaseUrl)}`),
      fetch('/api/kilo/status'),
      fetch(`/api/ollama/catalog?baseUrl=${encodeURIComponent(ollamaBaseUrl)}`),
    ]);
    let ollamaReachable = false;
    if (oRes.ok) {
      const oData = (await oRes.json()) as OllamaStatus;
      setOllamaStatus(oData);
      ollamaReachable = Boolean(oData.reachable && oData.models.length > 0);
      if (oData.models.length > 0 && activeSession && activeSession.messages.length === 0) {
        const firstModel = oData.models[0].name || oData.models[0].model;
        if (firstModel && activeSession.model === 'qwen2.5-coder:7b') {
          setSessions((prev) =>
            prev.map((s) => (s.id === activeSession.id ? { ...s, model: firstModel } : s))
          );
        }
      }
    }
    if (kRes.ok) {
      const kData = (await kRes.json()) as KiloStatus;
      setKiloStatus(kData);
      if (
        !ollamaReachable &&
        privacyMode !== 'local_only' &&
        kData.cli?.installed &&
        (kData.cli.freeModels?.length ?? 0) > 0 &&
        activeSession &&
        activeSession.messages.length === 0 &&
        activeSession.model === 'qwen2.5-coder:7b'
      ) {
        const freeModel = kData.cli!.freeModels![0];
        setSessions((prev) =>
          prev.map((s) =>
            s.id === activeSession.id ? { ...s, backend: 'kilo', model: freeModel } : s
          )
        );
      }
    }
    if (cRes.ok) {
      const cData = (await cRes.json()) as {
        hardware?: HardwareSnapshot;
        catalog?: CatalogModelProfile[];
      };
      if (cData.hardware) setHardware(cData.hardware);
      if (Array.isArray(cData.catalog)) setCatalog(cData.catalog);
    }
  }, [ollamaBaseUrl, activeSession, privacyMode]);

  const refreshAll = useCallback(async () => {
    await Promise.all([
      fetchTree(),
      fetchGit(),
      fetchOllamaAndKilo(),
      fetchWorkspaceContext(),
      fetchGovernance(),
    ]);
  }, [fetchTree, fetchGit, fetchOllamaAndKilo, fetchWorkspaceContext, fetchGovernance]);

  const openFile = useCallback(
    async (relPath: string) => {
      setDiffView(null);
      const existing = tabs.find((t) => t.path === relPath);
      if (existing) {
        setActiveTabPath(relPath);
        if (activeView === 'models' || activeView === 'history') setActiveView('agent');
        return;
      }
      const res = await fetch(`/api/workspace/file?path=${encodeURIComponent(relPath)}`);
      if (!res.ok) return;
      const data = (await res.json()) as { path: string; content: string };
      const name = data.path.split('/').pop() || data.path;
      setTabs((prev) => [
        ...prev,
        { path: data.path, name, content: data.content, savedContent: data.content },
      ]);
      setActiveTabPath(data.path);
      if (activeView === 'models' || activeView === 'history' || activeView === 'spatial') {
        setActiveView('agent');
      }
    },
    [tabs, activeView]
  );

  useEffect(() => {
    void refreshAll();
    void openFile('README.md');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && (e.key.toLowerCase() === 'k' || e.key.toLowerCase() === 'p')) {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleCreateEntry = async (relPath: string, type: 'file' | 'dir' = 'file') => {
    const res = await fetch('/api/workspace/file/create', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: relPath, type }),
    });
    if (res.ok) {
      await Promise.all([fetchTree(), fetchWorkspaceContext(), fetchGovernance()]);
      if (type === 'file') await openFile(relPath);
    }
  };

  const handleRenameEntry = async (fromPath: string, toPath: string) => {
    const res = await fetch('/api/workspace/file/rename', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ from: fromPath, to: toPath }),
    });
    if (res.ok) {
      const nextName = toPath.split('/').pop() || toPath;
      setTabs((prev) =>
        prev.map((t) => (t.path === fromPath ? { ...t, path: toPath, name: nextName } : t))
      );
      if (activeTabPath === fromPath) setActiveTabPath(toPath);
      await Promise.all([fetchTree(), fetchGit(), fetchGovernance()]);
    }
  };

  const handleDeleteEntry = async (relPath: string) => {
    const res = await fetch(`/api/workspace/file?path=${encodeURIComponent(relPath)}`, {
      method: 'DELETE',
    });
    if (res.ok) {
      setTabs((prev) => {
        const next = prev.filter((t) => t.path !== relPath && !t.path.startsWith(`${relPath}/`));
        if (activeTabPath && (activeTabPath === relPath || activeTabPath.startsWith(`${relPath}/`))) {
          setActiveTabPath(next[0]?.path || null);
        }
        return next;
      });
      await Promise.all([fetchTree(), fetchGit(), fetchWorkspaceContext(), fetchGovernance()]);
    }
  };

  const handleSaveTab = async (relPath: string) => {
    const tab = tabs.find((t) => t.path === relPath);
    if (!tab) return;
    const res = await fetch('/api/workspace/file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: tab.path, content: tab.content }),
    });
    if (res.ok) {
      setTabs((prev) =>
        prev.map((t) => (t.path === relPath ? { ...t, savedContent: t.content } : t))
      );
      await Promise.all([fetchGit(), fetchGovernance()]);
    }
  };

  const handleOpenDiff = async (relPath?: string) => {
    const url = relPath ? `/api/git/diff?path=${encodeURIComponent(relPath)}` : '/api/git/diff';
    const res = await fetch(url);
    if (res.ok) {
      const data = (await res.json()) as { diff?: string };
      setDiffView({
        title: relPath || workspaceRootName,
        content: data.diff || '',
      });
      if (activeView === 'models' || activeView === 'history' || activeView === 'spatial') {
        setActiveView('editor');
      }
    }
  };

  const handleWorkspaceMutated = async (paths?: string[]) => {
    await Promise.all([fetchTree(), fetchGit(), fetchGovernance()]);
    if (paths && paths.length > 0) {
      for (const p of paths) {
        const res = await fetch(`/api/workspace/file?path=${encodeURIComponent(p)}`);
        if (res.ok) {
          const data = (await res.json()) as { path: string; content: string };
          setTabs((prev) => {
            const exists = prev.some((t) => t.path === data.path);
            if (!exists) {
              return [
                ...prev,
                {
                  path: data.path,
                  name: data.path.split('/').pop() || data.path,
                  content: data.content,
                  savedContent: data.content,
                },
              ];
            }
            return prev.map((t) =>
              t.path === data.path
                ? { ...t, content: data.content, savedContent: data.content }
                : t
            );
          });
        }
      }
    }
  };

  const updateActiveSession = useCallback(
    (updater: (s: ChatSession) => ChatSession) => {
      if (!activeSession) return;
      setSessions((prev) =>
        prev.map((s) => (s.id === activeSession.id ? updater(s) : s))
      );
    },
    [activeSession]
  );

  const handleUpdateMessages = useCallback(
    (updater: (prev: ChatMessage[]) => ChatMessage[]) => {
      updateActiveSession((s) => {
        const nextMsgs = updater(s.messages);
        const firstUser = nextMsgs.find((m) => m.role === 'user');
        const nextTitle = firstUser
          ? firstUser.content.split('\n')[0].slice(0, 48)
          : s.title;
        return {
          ...s,
          title: nextTitle || 'Agent Session',
          updatedAt: new Date().toISOString(),
          messages: nextMsgs,
        };
      });
    },
    [updateActiveSession]
  );

  const handleNewSession = () => {
    const next = createEmptySession(activeSession?.model, activeSession?.backend);
    setSessions((prev) => [next, ...prev]);
    setActiveSessionId(next.id);
    setActiveView('agent');
  };

  const handleForkSession = () => {
    if (!activeSession) return;
    const forked: ChatSession = {
      ...activeSession,
      id: `sess-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      title: `${activeSession.title} (Fork)`,
      updatedAt: new Date().toISOString(),
      pinned: false,
      archived: false,
    };
    setSessions((prev) => [forked, ...prev]);
    setActiveSessionId(forked.id);
  };

  const handleBranchFromMessage = (msgIndex: number) => {
    if (!activeSession) return;
    const sliced = activeSession.messages.slice(0, msgIndex + 1);
    const branched: ChatSession = {
      ...activeSession,
      id: `sess-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      title: `${activeSession.title} (Branch @${msgIndex + 1})`,
      updatedAt: new Date().toISOString(),
      pinned: false,
      archived: false,
      messages: sliced,
    };
    setSessions((prev) => [branched, ...prev]);
    setActiveSessionId(branched.id);
  };

  const activeTab = useMemo(
    () => tabs.find((t) => t.path === activeTabPath) ?? null,
    [tabs, activeTabPath]
  );

  const workspaceSummary = useMemo(() => summarizeTree(tree), [tree]);

  const upsertAttachment = useCallback((att: ContextAttachment) => {
    setAttachments((prev) => [...prev.filter((a) => a.id !== att.id), att]);
  }, []);

  const handleAttachFile = useCallback(
    async (relPath: string) => {
      const openExisting = tabs.find((t) => t.path === relPath);
      if (openExisting) {
        upsertAttachment({
          id: `ctx-file-${openExisting.path}`,
          label: openExisting.name,
          path: openExisting.path,
          kind: 'file',
          content: `File: ${openExisting.path}\n\`\`\`\n${openExisting.content.slice(0, 12000)}\n\`\`\``,
        });
        return;
      }
      const res = await fetch(`/api/workspace/file?path=${encodeURIComponent(relPath)}`);
      if (!res.ok) return;
      const data = (await res.json()) as { path: string; content: string };
      const name = data.path.split('/').pop() || data.path;
      upsertAttachment({
        id: `ctx-file-${data.path}`,
        label: name,
        path: data.path,
        kind: 'file',
        content: `File: ${data.path}\n\`\`\`\n${data.content.slice(0, 12000)}\n\`\`\``,
      });
    },
    [tabs, upsertAttachment]
  );

  const handleAttachQuick = useCallback(
    async (kind: 'active_file' | 'git_diff' | 'tree' | 'kilo_rules') => {
      if (kind === 'active_file') {
        if (!activeTab) return;
        upsertAttachment({
          id: `ctx-file-${activeTab.path}`,
          label: activeTab.name,
          path: activeTab.path,
          kind: 'file',
          content: `File: ${activeTab.path}\n\`\`\`\n${activeTab.content.slice(0, 12000)}\n\`\`\``,
        });
        return;
      }
      if (kind === 'git_diff') {
        const res = await fetch('/api/git/diff');
        if (res.ok) {
          const data = (await res.json()) as { diff?: string };
          const diffText = (data.diff || '').trim() || '(no uncommitted git diff)';
          upsertAttachment({
            id: 'ctx-git-diff',
            label: 'Git Diff',
            kind: 'diff',
            content: `Git Diff:\n\`\`\`diff\n${diffText.slice(0, 12000)}\n\`\`\``,
          });
        }
        return;
      }
      if (kind === 'tree') {
        upsertAttachment({
          id: 'ctx-tree',
          label: `${workspaceRootName} Tree`,
          kind: 'tree',
          content: `Workspace structure (${workspaceRootName}):\n${workspaceSummary}`,
        });
        return;
      }
      if (kind === 'kilo_rules') {
        const rules = kiloStatus?.rules ?? [];
        const combined = rules.length
          ? rules.map((r) => `## ${r.relPath}\n${r.content}`).join('\n\n')
          : 'No Kilo rules or AGENTS.md files discovered.';
        upsertAttachment({
          id: 'ctx-kilo-rules',
          label: 'Kilo Rules',
          kind: 'rules',
          content: combined.slice(0, 10000),
        });
      }
    },
    [activeTab, workspaceRootName, workspaceSummary, kiloStatus, upsertAttachment]
  );

  const handleAttachOpenTabs = useCallback(() => {
    if (tabs.length === 0) return;
    const summary = tabs
      .map(
        (t) =>
          `## ${t.path}\n\`\`\`\n${t.content.slice(0, 3500)}\n\`\`\``
      )
      .join('\n\n');
    upsertAttachment({
      id: 'ctx-open-tabs',
      label: `Open Tabs (${tabs.length})`,
      kind: 'file',
      content: summary.slice(0, 16000),
    });
  }, [tabs, upsertAttachment]);

  const handleAttachDiagnostics = useCallback(() => {
    const body = latestDiagnostics.length
      ? latestDiagnostics
          .map((d) => `${d.file}:${d.line}:${d.col ?? 1} [${d.code || d.severity}] ${d.message}`)
          .join('\n')
      : 'No compiler or test diagnostics recorded yet.';
    upsertAttachment({
      id: 'ctx-diagnostics',
      label: `Diagnostics (${latestDiagnostics.length})`,
      kind: 'diagnostics',
      content: body.slice(0, 8000),
    });
  }, [latestDiagnostics, upsertAttachment]);

  const handleJumpToDiagnostic = useCallback(
    async (diag: DiagnosticItem) => {
      await openFile(diag.file);
      setJumpTarget({ path: diag.file, line: diag.line, token: Date.now() });
    },
    [openFile]
  );

  const attachedPaths = useMemo(
    () => attachments.map((a) => a.path).filter((p): p is string => Boolean(p)),
    [attachments]
  );

  const visibleSessions = useMemo(() => {
    const q = sessionSearch.trim().toLowerCase();
    const list = sessions.filter((s) => {
      if (sessionFilter === 'pinned' && !s.pinned) return false;
      if (sessionFilter === 'archived' && !s.archived) return false;
      if (sessionFilter === 'all' && s.archived) return false;
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        s.model.toLowerCase().includes(q) ||
        s.messages.some((m) => m.content.toLowerCase().includes(q))
      );
    });
    return [...list].sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)));
  }, [sessions, sessionFilter, sessionSearch]);

  const handleExportSessionsJson = () => {
    const blob = new Blob([JSON.stringify(sessions, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `kali-sessions-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportSessionsJson = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result || '[]')) as ChatSession[];
        if (!Array.isArray(parsed)) {
          setSessionNotice('Invalid session archive JSON.');
          return;
        }
        const valid = parsed.filter((s) => s && typeof s.id === 'string' && Array.isArray(s.messages));
        if (valid.length === 0) {
          setSessionNotice('No valid sessions found in file.');
          return;
        }
        setSessions((prev) => {
          const existingIds = new Set(prev.map((s) => s.id));
          const deduped = valid.map((s) =>
            existingIds.has(s.id)
              ? { ...s, id: `${s.id}-imp-${Math.random().toString(36).slice(2, 5)}` }
              : s
          );
          return [...deduped, ...prev];
        });
        setSessionNotice(`Imported ${valid.length} session(s).`);
      } catch {
        setSessionNotice('Could not parse JSON session archive.');
      }
    };
    reader.readAsText(file);
  };

  const paletteCommands: PaletteCommand[] = useMemo(
    () => [
      { id: 'view-agent', label: 'Switch to Workspace (Chat + Editor)', run: () => setActiveView('agent') },
      { id: 'view-editor', label: 'Switch to Full Editor View', run: () => setActiveView('editor') },
      { id: 'view-spatial', label: 'Switch to 3D Spatial Architecture', run: () => setActiveView('spatial') },
      { id: 'view-models', label: 'Open Ollama & Kilo Manager', run: () => setActiveView('models') },
      { id: 'view-history', label: 'Open Session History', run: () => setActiveView('history') },
      { id: 'toggle-inspector', label: 'Toggle Context & Checks Inspector', run: () => setInspectorOpen((v) => !v) },
      { id: 'new-session', label: 'Start New AI Chat Session', run: handleNewSession },
      {
        id: 'toggle-privacy',
        label:
          privacyMode === 'local_only'
            ? 'Switch Privacy Mode to Standard (Allow Cloud)'
            : 'Enable Local-Only Privacy Mode',
        run: togglePrivacyMode,
      },
      { id: 'toggle-theme', label: `Cycle Theme (current: ${theme})`, run: cycleTheme },
      { id: 'git-diff', label: 'View Uncommitted Git Diff', run: () => void handleOpenDiff() },
      { id: 'refresh-all', label: 'Refresh Workspace, Ollama & Kilo', run: () => void refreshAll() },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [theme, privacyMode]
  );

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[var(--kali-bg)] text-[var(--kali-text)]">
      <TopBar
        activeView={activeView}
        onSelectView={setActiveView}
        theme={theme}
        onToggleTheme={cycleTheme}
        onOpenPalette={() => setPaletteOpen(true)}
        inspectorOpen={inspectorOpen}
        onToggleInspector={() => setInspectorOpen((v) => !v)}
      />

      <div className="flex min-h-0 flex-1 overflow-hidden">
        {(activeView === 'agent' || activeView === 'editor') && (
          <SidebarExplorer
            rootName={workspaceRootName}
            tree={tree}
            activeFilePath={activeTabPath}
            attachedPaths={attachedPaths}
            onOpenFile={(p) => void openFile(p)}
            onAttachFile={(p) => void handleAttachFile(p)}
            onCreateFile={handleCreateEntry}
            onRenameEntry={handleRenameEntry}
            onDeleteEntry={handleDeleteEntry}
            gitStatus={gitStatus}
            onRefreshGit={() => void fetchGit()}
            onOpenDiff={(p) => void handleOpenDiff(p)}
            onStageFile={async (p) => {
              await fetch('/api/git/stage', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path: p }),
              });
              await fetchGit();
            }}
            onUnstageFile={async (p) => {
              await fetch('/api/git/unstage', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path: p }),
              });
              await fetchGit();
            }}
            onCommit={async (msg) => {
              await fetch('/api/git/commit', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: msg }),
              });
              await fetchGit();
            }}
          />
        )}

        {activeView === 'agent' && activeSession && (
          <div className="flex min-w-0 flex-1 overflow-hidden">
            <ChatAgentPane
              ollamaBaseUrl={ollamaBaseUrl}
              ollamaStatus={ollamaStatus}
              kiloStatus={kiloStatus}
              activeTab={activeTab}
              tree={tree}
              workspaceRootName={workspaceRootName}
              workspaceSummary={workspaceSummary}
              attachments={attachments}
              onAttachQuick={handleAttachQuick}
              onAttachFile={(p) => void handleAttachFile(p)}
              onAttachCustom={upsertAttachment}
              onAttachOpenTabs={handleAttachOpenTabs}
              onAttachDiagnostics={handleAttachDiagnostics}
              openTabsCount={tabs.length}
              latestDiagnostics={latestDiagnostics}
              onDiagnosticsUpdate={(items) => setLatestDiagnostics(items)}
              onRemoveAttachment={(id) =>
                setAttachments((prev) => prev.filter((a) => a.id !== id))
              }
              onClearAttachments={() => setAttachments([])}
              roleModels={roleModels}
              privacyMode={privacyMode}
              onTogglePrivacyMode={togglePrivacyMode}
              inspectorOpen={inspectorOpen}
              onToggleInspector={() => setInspectorOpen((v) => !v)}
              onOpenModelsView={() => setActiveView('models')}
              backend={activeSession.backend}
              onChangeBackend={(b) => updateActiveSession((s) => ({ ...s, backend: b }))}
              model={activeSession.model}
              onChangeModel={(m) => updateActiveSession((s) => ({ ...s, model: m }))}
              mode={activeSession.mode}
              onChangeMode={(m: AgentMode) => updateActiveSession((s) => ({ ...s, mode: m }))}
              role={activeSession.role}
              onChangeRole={(r: AgentRole) => updateActiveSession((s) => ({ ...s, role: r }))}
              permissionMode={permissionMode}
              onChangePermissionMode={setPermissionMode}
              messages={activeSession.messages}
              onChangeMessages={handleUpdateMessages}
              onNewSession={handleNewSession}
              onForkSession={handleForkSession}
              onBranchFromMessage={handleBranchFromMessage}
              onOpenFile={(p) => void openFile(p)}
              onOpenDiff={(p) => void handleOpenDiff(p)}
              onInsertIntoEditor={(code) => {
                if (!activeTab) return;
                setTabs((prev) =>
                  prev.map((t) =>
                    t.path === activeTab.path
                      ? { ...t, content: `${t.content}${t.content.endsWith('\n') ? '' : '\n'}${code}\n` }
                      : t
                  )
                );
              }}
              onWorkspaceMutated={handleWorkspaceMutated}
              externalQueuedPrompt={queuedPrompt}
              onConsumeQueuedPrompt={() => setQueuedPrompt(null)}
            />

            <CodeEditorPane
              tabs={tabs}
              activeTabPath={activeTabPath}
              diffView={diffView}
              diagnostics={latestDiagnostics}
              jumpTarget={jumpTarget}
              onCloseDiff={() => setDiffView(null)}
              onSelectTab={(p) => {
                setDiffView(null);
                setActiveTabPath(p);
              }}
              onCloseTab={(p) => {
                setTabs((prev) => {
                  const next = prev.filter((t) => t.path !== p);
                  if (activeTabPath === p) setActiveTabPath(next[0]?.path || null);
                  return next;
                });
              }}
              onChangeContent={(p, content) =>
                setTabs((prev) => prev.map((t) => (t.path === p ? { ...t, content } : t)))
              }
              onSaveTab={handleSaveTab}
              onTriggerAgentAction={(label, code, prompt, targetRole) => {
                upsertAttachment({
                  id: `ctx-${label}`,
                  label,
                  kind: 'selection',
                  content: `Code from ${label}:\n\`\`\`\n${code}\n\`\`\``,
                });
                setQueuedPrompt({
                  id: `q-${Date.now()}`,
                  text: prompt,
                  role: targetRole,
                });
              }}
            />

            {inspectorOpen && (
              <ContextInspectorPane
                activeTab={activeTab}
                attachments={attachments}
                onAttachQuick={handleAttachQuick}
                onAttachFile={handleAttachFile}
                onAttachOpenTabs={handleAttachOpenTabs}
                onAttachDiagnostics={handleAttachDiagnostics}
                onRemoveAttachment={(id) =>
                  setAttachments((prev) => prev.filter((a) => a.id !== id))
                }
                onClearAttachments={() => setAttachments([])}
                workspaceContext={workspaceContext}
                onRefreshContext={fetchWorkspaceContext}
                onOpenFile={(p) => void openFile(p)}
                kiloStatus={kiloStatus}
                messages={activeSession.messages}
                diagnostics={latestDiagnostics}
                onDiagnosticsUpdate={(items) => {
                  setLatestDiagnostics(items);
                  void fetchGovernance();
                }}
                onJumpToDiagnostic={(d) => void handleJumpToDiagnostic(d)}
                onOpenModelsView={() => setActiveView('models')}
                onClose={() => setInspectorOpen(false)}
              />
            )}
          </div>
        )}

        {activeView === 'editor' && (
          <CodeEditorPane
            tabs={tabs}
            activeTabPath={activeTabPath}
            diffView={diffView}
            diagnostics={latestDiagnostics}
            jumpTarget={jumpTarget}
            onCloseDiff={() => setDiffView(null)}
            onSelectTab={(p) => {
              setDiffView(null);
              setActiveTabPath(p);
            }}
            onCloseTab={(p) => {
              setTabs((prev) => {
                const next = prev.filter((t) => t.path !== p);
                if (activeTabPath === p) setActiveTabPath(next[0]?.path || null);
                return next;
              });
            }}
            onChangeContent={(p, content) =>
              setTabs((prev) => prev.map((t) => (t.path === p ? { ...t, content } : t)))
            }
            onSaveTab={handleSaveTab}
            onTriggerAgentAction={(label, code, prompt, targetRole) => {
              upsertAttachment({
                id: `ctx-${label}`,
                label,
                kind: 'selection',
                content: `Code from ${label}:\n\`\`\`\n${code}\n\`\`\``,
              });
              setQueuedPrompt({
                id: `q-${Date.now()}`,
                text: prompt,
                role: targetRole,
              });
              setActiveView('agent');
            }}
          />
        )}

        {activeView === 'spatial' && (
          <Suspense
            fallback={
              <div className="flex flex-1 items-center justify-center bg-[var(--kali-bg)] text-xs font-mono text-[var(--kali-text-muted)]">
                Loading 3D spatial workspace...
              </div>
            }
          >
            <WorkspaceArchitecture3D
              rootName={workspaceRootName}
              tree={tree}
              gitStatus={gitStatus}
              ollamaStatus={ollamaStatus}
              kiloStatus={kiloStatus}
              activeTabPath={activeTabPath}
              activeModel={activeSession?.model || ''}
              theme={resolvedTheme}
              onOpenFile={(p) => void openFile(p)}
              onOpenDiff={(p) => void handleOpenDiff(p)}
              onAskAboutNode={(label, targetPath) => {
                upsertAttachment({
                  id: `spatial-${targetPath}`,
                  label: targetPath,
                  path: targetPath,
                  kind: 'file',
                  content: `Selected 3D spatial node: ${targetPath}`,
                });
                setQueuedPrompt({
                  id: `q-3d-${Date.now()}`,
                  text: `Analyze \`${targetPath}\` (${label}) in this workspace: explain its architecture, responsibilities, and any improvements.`,
                  role: 'architect',
                });
                setActiveView('agent');
              }}
              onOpenModelsView={() => setActiveView('models')}
            />
          </Suspense>
        )}

        {activeView === 'models' && (
          <ModelsAndKiloView
            ollamaBaseUrl={ollamaBaseUrl}
            onChangeOllamaBaseUrl={setOllamaBaseUrl}
            ollamaStatus={ollamaStatus}
            kiloStatus={kiloStatus}
            hardware={hardware}
            catalog={catalog}
            toolValidations={toolValidations}
            onSaveToolValidation={(rec) =>
              setToolValidations((prev) => ({ ...prev, [rec.model]: rec }))
            }
            capabilityReports={capabilityReports}
            onSaveCapabilityReport={(rep) =>
              setCapabilityReports((prev) => ({ ...prev, [rep.model]: rep }))
            }
            toolRegistry={toolRegistry}
            auditLogs={auditLogs}
            onRefreshGovernance={fetchGovernance}
            roleModels={roleModels}
            onChangeRoleModel={(roleKey: ModelRoleKey, modelName: string) =>
              setRoleModels((prev) => ({ ...prev, [roleKey]: modelName }))
            }
            activeChatModel={activeSession?.model || ''}
            onUseModelInChat={(modelName, targetBackend) => {
              updateActiveSession((s) => ({
                ...s,
                model: modelName,
                backend: targetBackend,
              }));
              setActiveView('agent');
            }}
            onRefreshAll={refreshAll}
          />
        )}

        {activeView === 'history' && (
          <div className="flex-1 overflow-y-auto bg-[var(--kali-bg)] px-6 py-6">
            <div className="mx-auto max-w-4xl space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--kali-border)] pb-4">
                <div>
                  <h1 className="font-display text-lg font-bold text-[var(--kali-text)]">
                    Saved Chat Sessions
                  </h1>
                  <p className="text-xs text-[var(--kali-text-muted)]">
                    Local browser workspace history ({sessions.length} total).
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleExportSessionsJson}
                    className="flex items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-1.5 text-xs font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>Export JSON</span>
                  </button>
                  <label className="flex cursor-pointer items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-1.5 text-xs font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]">
                    <Upload className="h-3.5 w-3.5" />
                    <span>Import JSON</span>
                    <input
                      type="file"
                      accept="application/json"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleImportSessionsJson(f);
                        e.target.value = '';
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={handleNewSession}
                    className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-medium text-white"
                  >
                    <MessageSquarePlus className="h-3.5 w-3.5" />
                    <span>New Session</span>
                  </button>
                </div>
              </div>

              {sessionNotice && (
                <div className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-2 text-xs text-[var(--kali-accent-soft)]">
                  {sessionNotice}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                <input
                  value={sessionSearch}
                  onChange={(e) => setSessionSearch(e.target.value)}
                  placeholder="Search sessions by title, model, or message..."
                  className="min-w-[240px] flex-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-1.5 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
                />
                <div className="flex items-center gap-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-0.5 text-xs">
                  {(
                    [
                      { id: 'all', label: 'Active' },
                      { id: 'pinned', label: 'Pinned' },
                      { id: 'archived', label: 'Archived' },
                    ] as const
                  ).map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setSessionFilter(tab.id)}
                      className={`rounded px-2.5 py-1 font-medium transition-colors ${
                        sessionFilter === tab.id
                          ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                          : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="kali-card-3d divide-y divide-[var(--kali-border)] rounded-xl border border-[var(--kali-border)]">
                {visibleSessions.length === 0 ? (
                  <div className="px-4 py-8 text-center text-xs text-[var(--kali-text-faint)]">
                    No matching sessions in this view.
                  </div>
                ) : (
                  visibleSessions.map((sess) => {
                    const isActive = sess.id === activeSession?.id;
                    const isEditing = editingSessionId === sess.id;
                    return (
                      <div
                        key={sess.id}
                        className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                      >
                        {isEditing ? (
                          <div className="flex min-w-0 flex-1 items-center gap-1.5">
                            <input
                              autoFocus
                              value={editingSessionTitle}
                              onChange={(e) => setEditingSessionTitle(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                  const nextTitle = editingSessionTitle.trim();
                                  if (nextTitle) {
                                    setSessions((prev) =>
                                      prev.map((s) =>
                                        s.id === sess.id ? { ...s, title: nextTitle } : s
                                      )
                                    );
                                  }
                                  setEditingSessionId(null);
                                } else if (e.key === 'Escape') {
                                  setEditingSessionId(null);
                                }
                              }}
                              className="min-w-0 flex-1 rounded border border-[var(--kali-accent)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs text-[var(--kali-text)] outline-none"
                            />
                            <button
                              type="button"
                              onClick={() => {
                                const nextTitle = editingSessionTitle.trim();
                                if (nextTitle) {
                                  setSessions((prev) =>
                                    prev.map((s) =>
                                      s.id === sess.id ? { ...s, title: nextTitle } : s
                                    )
                                  );
                                }
                                setEditingSessionId(null);
                              }}
                              className="rounded border border-[var(--kali-border)] p-1.5 text-[var(--kali-success)]"
                            >
                              <Check className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              setActiveSessionId(sess.id);
                              setActiveView('agent');
                            }}
                            className="min-w-0 flex-1 text-left"
                          >
                            <div className="flex items-center gap-2 text-xs font-semibold text-[var(--kali-text)]">
                              <span className="truncate">{sess.title}</span>
                              {sess.pinned && (
                                <span className="font-mono text-[11px] font-normal text-[var(--kali-warning)]">
                                  · Pinned
                                </span>
                              )}
                              {isActive && (
                                <span className="font-mono text-[11px] font-normal text-[var(--kali-accent-soft)]">
                                  · Active
                                </span>
                              )}
                            </div>
                            <div className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--kali-text-muted)]">
                              {sess.backend} · {sess.model} · {sess.mode}/{sess.role} ·{' '}
                              {sess.messages.length} msg(s) ·{' '}
                              {new Date(sess.updatedAt).toLocaleString()}
                            </div>
                          </button>
                        )}

                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingSessionId(sess.id);
                              setEditingSessionTitle(sess.title);
                            }}
                            title="Rename session"
                            className="rounded border border-[var(--kali-border)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setSessions((prev) =>
                                prev.map((s) =>
                                  s.id === sess.id ? { ...s, pinned: !s.pinned } : s
                                )
                              )
                            }
                            title={sess.pinned ? 'Unpin session' : 'Pin session'}
                            className={`rounded border border-[var(--kali-border)] p-1.5 ${
                              sess.pinned
                                ? 'text-[var(--kali-warning)]'
                                : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                            }`}
                          >
                            <Pin className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setSessions((prev) =>
                                prev.map((s) =>
                                  s.id === sess.id ? { ...s, archived: !s.archived } : s
                                )
                              )
                            }
                            title={sess.archived ? 'Restore from archive' : 'Archive session'}
                            className="rounded border border-[var(--kali-border)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                          >
                            <Archive className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const forked: ChatSession = {
                                ...sess,
                                id: `sess-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
                                title: `${sess.title} (Fork)`,
                                updatedAt: new Date().toISOString(),
                                pinned: false,
                                archived: false,
                              };
                              setSessions((prev) => [forked, ...prev]);
                              setActiveSessionId(forked.id);
                              setActiveView('agent');
                            }}
                            title="Fork session"
                            className="rounded border border-[var(--kali-border)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                          >
                            <GitFork className="h-3.5 w-3.5" />
                          </button>

                          {sessions.length > 1 && (
                            confirmDeleteSessionId === sess.id ? (
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => {
                                    const remaining = sessions.filter((s) => s.id !== sess.id);
                                    setSessions(remaining);
                                    if (activeSessionId === sess.id && remaining[0]) {
                                      setActiveSessionId(remaining[0].id);
                                    }
                                    setConfirmDeleteSessionId(null);
                                  }}
                                  className="rounded bg-[var(--kali-error)] px-2 py-1 text-[11px] font-medium text-white"
                                >
                                  Delete
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteSessionId(null)}
                                  className="rounded border border-[var(--kali-border)] px-2 py-1 text-[11px] text-[var(--kali-text-muted)]"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteSessionId(sess.id)}
                                title="Delete session"
                                className="rounded border border-[var(--kali-border)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-error)]"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            )
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Workspace Status Bar (real Git, privacy policy, runtime & diagnostic actions) */}
      <footer className="flex h-7 shrink-0 items-center justify-between border-t border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-4 text-[11px] text-[var(--kali-text-muted)]">
        <div className="flex items-center gap-3 font-mono">
          <button
            type="button"
            onClick={() => void handleOpenDiff()}
            className="flex items-center gap-1 hover:text-[var(--kali-text)]"
            title="Inspect Git diff"
          >
            <GitBranch className="h-3 w-3 text-[var(--kali-accent-soft)]" />
            <span>{gitStatus.isRepo ? gitStatus.branch || 'HEAD' : 'No Git'}</span>
            {gitStatus.entries.length > 0 && (
              <span className="tabular-nums text-[var(--kali-warning)]">
                ({gitStatus.entries.length})
              </span>
            )}
          </button>
          <span>·</span>
          <button
            type="button"
            onClick={togglePrivacyMode}
            title="Toggle Local-Only Privacy Mode"
            className={`flex items-center gap-1 ${
              privacyMode === 'local_only'
                ? 'text-[var(--kali-success)]'
                : 'hover:text-[var(--kali-text)]'
            }`}
          >
            <Lock className="h-3 w-3" />
            <span>{privacyMode === 'local_only' ? 'Local-Only Privacy' : 'Standard Routing'}</span>
          </button>
        </div>

        <div className="flex items-center gap-3 font-mono tabular-nums">
          {latestDiagnostics.length > 0 && (
            <button
              type="button"
              onClick={() => void handleJumpToDiagnostic(latestDiagnostics[0])}
              className="text-[var(--kali-warning)] hover:underline"
            >
              {latestDiagnostics.length} diagnostic(s)
            </button>
          )}
          {activeSession && (
            <button
              type="button"
              onClick={() => setActiveView('models')}
              className="truncate hover:text-[var(--kali-text)]"
            >
              {activeSession.backend} · {activeSession.model}
            </button>
          )}
        </div>
      </footer>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        tree={tree}
        commands={paletteCommands}
        onOpenFile={(p) => void openFile(p)}
      />
    </div>
  );
}
