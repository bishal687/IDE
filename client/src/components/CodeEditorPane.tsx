import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Hash, Save, Search, Terminal, X } from 'lucide-react';
import type { AgentRole, DiagnosticItem, OpenTab } from '../types/ide';
import {
  inferLanguageFromPath,
  syntaxClassForKind,
  tokenizeCodeLine,
} from '../utils/syntax';

interface CodeEditorPaneProps {
  tabs: OpenTab[];
  activeTabPath: string | null;
  diffView: { title: string; content: string } | null;
  diagnostics?: DiagnosticItem[];
  jumpTarget?: { path: string; line: number; token: number } | null;
  onCloseDiff: () => void;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onChangeContent: (path: string, content: string) => void;
  onSaveTab: (path: string) => Promise<void>;
  onTriggerAgentAction: (
    label: string,
    code: string,
    prompt: string,
    role: AgentRole
  ) => void;
}

export function CodeEditorPane({
  tabs,
  activeTabPath,
  diffView,
  diagnostics = [],
  jumpTarget,
  onCloseDiff,
  onSelectTab,
  onCloseTab,
  onChangeContent,
  onSaveTab,
  onTriggerAgentAction,
}: CodeEditorPaneProps) {
  const [findOpen, setFindOpen] = useState(false);
  const [findQuery, setFindQuery] = useState('');
  const [replaceQuery, setReplaceQuery] = useState('');
  const [gotoOpen, setGotoOpen] = useState(false);
  const [gotoInput, setGotoInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [cursorInfo, setCursorInfo] = useState({ line: 1, col: 1 });
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const highlightPreRef = useRef<HTMLPreElement | null>(null);
  const gutterRef = useRef<HTMLDivElement | null>(null);

  const activeTab = tabs.find((t) => t.path === activeTabPath) ?? null;
  const isDirty = activeTab ? activeTab.content !== activeTab.savedContent : false;
  const lines = useMemo(() => (activeTab ? activeTab.content.split('\n') : []), [activeTab]);
  const activeLang = useMemo(
    () => (activeTab ? inferLanguageFromPath(activeTab.path) : 'text'),
    [activeTab]
  );

  const fileDiagnostics = useMemo(() => {
    if (!activeTab || diagnostics.length === 0) return [];
    return diagnostics.filter(
      (d) => d.file === activeTab.path || activeTab.path.endsWith(`/${d.file}`) || d.file.endsWith(`/${activeTab.path}`)
    );
  }, [activeTab, diagnostics]);

  const diagnosticLineSet = useMemo(() => {
    const s = new Set<number>();
    for (const d of fileDiagnostics) s.add(d.line);
    return s;
  }, [fileDiagnostics]);

  const syncScroll = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    if (highlightPreRef.current) {
      highlightPreRef.current.scrollTop = el.scrollTop;
      highlightPreRef.current.scrollLeft = el.scrollLeft;
    }
    if (gutterRef.current) {
      gutterRef.current.scrollTop = el.scrollTop;
    }
  }, []);

  const jumpToLineNumber = useCallback(
    (lineNum: number) => {
      if (!activeTab) return;
      const target = Math.max(1, Math.min(lines.length, lineNum));
      let offset = 0;
      for (let i = 0; i < target - 1; i++) {
        offset += (lines[i]?.length ?? 0) + 1;
      }
      setCursorInfo({ line: target, col: 1 });
      window.requestAnimationFrame(() => {
        const el = textareaRef.current;
        if (!el) return;
        el.focus();
        el.setSelectionRange(offset, offset);
        const lineHeight = 20;
        el.scrollTop = Math.max(0, (target - 4) * lineHeight);
        syncScroll();
      });
    },
    [activeTab, lines, syncScroll]
  );

  useEffect(() => {
    if (!jumpTarget || !activeTab || activeTab.path !== jumpTarget.path) return;
    jumpToLineNumber(jumpTarget.line);
  }, [jumpTarget, activeTab, jumpToLineNumber]);

  const highlightedLines = useMemo(() => {
    if (!activeTab) return [];
    const capped = lines.length > 2500 ? lines.slice(0, 2500) : lines;
    return capped.map((ln) => tokenizeCodeLine(ln, activeLang));
  }, [activeTab, lines, activeLang]);

  const handleSave = async () => {
    if (!activeTab || saving) return;
    setSaving(true);
    try {
      await onSaveTab(activeTab.path);
    } finally {
      setSaving(false);
    }
  };

  const getSelectionOrAll = (): string => {
    if (!activeTab) return '';
    const el = textareaRef.current;
    if (el && el.selectionStart !== el.selectionEnd) {
      return activeTab.content.slice(el.selectionStart, el.selectionEnd);
    }
    return activeTab.content.slice(0, 16000);
  };

  const updateCursor = () => {
    const el = textareaRef.current;
    if (!el) return;
    const before = el.value.slice(0, el.selectionStart);
    const split = before.split('\n');
    setCursorInfo({ line: split.length, col: split[split.length - 1].length + 1 });
  };

  const handleReplaceAll = () => {
    if (!activeTab || !findQuery) return;
    onChangeContent(activeTab.path, activeTab.content.split(findQuery).join(replaceQuery));
  };

  const matchCount =
    activeTab && findQuery
      ? activeTab.content.split(findQuery).length - 1
      : 0;

  if (diffView) {
    return (
      <main className="flex min-w-0 flex-1 flex-col bg-[var(--kali-editor-bg)]">
        <div className="kali-panel-3d flex h-10 shrink-0 items-center justify-between border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-4">
          <div className="flex items-center gap-2 text-xs font-medium text-[var(--kali-text)]">
            <span className="font-mono">{diffView.title}</span>
            <span className="text-[var(--kali-text-faint)]">·</span>
            <span className="text-[var(--kali-text-muted)]">Unified Git Diff</span>
          </div>
          <button
            type="button"
            onClick={onCloseDiff}
            className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs text-[var(--kali-text-muted)] hover:text-[var(--kali-text)] whitespace-nowrap"
          >
            Back to Editor
          </button>
        </div>
        <div className="kali-well-3d flex-1 overflow-auto p-4 font-mono text-xs leading-5">
          {diffView.content.trim() ? (
            diffView.content.split('\n').map((ln, idx) => {
              const cls = ln.startsWith('+') && !ln.startsWith('+++')
                ? 'bg-[var(--kali-success)]/12 text-[var(--kali-success)]'
                : ln.startsWith('-') && !ln.startsWith('---')
                ? 'bg-[var(--kali-error)]/12 text-[var(--kali-error)]'
                : ln.startsWith('@@')
                ? 'text-[var(--kali-accent-soft)] font-semibold'
                : 'text-[var(--kali-text-muted)]';
              return (
                <div key={idx} className={`whitespace-pre px-2 py-0.5 ${cls}`}>
                  {ln || ' '}
                </div>
              );
            })
          ) : (
            <p className="text-[var(--kali-text-faint)]">No unstaged or staged diff for this path.</p>
          )}
        </div>
      </main>
    );
  }

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-[var(--kali-editor-bg)]">
      {/* Editor tab strip + contextual AI actions */}
      <div className="kali-panel-3d flex h-10 shrink-0 items-center justify-between border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-2">
        <div className="flex min-w-0 items-center gap-1 overflow-x-auto">
          {tabs.map((tab) => {
            const active = tab.path === activeTabPath;
            const dirty = tab.content !== tab.savedContent;
            return (
              <div
                key={tab.path}
                className={`flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs whitespace-nowrap shrink-0 transition-colors ${
                  active
                    ? 'border-[var(--kali-accent)] bg-[var(--kali-editor-bg)] font-medium text-[var(--kali-text)]'
                    : 'border-transparent text-[var(--kali-text-muted)] hover:bg-[var(--kali-surface-alt)] hover:text-[var(--kali-text)]'
                }`}
              >
                <button type="button" onClick={() => onSelectTab(tab.path)}>
                  {dirty ? `● ${tab.name}` : tab.name}
                </button>
                <button
                  type="button"
                  onClick={() => onCloseTab(tab.path)}
                  className="rounded p-0.5 text-[var(--kali-text-faint)] hover:bg-[var(--kali-surface-hover)] hover:text-[var(--kali-text)]"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            );
          })}
        </div>

        {activeTab && (
          <div className="flex items-center gap-1.5 pl-2 shrink-0">
            <button
              type="button"
              onClick={() => setGotoOpen((v) => !v)}
              title="Go to Line (Ctrl+G)"
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
            >
              <Hash className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setFindOpen((v) => !v)}
              title="Find & Replace (Ctrl+F)"
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] p-1.5 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
            >
              <Search className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              disabled={!isDirty || saving}
              onClick={() => void handleSave()}
              title="Save file (Ctrl+S)"
              className={`flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap disabled:opacity-45 ${
                isDirty
                  ? 'kali-btn-primary-3d text-white'
                  : 'border border-[var(--kali-border)] bg-[var(--kali-surface)] text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]'
              }`}
            >
              <Save className="h-3 w-3" />
              <span>{saving ? 'Saving...' : 'Save'}</span>
            </button>
            <span className="mx-1 text-[var(--kali-border-strong)]">|</span>
            <button
              type="button"
              onClick={() =>
                onTriggerAgentAction(
                  activeTab.name,
                  getSelectionOrAll(),
                  `Explain how \`${activeTab.name}\` works, including its inputs, outputs, and key control flow.`,
                  'code'
                )
              }
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)] whitespace-nowrap"
            >
              Explain
            </button>
            <button
              type="button"
              onClick={() =>
                onTriggerAgentAction(
                  activeTab.name,
                  getSelectionOrAll(),
                  `Refactor \`${activeTab.name}\` to improve clarity, error handling, and modularity while preserving exact interfaces.`,
                  'code'
                )
              }
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)] whitespace-nowrap"
            >
              Refactor
            </button>
            <button
              type="button"
              onClick={() =>
                onTriggerAgentAction(
                  activeTab.name,
                  getSelectionOrAll(),
                  `Audit \`${activeTab.name}\` for bugs, edge cases, security issues, and improvements.`,
                  'code_review'
                )
              }
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)] whitespace-nowrap"
            >
              Review
            </button>
            <button
              type="button"
              onClick={() =>
                onTriggerAgentAction(
                  activeTab.name,
                  getSelectionOrAll(),
                  `Generate clear docstrings and module documentation for \`${activeTab.name}\`.`,
                  'documentation'
                )
              }
              className="rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)] whitespace-nowrap"
            >
              Docs
            </button>
          </div>
        )}
      </div>

      {/* Breadcrumb bar */}
      {activeTab && (
        <div className="flex h-7 shrink-0 items-center justify-between border-b border-[var(--kali-border)] bg-[var(--kali-bg)] px-3 text-[11px] font-mono text-[var(--kali-text-muted)]">
          <div className="truncate">
            {activeTab.path.split('/').map((part, idx, arr) => (
              <span key={`${part}-${idx}`}>
                <span className={idx === arr.length - 1 ? 'text-[var(--kali-text)]' : ''}>
                  {part}
                </span>
                {idx < arr.length - 1 && (
                  <span className="mx-1.5 text-[var(--kali-text-faint)]">/</span>
                )}
              </span>
            ))}
          </div>
          {fileDiagnostics.length > 0 && (
            <button
              type="button"
              onClick={() => jumpToLineNumber(fileDiagnostics[0].line)}
              className="flex items-center gap-1 text-[var(--kali-warning)] hover:underline whitespace-nowrap shrink-0"
            >
              <AlertTriangle className="h-3 w-3" />
              <span>{fileDiagnostics.length} diagnostic(s)</span>
            </button>
          )}
        </div>
      )}

      {/* Optional Go to Line bar */}
      {gotoOpen && activeTab && (
        <div className="flex items-center gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-3 py-1.5">
          <span className="text-xs text-[var(--kali-text-muted)]">Go to line:</span>
          <input
            autoFocus
            type="number"
            min={1}
            max={lines.length}
            value={gotoInput}
            onChange={(e) => setGotoInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                const n = Number(gotoInput);
                if (Number.isFinite(n) && n >= 1) {
                  jumpToLineNumber(n);
                  setGotoOpen(false);
                }
              } else if (e.key === 'Escape') {
                setGotoOpen(false);
              }
            }}
            placeholder={`1 - ${lines.length}`}
            className="w-28 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-0.5 font-mono text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
          />
          <button
            type="button"
            onClick={() => {
              const n = Number(gotoInput);
              if (Number.isFinite(n) && n >= 1) {
                jumpToLineNumber(n);
                setGotoOpen(false);
              }
            }}
            className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-0.5 text-xs text-[var(--kali-text)]"
          >
            Jump
          </button>
          <button
            type="button"
            onClick={() => setGotoOpen(false)}
            className="ml-auto rounded p-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Optional Find & Replace bar */}
      {findOpen && activeTab && (
        <div className="flex flex-wrap items-center gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-3 py-2">
          <input
            value={findQuery}
            onChange={(e) => setFindQuery(e.target.value)}
            placeholder="Find..."
            className="w-48 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
          />
          <input
            value={replaceQuery}
            onChange={(e) => setReplaceQuery(e.target.value)}
            placeholder="Replace with..."
            className="w-48 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs text-[var(--kali-text)] outline-none focus:border-[var(--kali-accent)]"
          />
          <button
            type="button"
            onClick={handleReplaceAll}
            className="rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2.5 py-1 text-xs font-medium text-[var(--kali-text)] hover:bg-[var(--kali-surface-hover)]"
          >
            Replace All
          </button>
          <span className="font-mono text-xs tabular-nums text-[var(--kali-text-muted)]">
            {findQuery ? `${matchCount} match${matchCount === 1 ? '' : 'es'}` : ''}
          </span>
          <button
            type="button"
            onClick={() => setFindOpen(false)}
            className="ml-auto rounded p-1 text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Diagnostics Strip for Active File */}
      {activeTab && fileDiagnostics.length > 0 && (
        <div className="flex items-center justify-between gap-2 border-b border-[var(--kali-border)] bg-[var(--kali-warning)]/10 px-3 py-1.5 text-xs">
          <button
            type="button"
            onClick={() => jumpToLineNumber(fileDiagnostics[0].line)}
            className="min-w-0 flex-1 truncate text-left font-mono text-[11px] text-[var(--kali-text)] hover:underline"
          >
            Ln {fileDiagnostics[0].line}:{fileDiagnostics[0].col ?? 1} — {fileDiagnostics[0].message}
          </button>
          <button
            type="button"
            onClick={() =>
              onTriggerAgentAction(
                `${activeTab.name} diagnostics`,
                fileDiagnostics
                  .map((d) => `${d.file}:${d.line}:${d.col ?? 1} [${d.code || d.severity}] ${d.message}`)
                  .join('\n'),
                `Fix the reported diagnostics in \`${activeTab.path}\` cleanly without breaking existing functionality.`,
                'code'
              )
            }
            className="shrink-0 rounded border border-[var(--kali-border)] bg-[var(--kali-surface)] px-2 py-0.5 text-[11px] font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)]"
          >
            Fix with AI
          </button>
        </div>
      )}

      {/* Editor Surface with synchronized syntax highlight overlay */}
      {activeTab ? (
        <>
          <div className="kali-well-3d relative flex min-h-0 flex-1 overflow-hidden bg-[var(--kali-editor-bg)] font-mono text-xs leading-5">
            <div
              ref={gutterRef}
              className="w-12 shrink-0 select-none overflow-hidden border-r border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-2.5 py-3 text-right font-mono tabular-nums"
            >
              {lines.map((_, i) => {
                const lnNum = i + 1;
                const hasDiag = diagnosticLineSet.has(lnNum);
                return (
                  <div
                    key={i}
                    className={
                      hasDiag
                        ? 'font-semibold text-[var(--kali-error)]'
                        : lnNum === cursorInfo.line
                        ? 'font-semibold text-[var(--kali-text)]'
                        : 'text-[var(--kali-text-faint)]'
                    }
                  >
                    {lnNum}
                  </div>
                );
              })}
            </div>

            <div className="relative min-w-0 flex-1 overflow-hidden">
              {/* Syntax-highlighted mirror layer */}
              <pre
                ref={highlightPreRef}
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 m-0 overflow-hidden whitespace-pre p-3 font-mono text-xs leading-5 text-[var(--kali-text)]"
              >
                {lines.map((rawLine, idx) => {
                  const isActiveLine = idx + 1 === cursorInfo.line;
                  const toks = highlightedLines[idx];
                  return (
                    <div
                      key={idx}
                      className={isActiveLine ? 'bg-[var(--kali-current-line)]' : undefined}
                    >
                      {toks ? (
                        toks.map((tok, tIdx) => {
                          const cls = syntaxClassForKind(tok.kind);
                          return cls ? (
                            <span key={tIdx} className={cls}>
                              {tok.text}
                            </span>
                          ) : (
                            <span key={tIdx}>{tok.text}</span>
                          );
                        })
                      ) : (
                        <span>{rawLine}</span>
                      )}
                      {rawLine.length === 0 ? '\u200b' : null}
                    </div>
                  );
                })}
              </pre>

              {/* Editable textarea layer */}
              <textarea
                ref={textareaRef}
                value={activeTab.content}
                onChange={(e) => onChangeContent(activeTab.path, e.target.value)}
                onScroll={syncScroll}
                onClick={updateCursor}
                onKeyUp={updateCursor}
                onKeyDown={(e) => {
                  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
                    e.preventDefault();
                    void handleSave();
                  } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'f') {
                    e.preventDefault();
                    setFindOpen(true);
                  } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'g') {
                    e.preventDefault();
                    setGotoOpen(true);
                  } else if (e.key === 'Tab' && !e.shiftKey) {
                    e.preventDefault();
                    const el = e.currentTarget;
                    const start = el.selectionStart;
                    const end = el.selectionEnd;
                    const indent = activeLang === 'python' ? '    ' : '  ';
                    const updated =
                      activeTab.content.slice(0, start) +
                      indent +
                      activeTab.content.slice(end);
                    onChangeContent(activeTab.path, updated);
                    window.requestAnimationFrame(() => {
                      if (textareaRef.current) {
                        textareaRef.current.selectionStart = start + indent.length;
                        textareaRef.current.selectionEnd = start + indent.length;
                      }
                    });
                  }
                }}
                spellCheck={false}
                wrap="off"
                className="relative z-10 h-full w-full resize-none overflow-auto bg-transparent p-3 font-mono text-xs leading-5 text-transparent caret-[var(--kali-text)] selection:bg-[var(--kali-selection)]/60 outline-none"
              />
            </div>
          </div>
          <div className="flex h-7 shrink-0 items-center justify-between border-t border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-4 text-[11px] text-[var(--kali-text-muted)]">
            <span className="truncate font-mono">{activeTab.path}</span>
            <span className="font-mono tabular-nums">
              {activeLang} · Ln {cursorInfo.line}, Col {cursorInfo.col} · {lines.length} lines
              {isDirty ? ' · Unsaved' : ' · Saved'}
            </span>
          </div>
        </>
      ) : (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
          <Terminal className="h-6 w-6 text-[var(--kali-text-faint)]" />
          <p className="text-sm font-medium text-[var(--kali-text)]">No file open</p>
          <p className="text-xs text-[var(--kali-text-muted)]">
            Select a file from the left explorer or press Ctrl+K to quick-open.
          </p>
        </div>
      )}
    </main>
  );
}
