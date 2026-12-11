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
    models: string[];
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
  };
}

export interface ContextAttachment {
  id: string;
  label: string;
  content: string;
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
