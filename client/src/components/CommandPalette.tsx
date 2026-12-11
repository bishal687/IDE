import { useEffect, useMemo, useState } from 'react';
import { FileCode2, Search, Terminal, X } from 'lucide-react';
import type { TreeEntry } from '../types/ide';

export interface PaletteCommand {
  id: string;
  label: string;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  tree: TreeEntry[];
  commands: PaletteCommand[];
  onOpenFile: (path: string) => void;
}

function flattenFiles(nodes: TreeEntry[]): string[] {
  const out: string[] = [];
  for (const n of nodes) {
    if (n.type === 'file') out.push(n.path);
    else if (n.children) out.push(...flattenFiles(n.children));
  }
  return out;
}

export function CommandPalette({
  open,
  onClose,
  tree,
  commands,
  onOpenFile,
}: CommandPaletteProps) {
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (open) setQuery('');
  }, [open]);

  const files = useMemo(() => flattenFiles(tree), [tree]);

  const filteredCommands = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands.slice(0, 8);
    return commands.filter((c) => c.label.toLowerCase().includes(q)).slice(0, 8);
  }, [commands, query]);

  const filteredFiles = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return files.slice(0, 8);
    return files.filter((f) => f.toLowerCase().includes(q)).slice(0, 12);
  }, [files, query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/55 pt-20 px-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-xl border border-[var(--kali-border-strong)] bg-[var(--kali-surface)] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-[var(--kali-border)] px-4 py-3">
          <Search className="h-4 w-4 text-[var(--kali-text-faint)]" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') onClose();
              if (e.key === 'Enter') {
                if (filteredCommands[0]) {
                  filteredCommands[0].run();
                  onClose();
                } else if (filteredFiles[0]) {
                  onOpenFile(filteredFiles[0]);
                  onClose();
                }
              }
            }}
            placeholder="Search commands or workspace files..."
            className="w-full bg-transparent text-sm text-[var(--kali-text)] outline-none placeholder:text-[var(--kali-text-faint)]"
          />
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-[var(--kali-text-faint)] hover:text-[var(--kali-text)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-96 overflow-y-auto p-2 space-y-3">
          {filteredCommands.length > 0 && (
            <div>
              <div className="px-2.5 py-1 text-[11px] font-medium text-[var(--kali-text-faint)]">
                Commands
              </div>
              {filteredCommands.map((cmd) => (
                <button
                  key={cmd.id}
                  type="button"
                  onClick={() => {
                    cmd.run();
                    onClose();
                  }}
                  className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium text-[var(--kali-text)] hover:bg-[var(--kali-selection)]"
                >
                  <Terminal className="h-3.5 w-3.5 text-[var(--kali-accent-soft)]" />
                  <span>{cmd.label}</span>
                </button>
              ))}
            </div>
          )}

          {filteredFiles.length > 0 && (
            <div>
              <div className="px-2.5 py-1 text-[11px] font-medium text-[var(--kali-text-faint)]">
                Files
              </div>
              {filteredFiles.map((filePath) => (
                <button
                  key={filePath}
                  type="button"
                  onClick={() => {
                    onOpenFile(filePath);
                    onClose();
                  }}
                  className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left font-mono text-xs text-[var(--kali-text-muted)] hover:bg-[var(--kali-selection)] hover:text-[var(--kali-text)]"
                >
                  <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--kali-text-faint)]" />
                  <span className="truncate">{filePath}</span>
                </button>
              ))}
            </div>
          )}

          {filteredCommands.length === 0 && filteredFiles.length === 0 && (
            <p className="px-3 py-4 text-center text-xs text-[var(--kali-text-faint)]">
              No matching commands or files.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
