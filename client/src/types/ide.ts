export type WorkspaceView = 'agent' | 'editor' | 'spatial' | 'models' | 'history';
export type SidebarTab = 'files' | 'search' | 'git';
export type ChatBackend = 'ollama' | 'kilo';
export type AgentMode = 'code' | 'plan' | 'ask' | 'debug';
export type AgentRole =
  | 'code'
  | 'architect'
  | 'orchestrator'
  | 'code_review'
  | 'documentation';
export type PermissionMode = 'supervised' | 'trusted' | 'autonomous';

export type ModelRoleKey =
  | 'coding_agent'
  | 'fast_assistant'
  | 'code_review'
  | 'prompt_enhancement'
  | 'documentation';

export type RoleModelsMap = Partial<Record<ModelRoleKey, string>>;

export interface TreeEntry {
  name: string;
  path: string;
  type: 'dir' | 'file';
  size?: number;
  children?: TreeEntry[];
}

export interface SearchHit {
  path: string;
  line: number;
  text: string;
}

export interface OpenTab {
  path: string;
  name: string;
  content: string;
  savedContent: string;
}

export interface GitStatusEntry {
  status: string;
  path: string;
  staged: boolean;
}

export interface GitStatusState {
  isRepo: boolean;
  branch: string | null;
  entries: GitStatusEntry[];
}

export interface OllamaModel {
  name?: string;
  model?: string;
  size?: number;
  modified_at?: string;
  details?: {
    family?: string;
    quantization_level?: string;
    parameter_size?: string;
  };
}

export interface RunningModel {
  name?: string;
  model?: string;
  size?: number;
  size_vram?: number;
  expires_at?: string;
}

export interface OllamaStatus {
  reachable: boolean;
  baseUrl: string;
  version: string | null;
  models: OllamaModel[];
  runningModels: RunningModel[];
  error?: string;
}

export interface HardwareSnapshot {
  os: string;
  cpu: string;
  cpuCores: number | null;
  ramTotalBytes: number | null;
  ramFreeBytes: number | null;
  diskFreeBytes: number | null;
  gpus: Array<{ name: string; vramBytes: number | null; vendor: string }>;
  gpuName: string;
  gpuVramBytes: number | null;
  acceleration: string;
  notes: string[];
}

export interface CatalogModelProfile {
  id: string;
  label: string;
  family: string;
  parameterBillions: number;
  diskGb: number;
  ramGbMin: number;
  vramGbMin: number;
  contextLength: number;
  outputLimit: number;
  toolCalling: 'candidate' | 'limited' | 'none';
  intendedUse: string;
  notes: string;
  recommendedRoles: ModelRoleKey[];
  default?: boolean;
  fitStatus: 'compatible' | 'unknown' | 'too_heavy';
  fitReasons: string[];
  installed: boolean;
}

export interface ToolValidationRecord {
  ok: boolean;
  model: string;
  sawToolCall: boolean;
  toolName: string;
  argumentsValid: boolean;
  latencyMs: number;
  error?: string;
  checkedAt: string;
}

export interface KiloRule {
  scope: string;
  name: string;
  path: string;
  relPath: string;
  preview: string;
  content: string;
}

export interface KiloMcpServer {
  scope: 'project' | 'global';
  name: string;
  type: string;
  target: string;
  enabled: boolean;
}

export interface KiloStatus {
  configured: boolean;
  configPath: string | null;
  globalPath?: string;
  projectPath?: string;
  globalIsJsonc?: boolean;
  projectIsJsonc?: boolean;
  defaultModel: string | null;
  mcpServers: KiloMcpServer[];
  rules: KiloRule[];
  cli?: {
    installed: boolean;
    version: string | null;
    authStatus: string;
    acpSupported?: boolean;
    models: string[];
    freeModels?: string[];
    ollamaModels?: string[];
    otherModels?: string[];
  };
}

export interface ToolCardItem {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  status: 'running' | 'done' | 'fail' | 'pending_approval';
  output?: string;
  modifiedPath?: string;
  diff?: string;
  durationMs?: number;
}

export interface BackupSnapshot {
  path: string;
  existed: boolean;
  previousContent: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'error';
  content: string;
  thinking?: string;
  tools?: ToolCardItem[];
  backups?: BackupSnapshot[];
  timestamp: string;
  model?: string;
  usage?: {
    promptTokens?: number;
    evalTokens?: number;
    latencyMs?: number;
    tokensPerSec?: number;
  };
}

export interface ContextAttachment {
  id: string;
  label: string;
  path?: string;
  kind?: 'file' | 'diff' | 'tree' | 'rules' | 'selection';
  content: string;
}

export interface WorkspaceContextSummary {
  rootName: string;
  fileCount: number;
  dirCount: number;
  totalBytes: number;
  languages: Array<{ ext: string; files: number }>;
  keyFiles: string[];
  rulesCount: number;
  mcpCount: number;
}

export interface WorkspaceCommandResult {
  ok: boolean;
  command: string;
  exitCode: number;
  durationMs: number;
  stdout: string;
  stderr: string;
}

export interface ChatSession {
  id: string;
  title: string;
  updatedAt: string;
  mode: AgentMode;
  role: AgentRole;
  model: string;
  backend: ChatBackend;
  messages: ChatMessage[];
}
