export interface DiagnosticItem {
  file: string;
  line: number;
  col?: number;
  severity: 'error' | 'warning';
  message: string;
  code?: string;
}

const SECRET_PATTERNS: Array<[RegExp, string]> = [
  [/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----/g, '[REDACTED_PRIVATE_KEY]'],
  [/\bsk-ant-[A-Za-z0-9_-]{12,}\b/g, '[REDACTED_ANTHROPIC_KEY]'],
  [/\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{16,}\b/g, '[REDACTED_API_KEY]'],
  [/\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b/g, '[REDACTED_GITHUB_TOKEN]'],
  [/\bAKIA[0-9A-Z]{16}\b/g, '[REDACTED_AWS_KEY]'],
  [/\bBearer\s+[A-Za-z0-9._-]{16,}\b/gi, 'Bearer [REDACTED_TOKEN]'],
  [/\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY)[A-Z0-9_]*)\s*=\s*(["']?)[^\s"'\n]{6,}\2/g, '$1=$2[REDACTED]$2'],
];

export function redactSecrets(input: string): { text: string; redactedCount: number } {
  if (!input) return { text: '', redactedCount: 0 };
  let out = input;
  let redactedCount = 0;
  for (const [pattern, replacement] of SECRET_PATTERNS) {
    out = out.replace(pattern, (...args) => {
      redactedCount += 1;
      // Handle capture-group replacement for KEY=VALUE form cleanly
      if (replacement.includes('$1') && args.length >= 3) {
        return `${String(args[1])}=${String(args[2])}[REDACTED]${String(args[2])}`;
      }
      return replacement;
    });
  }
  return { text: out, redactedCount };
}

export function isLocalEndpointUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false;
    const host = parsed.hostname.toLowerCase();
    return (
      host === 'localhost' ||
      host === '127.0.0.1' ||
      host === '::1' ||
      host === '[::1]' ||
      host === '0.0.0.0'
    );
  } catch {
    return false;
  }
}

export function sanitizeLinkUrl(rawUrl: string): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

export function parseDiagnostics(output: string): DiagnosticItem[] {
  if (!output) return [];
  const items: DiagnosticItem[] = [];
  const seen = new Set<string>();

  const pushItem = (item: DiagnosticItem) => {
    const key = `${item.file}:${item.line}:${item.col || 0}:${item.message}`;
    if (seen.has(key) || items.length >= 60) return;
    seen.add(key);
    items.push(item);
  };

  const lines = output.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;

    // TypeScript: path/to/file.ts(12,5): error TS2345: message
    const tsMatch = line.match(
      /^([^\s(:][^(:]*\.[a-zA-Z0-9]+)\((\d+),(\d+)\):\s*(error|warning)\s+(TS\d+):\s*(.+)$/i
    );
    if (tsMatch) {
      pushItem({
        file: tsMatch[1].replace(/\\/g, '/'),
        line: Number(tsMatch[2]),
        col: Number(tsMatch[3]),
        severity: tsMatch[4].toLowerCase() === 'warning' ? 'warning' : 'error',
        code: tsMatch[5],
        message: tsMatch[6].trim(),
      });
      continue;
    }

    // Standard compiler / ESLint: path/to/file.ts:12:5: error message OR file.py:12: message
    const unixMatch = line.match(
      /^([^\s:][^:]*\.(?:ts|tsx|js|jsx|mjs|cjs|py|css|json)):(\d+)(?::(\d+))?:\s*(?:(error|warning)\s*[:\-]?\s*)?(.+)$/i
    );
    if (unixMatch) {
      const sevText = (unixMatch[4] || '').toLowerCase();
      pushItem({
        file: unixMatch[1].replace(/\\/g, '/'),
        line: Number(unixMatch[2]),
        col: unixMatch[3] ? Number(unixMatch[3]) : undefined,
        severity: sevText === 'warning' ? 'warning' : 'error',
        message: unixMatch[5].trim(),
      });
      continue;
    }

    // Python traceback: File "src/foo.py", line 42
    const pyMatch = line.match(/^File\s+"([^"]+)",\s+line\s+(\d+)/);
    if (pyMatch) {
      const nextLine = (lines[i + 1] || '').trim();
      pushItem({
        file: pyMatch[1].replace(/\\/g, '/'),
        line: Number(pyMatch[2]),
        severity: 'error',
        message: nextLine || 'Python runtime/syntax error',
      });
    }
  }
  return items;
}
