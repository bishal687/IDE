import test from 'node:test';
import assert from 'node:assert/strict';
import {
  redactSecrets,
  isLocalEndpointUrl,
  sanitizeLinkUrl,
  parseDiagnostics,
} from '../client/src/utils/workspaceSecurity.ts';
import {
  tokenizeInlineMarkdown,
  parseProseBlocks,
  estimateTokens,
} from '../client/src/utils/markdown.ts';

test('redactSecrets masks API keys, bearer tokens, and ENV assignments', () => {
  const raw = [
    'OPENAI_API_KEY=sk-proj-1234567890abcdefghij',
    'Authorization: Bearer super_secret_bearer_token_9988',
    'token: ghp_abcdefghijklmnopqrstuvwxyz123456',
  ].join('\n');

  const res = redactSecrets(raw);
  assert.ok(res.redactedCount >= 3);
  assert.ok(!res.text.includes('1234567890abcdefghij'));
  assert.ok(!res.text.includes('super_secret_bearer_token_9988'));
  assert.ok(!res.text.includes('ghp_abcdefghijklmnopqrstuvwxyz123456'));
});

test('isLocalEndpointUrl accepts loopback endpoints and rejects remote hosts', () => {
  assert.equal(isLocalEndpointUrl('http://127.0.0.1:11434'), true);
  assert.equal(isLocalEndpointUrl('http://localhost:11434/v1'), true);
  assert.equal(isLocalEndpointUrl('https://ollama.example.com:11434'), false);
  assert.equal(isLocalEndpointUrl('javascript:alert(1)'), false);
});

test('sanitizeLinkUrl blocks javascript/data URIs and allows https', () => {
  assert.equal(sanitizeLinkUrl('https://kilocode.ai/docs'), 'https://kilocode.ai/docs');
  assert.equal(sanitizeLinkUrl('javascript:alert(1)'), null);
  assert.equal(sanitizeLinkUrl('data:text/html,<script>'), null);
});

test('parseDiagnostics parses TypeScript, ESLint/Unix, and Python tracebacks', () => {
  const sample = [
    'src/App.tsx(42,10): error TS2345: Argument of type string is not assignable',
    'server.ts:120:5: warning Unused local variable',
    'File "src/aura/agent/runtime.py", line 389',
    'SyntaxError: expected colon',
  ].join('\n');

  const diags = parseDiagnostics(sample);
  assert.equal(diags.length, 3);
  assert.deepEqual(diags[0], {
    file: 'src/App.tsx',
    line: 42,
    col: 10,
    severity: 'error',
    code: 'TS2345',
    message: 'Argument of type string is not assignable',
  });
  assert.equal(diags[1].severity, 'warning');
  assert.equal(diags[2].file, 'src/aura/agent/runtime.py');
  assert.equal(diags[2].line, 389);
});

test('parseProseBlocks handles pipe tables and tokenizeInlineMarkdown sanitizes links', () => {
  const md = [
    '# Summary',
    '',
    '| Mode | Target |',
    '| --- | --- |',
    '| Local | Ollama |',
    '| Agent | Kilo |',
  ].join('\n');

  const blocks = parseProseBlocks(md);
  const table = blocks.find((b) => b.kind === 'table');
  assert.ok(table && table.kind === 'table');
  assert.deepEqual(table.headers, ['Mode', 'Target']);
  assert.deepEqual(table.rows, [
    ['Local', 'Ollama'],
    ['Agent', 'Kilo'],
  ]);

  const tokens = tokenizeInlineMarkdown('Click [safe](https://ollama.com) and [xss](javascript:alert(1))');
  const linkTokens = tokens.filter((t) => t.type === 'link');
  assert.equal(linkTokens.length, 1);
  assert.equal(linkTokens[0].value, 'safe');
  assert.equal(linkTokens[0].href, 'https://ollama.com/');
  assert.ok(estimateTokens('12345678') === 2);
});
