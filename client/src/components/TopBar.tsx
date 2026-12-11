import { Command, Moon, Sun } from 'lucide-react';
import type { WorkspaceView } from '../types/ide';

interface TopBarProps {
  activeView: WorkspaceView;
  onSelectView: (view: WorkspaceView) => void;
  theme: 'dark' | 'light';
  onToggleTheme: () => void;
  onOpenPalette: () => void;
}

const NAV_ITEMS: Array<{ id: WorkspaceView; label: string }> = [
  { id: 'agent', label: 'Workspace' },
  { id: 'editor', label: 'Editor' },
  { id: 'models', label: 'Ollama & Kilo' },
  { id: 'history', label: 'Sessions' },
];

export function TopBar({
  activeView,
  onSelectView,
  theme,
  onToggleTheme,
  onOpenPalette,
}: TopBarProps) {
  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-8 border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-5">
      {/* Zone 1: Clean single-element brand wordmark */}
      <button
        type="button"
        onClick={() => onSelectView('agent')}
        className="font-display flex items-center gap-2.5 text-sm font-bold tracking-tight text-[var(--kali-text)] whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-[var(--kali-accent)]"
      >
        <span className="flex h-6 w-6 items-center justify-center rounded-md bg-[var(--kali-accent)] text-xs font-bold text-white">
          K
        </span>
        <span>KALI IDE</span>
      </button>

      {/* Zone 2: Clean typographic navigation links */}
      <nav className="flex items-center gap-6">
        {NAV_ITEMS.map((item) => {
          const active = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectView(item.id)}
              className={`font-display relative py-3 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                active
                  ? 'text-[var(--kali-text)]'
                  : 'text-[var(--kali-text-muted)] hover:text-[var(--kali-text)]'
              }`}
            >
              {item.label}
              {active && (
                <span className="absolute right-0 bottom-0 left-0 h-0.5 bg-[var(--kali-accent)]" />
              )}
            </button>
          );
        })}
      </nav>

      {/* Zone 3: Theme switcher + primary Command Palette action */}
      <div className="flex items-center gap-2 shrink-0">
        <button
          type="button"
          onClick={onToggleTheme}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          className="flex h-8 w-8 items-center justify-center rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] text-[var(--kali-text-muted)] transition-colors hover:bg-[var(--kali-surface-hover)] hover:text-[var(--kali-text)] shrink-0"
        >
          {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
        </button>

        <button
          type="button"
          onClick={onOpenPalette}
          className="flex items-center gap-2 rounded-md border border-[var(--kali-border)] bg-[var(--kali-surface)] px-3 py-1.5 text-xs font-medium text-[var(--kali-text)] transition-colors hover:border-[var(--kali-border-strong)] hover:bg-[var(--kali-surface-hover)] whitespace-nowrap shrink-0"
        >
          <Command className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
          <span>Command Palette</span>
          <span className="font-mono text-[11px] text-[var(--kali-text-faint)]">Ctrl+K</span>
        </button>
      </div>
    </header>
  );
}
