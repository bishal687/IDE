import { useMemo, useState } from 'react';
import {
  Check,
  FileCode2,
  FilePlus,
  Folder,
  FolderOpen,
  FolderPlus,
  GitBranch,
  Minus,
  Paperclip,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import type { GitStatusState, SearchHit, SidebarTab, TreeEntry } from '../types/ide';

interface SidebarExplorerProps {
  rootName: string;
  tree: TreeEntry[];
  activeFilePath: string | null;
  attachedPaths?: string[];
  onOpenFile: (path: string) => void;
  onAttachFile?: (path: string) => void;
  onCreateFile: (path: string, type?: 'file' | 'dir') => Promise<void>;
  onRenameEntry?: (fromPath: string, toPath: string) => Promise<void>;
  onDeleteEntry?: (path: string) => Promise<void>;
  gitStatus: GitStatusState;
  onRefreshGit: () => void;
  onOpenDiff: (path?: string) => void;
  onStageFile: (path: string) => Promise<void>;
  onUnstageFile: (path: string) => Promise<void>;
  onCommit: (message: string) => Promise<void>;
}

export function SidebarExplorer({
  rootName,
  tree,
  activeFilePath,
  attachedPaths,
  onOpenFile,
  onAttachFile,
  onCreateFile,
  onRenameEntry,
  onDeleteEntry,
  gitStatus,
  onRefreshGit,
  onOpenDiff,
  onStageFile,
  onUnstageFile,
  onCommit,
}: SidebarExplorerProps) {
  const [tab, setTab] = useState<SidebarTab>('files');
  const [expandedDirs, setExpandedDirs] = useState<Record<string, boolean>>({
    src: true,
    client: true,
    docs: true,
  });
  const [fileFilter, setFileFilter] = useState('');
  const [createType, setCreateType] = useState<'file' | 'dir' | null>(null);
  const [newEntryPath, setNewEntryPath] = useState('');

  const [renamingPath, setRenamingPath] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [confirmDeletePath, setConfirmDeletePath] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState('');
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);

  const [commitMessage, setCommitMessage] = useState('');
  const [committing, setCommitting] = useState(false);

  const gitStatusByPath = useMemo(() => {
    const map = new Map<string, string>();
    for (const entry of gitStatus.entries) {
      map.set(entry.path, entry.status || 'M');
    }
    return map;
  }, [gitStatus.entries]);

  const runSearch = async () => {
    const q = searchQuery.trim();
    if (!q) {
      setSearchHits([]);
      return;
    }
    setSearching(true);
    try {
      const res = await fetch(`/api/workspace/search?q=${encodeURIComponent(q)}`);
      if (res.ok) {
        const data = await res.json();
        setSearchHits(Array.isArray(data.hits) ? data.hits : []);
      }
    } finally {
      setSearching(false);
    }
  };

  const submitNewEntry = async () => {
    const p = newEntryPath.trim();
    if (!p || !createType) return;
    await onCreateFile(p, createType);
    setNewEntryPath('');
    setCreateType(null);
  };

  const submitRename = async () => {
    if (!renamingPath || !onRenameEntry) return;
    const to = renameDraft.trim();
    if (!to || to === renamingPath) {
      setRenamingPath(null);
      return;
    }
    await onRenameEntry(renamingPath, to);
    setRenamingPath(null);
    setRenameDraft('');
  };

  const submitCommit = async () => {
    const msg = commitMessage.trim();
    if (!msg) return;
    setCommitting(true);
    try {
      await onCommit(msg);
      setCommitMessage('');
    } finally {
      setCommitting(false);
    }
  };

  const renderNodes = (nodes: TreeEntry[], depth = 0) => {
    const q = fileFilter.trim().toLowerCase();
    return nodes.map((node) => {
      if (node.type === 'dir') {
        const isOpen = Boolean(expandedDirs[node.path]) || Boolean(q);
        const childViews = node.children ? renderNodes(node.children, depth + 1) : null;
        return (
          <div key={node.path}>
            <div
              style={{ paddingLeft: `${depth * 12 + 8}px` }}
              className="group flex w-full items-center gap-1 rounded-md py-1 pr-1.5 text-xs text-[var(--kali-text-muted)] transition-colors hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
            >
              <button
                type="button"
                onClick={() =>
                  setExpandedDirs((prev) => ({ ...prev, [node.path]: !prev[node.path] }))
                }
                className="flex min-w-0 flex-1 items-center gap-1.5 py-0.5 text-left"
              >
                {isOpen ? (
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[var(--kali-accent-soft)]" />
                ) : (
                  <Folder className="h-3.5 w-3.5 shrink-0 text-[var(--kali-text-faint)]" />
                )}
                <span className="truncate">{node.name}</span>
              </button>
              {onDeleteEntry && (
                confirmDeletePath === node.path ? (
                  <div className="flex items-center gap-0.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        void onDeleteEntry(node.path);
                        setConfirmDeletePath(null);
                      }}
                      className="rounded bg-[var(--kali-error)] px-1 py-0.5 text-[10px] font-medium text-white"
                    >
                      Del
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeletePath(null)}
                      className="rounded p-0.5 text-[var(--kali-text-faint)] hover:text-[var(--kali-text)]"
                    >
                      <X className="h-2.5 w-2.5" />
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmDeletePath(node.path)}
                    title="Delete folder"
                    className="shrink-0 rounded p-0.5 text-[var(--kali-text-faint)] opacity-0 group-hover:opacity-100 hover:text-[var(--kali-error)]"
                  >
                    <Trash2 className="h-2.5 w-2.5" />
                  </button>
                )
              )}
            </div>
            {isOpen && childViews}
          </div>
        );
      }

      if (q && !node.path.toLowerCase().includes(q)) return null;
      const selected = activeFilePath === node.path;
      const isAttached = Boolean(attachedPaths?.includes(node.path));
      const gitBadge = gitStatusByPath.get(node.path);

      if (renamingPath === node.path) {
        return (
          <div
            key={node.path}
            style={{ paddingLeft: `${depth * 12 + 12}px` }}
            className="flex items-center gap-1 py-1 pr-1.5"
          >
            <input
              autoFocus
              value={renameDraft}
              onChange={(e) => setRenameDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void submitRename();
                else if (e.key === 'Escape') setRenamingPath(null);
              }}
              className="min-w-0 flex-1 rounded border border-[var(--kali-accent)] bg-[var(--kali-surface)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--kali-text)] outline-none"
            />
            <button
              type="button"
              onClick={() => void submitRename()}
              className="rounded p-0.5 text-[var(--kali-success)]"
              title="Confirm rename"
            >
              <Check className="h-3 w-3" />
            </button>
            <button
              type="button"
              onClick={() => setRenamingPath(null)}
              className="rounded p-0.5 text-[var(--kali-text-faint)]"
              title="Cancel"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        );
      }

      return (
        <div
          key={node.path}
          draggable
          onDragStart={(e) => {
            e.dataTransfer.setData('application/x-kali-path', node.path);
            e.dataTransfer.effectAllowed = 'copy';
          }}
          style={{ paddingLeft: `${depth * 12 + 12}px` }}
          className={`group flex w-full items-center gap-1 rounded-md py-1 pr-1.5 text-xs transition-colors ${
            selected
              ? 'bg-[var(--kali-selection)] font-medium text-[var(--kali-text)]'
              : 'text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]'
          }`}
        >
          <button
            type="button"
            onClick={() => onOpenFile(node.path)}
            className="flex min-w-0 flex-1 items-center gap-1.5 py-0.5 text-left"
          >
            <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--kali-text-faint)]" />
            <span className="truncate">{node.name}</span>
          </button>
          {gitBadge && (
            <span
              title={`Git status: ${gitBadge}`}
              className="shrink-0 font-mono text-[10px] font-semibold text-[var(--kali-warning)]"
            >
              {gitBadge}
            </span>
          )}
          {onAttachFile && (
            <button
              type="button"
              onClick={() => onAttachFile(node.path)}
              title={isAttached ? 'Attached in chat context' : 'Attach file to chat context'}
              className={`shrink-0 rounded p-0.5 transition-opacity ${
                isAttached
                  ? 'text-[var(--kali-accent-soft)] opacity-100'
                  : 'text-[var(--kali-text-faint)] opacity-0 group-hover:opacity-100 hover:text-[var(--kali-text)]'
              }`}
            >
              <Paperclip className="h-3 w-3" />
            </button>
          )}
          {onRenameEntry && (
            <button
              type="button"
              onClick={() => {
                setRenamingPath(node.path);
                setRenameDraft(node.path);
              }}
              title="Rename / Move file"
              className="shrink-0 rounded p-0.5 text-[var(--kali-text-faint)] opacity-0 group-hover:opacity-100 hover:text-[var(--kali-text)]"
            >
              <Pencil className="h-2.5 w-2.5" />
            </button>
          )}
          {onDeleteEntry && (
            confirmDeletePath === node.path ? (
              <div className="flex items-center gap-0.5 shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    void onDeleteEntry(node.path);
                    setConfirmDeletePath(null);
                  }}
                  className="rounded bg-[var(--kali-error)] px-1 py-0.5 text-[10px] font-medium text-white"
                >
                  Del
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmDeletePath(null)}
                  className="rounded p-0.5 text-[var(--kali-text-faint)] hover:text-[var(--kali-text)]"
                >
                  <X className="h-2.5 w-2.5" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmDeletePath(node.path)}
                title="Delete file"
                className="shrink-0 rounded p-0.5 text-[var(--kali-text-faint)] opacity-0 group-hover:opacity-100 hover:text-[var(--kali-error)]"
              >
                <Trash2 className="h-2.5 w-2.5" />
              </button>
            )
          )}
        </div>
      );
    });
  };

  return (
    <aside className="kali-panel-3d relative z-10 flex w-64 shrink-0 flex-col border-r border-[var(--kali-border)] bg-[var(--kali-sidebar)]">
      {/* Segmented panel selector */}
      <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-2.5 py-2">
        <div className="kali-well-3d flex w-full items-center gap-1 rounded-lg bg-[var(--kali-surface-alt)] p-1">
          {(
            [
              { id: 'files', label: 'Files' },
              { id: 'search', label: 'Search' },
              {
                id: 'git',
                label: gitStatus.entries.length ? `Git (${gitStatus.entries.length})` : 'Git',
              },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`flex-1 rounded-md px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                tab === item.id
                  ? 'bg-[var(--kali-surface)] text-[var(--kali-text)] shadow-xs'
                  : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {tab === 'files' && (
        <>
          <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-3 py-2">
            <span className="truncate text-xs font-semibold text-[var(--kali-text)]">
              {rootName}
            </span>
            <div className="flex items-center gap-0.5">
              <button
                type="button"
                onClick={() => setCreateType((cur) => (cur === 'file' ? null : 'file'))}
                title="New file"
                className="rounded p-1 text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
              >
                <FilePlus className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setCreateType((cur) => (cur === 'dir' ? null : 'dir'))}
                title="New folder"
                className="rounded p-1 text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
              >
                <FolderPlus className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {createType && (
            <div className="border-b border-[var(--kali-border)] bg-[var(--kali-surface-alt)] p-2">
              <div className="flex gap-1.5">
                <input
                  autoFocus
                  value={newEntryPath}
                  onChange={(e) => setNewEntryPath(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void submitNewEntry();
                    else if (e.key === 'Escape') setCreateType(null);
                  }}
                  placeholder={createType === 'dir' ? 'src/new_folder' : 'path/to/file.ts'}
                  className="min-w-0 flex-1 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-1 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
                />
                <button
                  type="button"
                  onClick={() => void submitNewEntry()}
                  className="rounded bg-[var(--kali-accent)] px-2.5 py-1 text-xs font-medium text-white"
                >
                  {createType === 'dir' ? 'Add' : 'Create'}
                </button>
              </div>
            </div>
          )}

          <div className="border-b border-[var(--kali-border)] p-2">
            <div className="flex items-center gap-1.5 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 focus-within:border-[var(--kali-accent)]">
              <Search className="h-3.5 w-3.5 shrink-0 text-[var(--kali-text-faint)]" />
              <input
                value={fileFilter}
                onChange={(e) => setFileFilter(e.target.value)}
                placeholder="Filter workspace files..."
                className="w-full bg-transparent text-xs text-[var(--kali-text)] outline-none placeholder:text-[var(--kali-text-faint)]"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-1.5">{renderNodes(tree)}</div>
        </>
      )}

      {tab === 'search' && (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="border-b border-[var(--kali-border)] p-2.5">
            <div className="flex gap-1.5">
              <input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void runSearch();
                }}
                placeholder="Search across files..."
                className="min-w-0 flex-1 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
              />
              <button
                type="button"
                onClick={() => void runSearch()}
                className="rounded-md bg-[var(--kali-accent)] px-2.5 py-1.5 text-xs font-medium text-white hover:bg-[var(--kali-accent-soft)]"
              >
                {searching ? '...' : 'Find'}
              </button>
            </div>
          </div>
          <div className="flex-1 space-y-1 overflow-y-auto p-2">
            {searchHits.length === 0 ? (
              <p className="p-2 text-xs text-[var(--kali-text-faint)]">
                {searchQuery.trim()
                  ? 'Press Find to search workspace text.'
                  : 'Enter a symbol or text string to search.'}
              </p>
            ) : (
              searchHits.map((hit, i) => (
                <button
                  key={`${hit.path}:${hit.line}:${i}`}
                  type="button"
                  onClick={() => onOpenFile(hit.path)}
                  className="block w-full rounded-md p-2 text-left transition-colors hover:bg-[var(--kali-surface-alt)]"
                >
                  <div className="truncate font-mono text-[11px] font-medium text-[var(--kali-accent-soft)]">
                    {hit.path}:{hit.line}
                  </div>
                  <div className="truncate font-mono text-[11px] text-[var(--kali-text-muted)]">
                    {hit.text}
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
      )}

      {tab === 'git' && (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex items-center justify-between border-b border-[var(--kali-border)] px-3 py-2">
            <div className="flex items-center gap-1.5 text-xs text-[var(--kali-text)]">
              <GitBranch className="h-3.5 w-3.5 text-[var(--kali-accent-soft)]" />
              <span className="truncate font-mono">
                {gitStatus.isRepo ? gitStatus.branch || 'HEAD' : 'No repository'}
              </span>
            </div>
            <button
              type="button"
              onClick={onRefreshGit}
              title="Refresh Git status"
              className="rounded p-1 text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          {gitStatus.isRepo ? (
            <>
              <div className="border-b border-[var(--kali-border)] p-2.5 space-y-2">
                <textarea
                  rows={2}
                  value={commitMessage}
                  onChange={(e) => setCommitMessage(e.target.value)}
                  placeholder="Commit message..."
                  className="w-full resize-none rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] p-2 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
                />
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    disabled={committing || !commitMessage.trim()}
                    onClick={() => void submitCommit()}
                    className="kali-btn-primary-3d flex-1 rounded-md px-3 py-1.5 text-xs font-medium text-white disabled:opacity-45"
                  >
                    {committing ? 'Committing...' : 'Commit Staged'}
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenDiff()}
                    className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
                  >
                    Diff All
                  </button>
                </div>
              </div>

              <div className="flex-1 space-y-1 overflow-y-auto p-2">
                {gitStatus.entries.length === 0 ? (
                  <p className="p-2 text-xs text-[var(--kali-text-faint)]">
                    Working tree clean.
                  </p>
                ) : (
                  gitStatus.entries.map((entry) => (
                    <div
                      key={`${entry.staged}-${entry.path}`}
                      className="flex items-center justify-between gap-1 rounded-md px-2 py-1.5 text-xs hover:bg-[var(--kali-surface-alt)]"
                    >
                      <button
                        type="button"
                        onClick={() => onOpenDiff(entry.path)}
                        className="min-w-0 flex-1 truncate text-left font-mono text-[11px] text-[var(--kali-text)]"
                      >
                        <span className="mr-1.5 text-[var(--kali-warning)]">{entry.status}</span>
                        {entry.path}
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void (entry.staged
                            ? onUnstageFile(entry.path)
                            : onStageFile(entry.path))
                        }
                        title={entry.staged ? 'Unstage file' : 'Stage file'}
                        className="rounded p-1 text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface)] hover:text-[var(--kali-text)]"
                      >
                        {entry.staged ? (
                          <Minus className="h-3 w-3" />
                        ) : (
                          <Plus className="h-3 w-3" />
                        )}
                      </button>
                    </div>
                  ))
                )}
              </div>
            </>
          ) : (
            <div className="p-3 text-xs text-[var(--kali-text-faint)]">
              This workspace does not contain a Git repository.
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
