export type SyntaxTokenKind =
  | 'plain'
  | 'comment'
  | 'string'
  | 'number'
  | 'keyword'
  | 'type'
  | 'function'
  | 'operator';

export interface SyntaxToken {
  kind: SyntaxTokenKind;
  text: string;
}

const KEYWORDS = new Set([
  'as',
  'async',
  'await',
  'break',
  'case',
  'catch',
  'class',
  'const',
  'continue',
  'def',
  'default',
  'del',
  'elif',
  'else',
  'enum',
  'except',
  'export',
  'extends',
  'false',
  'False',
  'finally',
  'for',
  'from',
  'function',
  'if',
  'implements',
  'import',
  'in',
  'interface',
  'is',
  'lambda',
  'let',
  'match',
  'new',
  'None',
  'not',
  'null',
  'or',
  'pass',
  'private',
  'public',
  'raise',
  'return',
  'self',
  'static',
  'super',
  'switch',
  'this',
  'throw',
  'true',
  'True',
  'try',
  'type',
  'typeof',
  'undefined',
  'var',
  'void',
  'while',
  'with',
  'yield',
]);

const TYPES = new Set([
  'any',
  'Array',
  'boolean',
  'bool',
  'dict',
  'float',
  'int',
  'list',
  'never',
  'number',
  'object',
  'Promise',
  'Record',
  'set',
  'str',
  'string',
  'tuple',
  'unknown',
]);

export function inferLanguageFromPath(filePath: string): string {
  const lower = filePath.toLowerCase();
  if (lower.endsWith('.py')) return 'python';
  if (lower.endsWith('.tsx') || lower.endsWith('.ts')) return 'typescript';
  if (lower.endsWith('.jsx') || lower.endsWith('.js') || lower.endsWith('.mjs')) return 'javascript';
  if (lower.endsWith('.json') || lower.endsWith('.jsonc')) return 'json';
  if (lower.endsWith('.css') || lower.endsWith('.qss')) return 'css';
  if (lower.endsWith('.md')) return 'markdown';
  if (lower.endsWith('.sh') || lower.endsWith('.bash')) return 'bash';
  return 'text';
}

export function tokenizeCodeLine(line: string, lang: string): SyntaxToken[] {
  if (!line) return [{ kind: 'plain', text: '' }];
  const tokens: SyntaxToken[] = [];
  const lowerLang = lang.toLowerCase();
  const isPythonOrShell = lowerLang === 'python' || lowerLang === 'py' || lowerLang === 'bash' || lowerLang === 'sh';

  let i = 0;
  const n = line.length;

  const push = (kind: SyntaxTokenKind, text: string) => {
    if (!text) return;
    const prev = tokens[tokens.length - 1];
    if (prev && prev.kind === kind) {
      prev.text += text;
    } else {
      tokens.push({ kind, text });
    }
  };

  while (i < n) {
    const ch = line[i];

    // Comments
    if ((isPythonOrShell && ch === '#') || (!isPythonOrShell && ch === '/' && line[i + 1] === '/')) {
      push('comment', line.slice(i));
      break;
    }
    if (!isPythonOrShell && ch === '/' && line[i + 1] === '*') {
      const end = line.indexOf('*/', i + 2);
      if (end === -1) {
        push('comment', line.slice(i));
        break;
      }
      push('comment', line.slice(i, end + 2));
      i = end + 2;
      continue;
    }

    // Strings
    if (ch === '"' || ch === "'" || ch === '`') {
      const quote = ch;
      let j = i + 1;
      while (j < n) {
        if (line[j] === '\\') {
          j += 2;
          continue;
        }
        if (line[j] === quote) {
          j += 1;
          break;
        }
        j += 1;
      }
      push('string', line.slice(i, j));
      i = j;
      continue;
    }

    // Numbers
    if (/[0-9]/.test(ch) && (i === 0 || !/[A-Za-z0-9_$]/.test(line[i - 1]))) {
      let j = i + 1;
      while (j < n && /[0-9a-fA-FxXoObB._]/.test(line[j])) j += 1;
      push('number', line.slice(i, j));
      i = j;
      continue;
    }

    // Identifiers / Keywords / Functions
    if (/[A-Za-z_$]/.test(ch)) {
      let j = i + 1;
      while (j < n && /[A-Za-z0-9_$]/.test(line[j])) j += 1;
      const word = line.slice(i, j);
      const nextChar = line[j];
      if (KEYWORDS.has(word)) {
        push('keyword', word);
      } else if (TYPES.has(word) || (/^[A-Z][A-Za-z0-9_]*$/.test(word) && word.length > 1)) {
        push('type', word);
      } else if (nextChar === '(') {
        push('function', word);
      } else {
        push('plain', word);
      }
      i = j;
      continue;
    }

    // Operators / Punctuation
    if (/[=+\-*/<>!&|?:{}()[\].,;]/.test(ch)) {
      push('operator', ch);
      i += 1;
      continue;
    }

    // Whitespace & others
    let j = i + 1;
    while (j < n && !/[#"/'`0-9A-Za-z_$=+\-*/<>!&|?:{}()[\].,;]/.test(line[j])) {
      j += 1;
    }
    push('plain', line.slice(i, j));
    i = j;
  }

  return tokens;
}

export function syntaxClassForKind(kind: SyntaxTokenKind): string {
  switch (kind) {
    case 'comment':
      return 'kali-tok-comment';
    case 'string':
      return 'kali-tok-string';
    case 'number':
      return 'kali-tok-number';
    case 'keyword':
      return 'kali-tok-keyword';
    case 'type':
      return 'kali-tok-type';
    case 'function':
      return 'kali-tok-fn';
    case 'operator':
      return 'kali-tok-op';
    default:
      return '';
  }
}
