import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Eye,
  FileCode2,
  GitCompare,
  MessageSquare,
  RotateCw,
  Search,
  X,
} from 'lucide-react';
import type { GitStatusState, KiloStatus, OllamaStatus, TreeEntry } from '../types/ide';
import type { SpatialFinish } from './spatial3d/materials';
import {
  type CameraPreset,
  type SpatialNodeSelection,
  WorkspaceSpatialScene,
} from './spatial3d/WorkspaceSpatialScene';

interface WorkspaceArchitecture3DProps {
  rootName: string;
  tree: TreeEntry[];
  gitStatus: GitStatusState;
  ollamaStatus: OllamaStatus | null;
  kiloStatus: KiloStatus | null;
  activeTabPath: string | null;
  activeModel: string;
  theme: 'dark' | 'light';
  onOpenFile: (path: string) => void;
  onOpenDiff: (path?: string) => void;
  onAskAboutNode: (label: string, path: string) => void;
  onOpenModelsView: () => void;
}

function countTreeNodes(entries: TreeEntry[]): { dirs: number; files: number } {
  let dirs = 0;
  let files = 0;
  const walk = (items: TreeEntry[]) => {
    for (const item of items) {
      if (item.type === 'dir') {
        dirs += 1;
        if (item.children) walk(item.children);
      } else {
        files += 1;
      }
    }
  };
  walk(entries);
  return { dirs, files };
}

export function WorkspaceArchitecture3D({
  rootName,
  tree,
  gitStatus,
  ollamaStatus,
  kiloStatus,
  activeTabPath,
  activeModel,
  theme,
  onOpenFile,
  onOpenDiff,
  onAskAboutNode,
  onOpenModelsView,
}: WorkspaceArchitecture3DProps) {
  const canvasMountRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<WorkspaceSpatialScene | null>(null);

  const [finish, setFinish] = useState<SpatialFinish>('slate');
  const [exploded, setExploded] = useState(0);
  const [autoOrbit, setAutoOrbit] = useState(true);
  const [filterQuery, setFilterQuery] = useState('');
  const [preset, setPreset] = useState<CameraPreset>('overview');
  const [dockVisible, setDockVisible] = useState(true);

  const [hoveredNode, setHoveredNode] = useState<SpatialNodeSelection | null>(null);
  const [selectedNode, setSelectedNode] = useState<SpatialNodeSelection | null>(null);
  const [contextLost, setContextLost] = useState(false);

  const counts = useMemo(() => countTreeNodes(tree), [tree]);

  const callbacksRef = useRef({
    onSelectNode: setSelectedNode,
    onHoverNode: setHoveredNode,
    onContextLostChange: setContextLost,
  });
  callbacksRef.current.onSelectNode = setSelectedNode;
  callbacksRef.current.onHoverNode = setHoveredNode;
  callbacksRef.current.onContextLostChange = setContextLost;

  // Mount WebGL canvas once and keep React state updates decoupled
  useEffect(() => {
    const mount = canvasMountRef.current;
    if (!mount) return;
    let instance: WorkspaceSpatialScene | null = null;
    try {
      instance = new WorkspaceSpatialScene(
        mount,
        {
          rootName,
          tree,
          gitStatus,
          ollamaStatus,
          kiloStatus,
          activeTabPath,
          activeModel,
          isDark: theme === 'dark',
          finish,
          exploded,
          autoOrbit,
          filterQuery,
        },
        {
          onSelectNode: (s) => callbacksRef.current.onSelectNode(s),
          onHoverNode: (s) => callbacksRef.current.onHoverNode(s),
          onContextLostChange: (lost) => callbacksRef.current.onContextLostChange(lost),
        }
      );
      sceneRef.current = instance;
    } catch {
      setContextLost(true);
    }

    return () => {
      instance?.dispose();
      sceneRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Push workspace, runtime, and HUD parameter updates cleanly
  useEffect(() => {
    sceneRef.current?.update({
      rootName,
      tree,
      gitStatus,
      ollamaStatus,
      kiloStatus,
      activeTabPath,
      activeModel,
      isDark: theme === 'dark',
      finish,
      exploded,
      autoOrbit,
      filterQuery,
    });
  }, [
    rootName,
    tree,
    gitStatus,
    ollamaStatus,
    kiloStatus,
    activeTabPath,
    activeModel,
    theme,
    finish,
    exploded,
    autoOrbit,
    filterQuery,
  ]);

  // Keyboard shortcut H to toggle bottom control dock (Zen / Cinema inspect mode)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement ||
        e.target instanceof HTMLSelectElement
      ) {
        return;
      }
      if (e.key.toLowerCase() === 'h' && !e.metaKey && !e.ctrlKey && !e.altKey) {
        setDockVisible((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleSelectPreset = (nextPreset: CameraPreset) => {
    setPreset(nextPreset);
    sceneRef.current?.setCameraPreset(nextPreset);
  };

  const activeInspect = selectedNode || hoveredNode;

  return (
    <div className="relative flex min-h-0 flex-1 overflow-hidden bg-[var(--kali-bg)]">
      {/* Isolated WebGL mount container */}
      <div ref={canvasMountRef} className="h-full w-full" />

      {/* Fallback surface if WebGL is unavailable or lost */}
      {contextLost && (
        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-[var(--kali-bg)] p-6 text-center">
          <p className="font-display text-base font-semibold text-[var(--kali-text)]">
            3D WebGL Viewport Suspended
          </p>
          <p className="max-w-md text-xs text-[var(--kali-text-muted)]">
            Hardware or software WebGL context was interrupted. Workspace modules ({counts.dirs}{' '}
            directories, {counts.files} files) remain accessible from the Explorer and Editor.
          </p>
        </div>
      )}

      {/* Minimal Top-Left Workspace Architecture Header */}
      <div className="pointer-events-none absolute top-4 left-4 z-10 max-w-md space-y-2">
        <div className="pointer-events-auto rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)]/95 px-4 py-2.5 shadow-lg">
          <h1 className="font-display text-sm font-bold tracking-tight text-[var(--kali-text)]">
            {rootName} 3D Spatial Architecture
          </h1>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-[var(--kali-text-muted)]">
            <span>{counts.dirs} modules</span>
            <span aria-hidden="true">·</span>
            <span>{counts.files} files</span>
            <span aria-hidden="true">·</span>
            <span>{gitStatus.entries.length} modified</span>
            <span aria-hidden="true">·</span>
            <span>{ollamaStatus?.reachable ? 'Ollama Online' : 'Ollama Offline'}</span>
          </div>
        </div>

        {/* Dynamic node inspector card (shown only on hover/click, never cluttering idle viewport) */}
        {activeInspect && (
          <div className="pointer-events-auto rounded-lg border border-[var(--kali-border-strong)] bg-[var(--kali-surface)]/95 px-4 py-3 shadow-lg">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-display text-xs font-semibold text-[var(--kali-text)]">
                  {activeInspect.label}
                </div>
                <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
                  {activeInspect.subtitle}
                </div>
              </div>
              {selectedNode && (
                <button
                  type="button"
                  onClick={() => setSelectedNode(null)}
                  className="rounded p-1 text-[var(--kali-text-faint)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
                  title="Close inspector"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            {selectedNode && (
              <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-[var(--kali-border)] pt-2.5">
                {selectedNode.kind === 'file' && selectedNode.path && (
                  <>
                    <button
                      type="button"
                      onClick={() => onOpenFile(selectedNode.path!)}
                      className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium text-white whitespace-nowrap"
                    >
                      <FileCode2 className="h-3.5 w-3.5" />
                      <span>Open in Editor</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onAskAboutNode(selectedNode.label, selectedNode.path!)}
                      className="flex items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text)] hover:bg-[var(--kali-surface-hover)] whitespace-nowrap"
                    >
                      <MessageSquare className="h-3.5 w-3.5" />
                      <span>Ask AI Agent</span>
                    </button>
                    {selectedNode.gitStatus && (
                      <button
                        type="button"
                        onClick={() => onOpenDiff(selectedNode.path)}
                        className="flex items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 text-xs font-medium text-[var(--kali-warning)] hover:bg-[var(--kali-surface-hover)] whitespace-nowrap"
                      >
                        <GitCompare className="h-3.5 w-3.5" />
                        <span>View Diff</span>
                      </button>
                    )}
                  </>
                )}

                {selectedNode.kind === 'module' && selectedNode.path && (
                  <button
                    type="button"
                    onClick={() => onAskAboutNode(selectedNode.label, selectedNode.path!)}
                    className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium text-white whitespace-nowrap"
                  >
                    <MessageSquare className="h-3.5 w-3.5" />
                    <span>Explain Module</span>
                  </button>
                )}

                {selectedNode.kind === 'core' && (
                  <button
                    type="button"
                    onClick={onOpenModelsView}
                    className="kali-btn-primary-3d flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium text-white whitespace-nowrap"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    <span>Open Ollama & Kilo Control</span>
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Unified Collapsible Bottom Control Dock (Zero Viewport Occlusion) */}
      <div className="pointer-events-none fixed bottom-5 left-1/2 z-10 flex w-max max-w-[94vw] -translate-x-1/2 flex-col items-center">
        <button
          type="button"
          onClick={() => setDockVisible((v) => !v)}
          className="pointer-events-auto mb-1.5 flex items-center gap-1.5 rounded-md border border-[var(--kali-border-strong)] bg-[var(--kali-surface)]/95 px-3 py-1 text-[11px] font-medium text-[var(--kali-text-muted)] shadow-md hover:text-[var(--kali-text)] whitespace-nowrap"
        >
          {dockVisible ? (
            <>
              <ChevronDown className="h-3.5 w-3.5" />
              <span>Hide Controls (H)</span>
            </>
          ) : (
            <>
              <ChevronUp className="h-3.5 w-3.5" />
              <span>Show Controls (H)</span>
            </>
          )}
        </button>

        {dockVisible && (
          <div className="pointer-events-auto kali-panel-3d flex flex-wrap items-center justify-center gap-3 rounded-xl border border-[var(--kali-border-strong)] bg-[var(--kali-surface)]/95 px-4 py-2.5 shadow-xl">
            {/* Camera Presets */}
            <div className="flex items-center gap-1 rounded-lg bg-[var(--kali-surface-alt)] p-1">
              {(
                [
                  { id: 'overview', label: 'Overview' },
                  { id: 'core', label: 'AI Core' },
                  { id: 'top', label: 'Top Map' },
                  { id: 'horizon', label: 'Horizon' },
                ] as const
              ).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleSelectPreset(item.id)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                    preset === item.id
                      ? 'bg-[var(--kali-accent)] text-white'
                      : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>

            <span className="h-5 w-px bg-[var(--kali-border)]" aria-hidden="true" />

            {/* Exploded Layer Separation Slider */}
            <label className="flex items-center gap-2 text-xs text-[var(--kali-text-muted)] whitespace-nowrap shrink-0">
              <span>Explode</span>
              <input
                type="range"
                min={0}
                max={100}
                value={Math.round(exploded * 100)}
                onChange={(e) => setExploded(Number(e.target.value) / 100)}
                className="w-24 accent-[var(--kali-accent)]"
              />
              <span className="w-8 text-right font-mono text-[11px] tabular-nums text-[var(--kali-text)]">
                {Math.round(exploded * 100)}%
              </span>
            </label>

            <span className="h-5 w-px bg-[var(--kali-border)]" aria-hidden="true" />

            {/* Surface Finish Switcher */}
            <div className="flex items-center gap-1 rounded-lg bg-[var(--kali-surface-alt)] p-1">
              {(
                [
                  { id: 'slate', label: 'Slate' },
                  { id: 'platinum', label: 'Platinum' },
                  { id: 'blueprint', label: 'Blueprint' },
                ] as const
              ).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setFinish(item.id)}
                  className={`rounded-md px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                    finish === item.id
                      ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                      : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>

            <span className="h-5 w-px bg-[var(--kali-border)]" aria-hidden="true" />

            {/* Auto Orbit Toggle */}
            <button
              type="button"
              onClick={() => setAutoOrbit((v) => !v)}
              className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                autoOrbit
                  ? 'border-[var(--kali-accent)] bg-[var(--kali-selection)] text-[var(--kali-text)]'
                  : 'border-[var(--kali-border)] bg-[var(--kali-surface-alt)] text-[var(--kali-text-muted)]'
              }`}
            >
              <RotateCw className="h-3 w-3" />
              <span>Orbit</span>
            </button>

            {/* File Highlight Search */}
            <div className="flex items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface-alt)] px-2.5 py-1 focus-within:border-[var(--kali-accent)]">
              <Search className="h-3.5 w-3.5 text-[var(--kali-text-faint)]" />
              <input
                value={filterQuery}
                onChange={(e) => setFilterQuery(e.target.value)}
                placeholder="Highlight file..."
                className="w-28 bg-transparent text-xs text-[var(--kali-text)] outline-none placeholder:text-[var(--kali-text-faint)]"
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
