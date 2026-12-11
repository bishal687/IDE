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
  type: 'text' | 'bold' | 'italic' | 'code';
  value: string;
}

export function tokenizeInlineMarkdown(line: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  const pattern = /(`[^`\n]+`|\*\*[^*\n]+?\*\*|\*[^*\n]+?\*)/g;
  let lastIdx = 0;
  let m: RegExpExecArray | null;
  while ((m = pattern.exec(line)) !== null) {
    if (m.index > lastIdx) {
      tokens.push({ type: 'text', value: line.slice(lastIdx, m.index) });
    }
    const raw = m[0];
    if (raw.startsWith('`') && raw.endsWith('`')) {
      tokens.push({ type: 'code', value: raw.slice(1, -1) });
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

export function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}
