import { sanitizeLinkUrl } from './workspaceSecurity';

export interface MarkdownSegment {
  kind: 'prose' | 'code';
  lang: string;
  content: string;
}

export function splitMarkdownSegments(text: string): MarkdownSegment[] {
  if (!text) return [];
  const segments: MarkdownSegment[] = [];
  const regex = /```([^\n`]*)\n([\s\S]*?)(?:\n```|$)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      const prose = text.slice(lastIndex, match.index).trim();
      if (prose) segments.push({ kind: 'prose', lang: '', content: prose });
    }
    segments.push({
      kind: 'code',
      lang: match[1].trim() || 'code',
      content: match[2].replace(/\n```$/, ''),
    });
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    const tail = text.slice(lastIndex).trim();
    if (tail) segments.push({ kind: 'prose', lang: '', content: tail });
  }
  return segments;
}

export interface InlineToken {
  type: 'text' | 'bold' | 'italic' | 'code' | 'link';
  value: string;
  href?: string;
}

export function tokenizeInlineMarkdown(line: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  const pattern = /(`[^`\n]+`|\[[^\]]+\]\([^)\s]+\)|\*\*[^*\n]+?\*\*|\*[^*\n]+?\*)/g;
  let lastIdx = 0;
  let m: RegExpExecArray | null;
  while ((m = pattern.exec(line)) !== null) {
    if (m.index > lastIdx) {
      tokens.push({ type: 'text', value: line.slice(lastIdx, m.index) });
    }
    const raw = m[0];
    if (raw.startsWith('`') && raw.endsWith('`')) {
      tokens.push({ type: 'code', value: raw.slice(1, -1) });
    } else if (raw.startsWith('[')) {
      const linkMatch = raw.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/);
      if (linkMatch) {
        const safeHref = sanitizeLinkUrl(linkMatch[2]);
        if (safeHref) {
          tokens.push({ type: 'link', value: linkMatch[1], href: safeHref });
        } else {
          tokens.push({ type: 'text', value: linkMatch[1] });
        }
      } else {
        tokens.push({ type: 'text', value: raw });
      }
    } else if (raw.startsWith('**') && raw.endsWith('**')) {
      tokens.push({ type: 'bold', value: raw.slice(2, -2) });
    } else if (raw.startsWith('*') && raw.endsWith('*')) {
      tokens.push({ type: 'italic', value: raw.slice(1, -1) });
    }
    lastIdx = pattern.lastIndex;
  }
  if (lastIdx < line.length) {
    tokens.push({ type: 'text', value: line.slice(lastIdx) });
  }
  return tokens;
}

export type ProseBlockNode =
  | { kind: 'spacer' }
  | { kind: 'heading'; level: number; content: string }
  | { kind: 'bullet'; content: string }
  | { kind: 'numbered'; num: string; content: string }
  | { kind: 'table'; headers: string[]; rows: string[][] }
  | { kind: 'paragraph'; content: string };

function parseTableCells(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((c) => c.trim());
}

function isTableSeparatorRow(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('-')) return false;
  const cells = parseTableCells(trimmed);
  return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
}

export function parseProseBlocks(text: string): ProseBlockNode[] {
  const lines = text.split('\n');
  const blocks: ProseBlockNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i].trimEnd();

    // Check for pipe table
    if (
      line.includes('|') &&
      i + 1 < lines.length &&
      lines[i + 1].includes('|') &&
      isTableSeparatorRow(lines[i + 1])
    ) {
      const headers = parseTableCells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length) {
        const rowLine = lines[i].trim();
        if (!rowLine || !rowLine.includes('|')) break;
        rows.push(parseTableCells(rowLine));
        i++;
      }
      blocks.push({ kind: 'table', headers, rows });
      continue;
    }

    if (!line.trim()) {
      blocks.push({ kind: 'spacer' });
      i++;
      continue;
    }

    const headingMatch = line.match(/^(#{1,3})\s+(.+)$/);
    if (headingMatch) {
      blocks.push({
        kind: 'heading',
        level: headingMatch[1].length,
        content: headingMatch[2],
      });
      i++;
      continue;
    }

    const bulletMatch = line.match(/^\s*[-*]\s+(.+)$/);
    if (bulletMatch) {
      blocks.push({ kind: 'bullet', content: bulletMatch[1] });
      i++;
      continue;
    }

    const numMatch = line.match(/^\s*(\d+\.)\s+(.+)$/);
    if (numMatch) {
      blocks.push({ kind: 'numbered', num: numMatch[1], content: numMatch[2] });
      i++;
      continue;
    }

    blocks.push({ kind: 'paragraph', content: line });
    i++;
  }

  return blocks;
}

export function estimateTokens(text: string): number {
  if (!text) return 0;
  return Math.max(1, Math.ceil(text.length / 4));
}

export function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}
