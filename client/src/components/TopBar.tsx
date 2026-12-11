import { Command, Monitor, Moon, PanelRight, Sun } from 'lucide-react';
import type { ThemeMode, WorkspaceView } from '../types/ide';

interface TopBarProps {
  activeView: WorkspaceView;
  onSelectView: (view: WorkspaceView) => void;
  theme: ThemeMode;
  onToggleTheme: () => void;
  onOpenPalette: () => void;
  inspectorOpen?: boolean;
  onToggleInspector?: () => void;
}

const NAV_ITEMS: Array<{ id: WorkspaceView; label: string }> = [
  { id: 'agent', label: 'Workspace' },
  { id: 'editor', label: 'Editor' },
  { id: 'spatial', label: '3D Spatial' },
  { id: 'models', label: 'Ollama & Kilo' },
  { id: 'history', label: 'Sessions' },
];

export function TopBar({
  activeView,
  onSelectView,
  theme,
  onToggleTheme,
  onOpenPalette,
  inspectorOpen,
  onToggleInspector,
}: TopBarProps) {
  const themeTitle =
    theme === 'dark'
      ? 'Theme: Dark (click for Light)'
      : theme === 'light'
      ? 'Theme: Light (click for System)'
      : 'Theme: System (click for Dark)';

  return (
    <header className="kali-panel-3d relative z-20 flex h-12 shrink-0 items-center justify-between gap-6 border-b border-[var(--kali-border)] bg-[var(--kali-sidebar)] px-5">
      {/* Zone 1: Clean single-element brand wordmark */}
      <button
        type="button"
        onClick={() => onSelectView('agent')}
        className="font-display flex items-center gap-2.5 text-sm font-bold tracking-tight text-[var(--kali-text)] whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-[var(--kali-accent)]"
      >
        <span className="kali-btn-primary-3d flex h-6 w-6 items-center justify-center rounded-md text-xs font-bold text-white">
          K
        </span>
        <span>KALI IDE</span>
      </button>

      {/* Zone 2: Clean typographic navigation links */}
      <nav className="flex items-center gap-6 overflow-x-auto">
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

      {/* Zone 3: Context toggle + 3-way Theme switcher + Command Palette */}
      <div className="flex items-center gap-2 shrink-0">
        {activeView === 'agent' && onToggleInspector && (
          <button
            type="button"
            onClick={onToggleInspector}
            title={inspectorOpen ? 'Hide Context & Checks panel' : 'Show Context & Checks panel'}
            className={`kali-card-3d flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium whitespace-nowrap shrink-0 ${
              inspectorOpen
                ? 'border-[var(--kali-accent)] text-[var(--kali-text)]'
                : 'border-[var(--kali-border)] text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)]'
            }`}
          >
            <PanelRight className="h-3.5 w-3.5" />
            <span>Context</span>
          </button>
        )}

        <button
          type="button"
          onClick={onToggleTheme}
          title={themeTitle}
          className="kali-card-3d flex h-8 w-8 items-center justify-center rounded-md border border-[var(--kali-border)] text-[var(--kali-text-muted)] hover:border-[var(--kali-border-strong)] hover:text-[var(--kali-text)] shrink-0"
        >
          {theme === 'dark' ? (
            <Moon className="h-3.5 w-3.5" />
          ) : theme === 'light' ? (
            <Sun className="h-3.5 w-3.5" />
          ) : (
            <Monitor className="h-3.5 w-3.5" />
          )}
        </button>

        <button
          type="button"
          onClick={onOpenPalette}
          className="kali-card-3d flex items-center gap-2 rounded-md border border-[var(--kali-border)] px-3 py-1.5 text-xs font-medium text-[var(--kali-text)] hover:border-[var(--kali-border-strong)] whitespace-nowrap shrink-0"
        >
          <Command className="h-3.5 w-3.5 text-[var(--kali-text-muted)]" />
          <span>Command Palette</span>
          <span className="font-mono text-[11px] text-[var(--kali-text-faint)]">Ctrl+K</span>
        </button>
      </div>
    </header>
  );
}
