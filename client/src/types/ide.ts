export type WorkspaceView = 'agent' | 'editor' | 'spatial' | 'models' | 'history';
export type ThemeMode = 'dark' | 'light' | 'system';
export type PrivacyMode = 'local_only' | 'standard';
export type SidebarTab = 'files' | 'search' | 'git';
export type ChatBackend = 'hybrid' | 'ollama' | 'kilo';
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

export interface DiagnosticItem {
  file: string;
  line: number;
  col?: number;
  severity: 'error' | 'warning';
  message: string;
  code?: string;
}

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

export interface ModelCapabilityReport {
  model: string;
  checkedAt: string;
  latencyMs: number;
  basicChat: boolean;
  streaming: boolean;
  structuredOutput: boolean;
  toolCalling: boolean;
  toolContinuation: boolean;
  contextLength?: number;
  family?: string;
  quantization?: string;
  error?: string;
}

export interface KiloRule {
  scope: string;
  name: string;
  path: string;
  relPath: string;
  preview: string;
  content: string;
}

export interface KiloSkill {
  scope: 'project' | 'global';
  name: string;
  description: string;
  path: string;
  relPath: string;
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
  skills?: KiloSkill[];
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

export interface ToolRegistryEntry {
  name: string;
  scope: 'read' | 'write' | 'verify';
  description: string;
  requiredArgs: string[];
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  action: string;
  target: string;
  ok: boolean;
  detail: string;
}

export type UnifiedEventType =
  | 'request_started'
  | 'model_selected'
  | 'context_preparing'
  | 'context_ready'
  | 'thinking_started'
  | 'thinking_delta'
  | 'response_delta'
  | 'tool_call_requested'
  | 'permission_requested'
  | 'tool_call_started'
  | 'tool_call_completed'
  | 'tool_call_failed'
  | 'file_changed'
  | 'diff_created'
  | 'verification_started'
  | 'verification_completed'
  | 'usage_updated'
  | 'response_completed'
  | 'response_cancelled'
  | 'response_failed';

export interface UnifiedStreamEvent {
  id: string;
  requestId: string;
  sessionId?: string;
  messageId?: string;
  type: UnifiedEventType;
  timestamp: string;
  detail?: string;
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

export interface RouteInfo {
  requestedBackend: ChatBackend;
  activeBackend: 'ollama' | 'kilo';
  model: string;
  reason: string;
  locality?: 'local' | 'cloud';
  requestId?: string;
  fallbackFrom?: 'ollama' | 'kilo';
}

export interface PlanStepItem {
  content: string;
  status: 'pending' | 'in_progress' | 'completed';
  priority?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'error';
  content: string;
  thinking?: string;
  tools?: ToolCardItem[];
  backups?: BackupSnapshot[];
  planSteps?: PlanStepItem[];
  routeInfo?: RouteInfo;
  events?: UnifiedStreamEvent[];
  mode?: AgentMode;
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
  kind?: 'file' | 'diff' | 'tree' | 'rules' | 'selection' | 'diagnostics';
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
  skillsCount?: number;
}

export interface WorkspaceCommandResult {
  ok: boolean;
  command: string;
  exitCode: number;
  durationMs: number;
  stdout: string;
  stderr: string;
  diagnostics?: DiagnosticItem[];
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
  pinned?: boolean;
  archived?: boolean;
  privacyMode?: PrivacyMode;
}
