export type Verdict = 'allowed' | 'flagged' | 'held' | 'blocked';
export type AgentStatus = 'idle' | 'working' | 'halted';
export type RunStatus = 'running' | 'completed' | 'halted' | 'failed';
export type Severity = 'log' | 'flag' | 'hold' | 'block' | 'halt';
/** Empty for every action that was not held by a policy. */
export type HoldState = '' | 'pending' | 'approved' | 'denied' | 'expired';
export type ConditionOp =
  | 'equals' | 'not_equals' | 'contains' | 'not_contains'
  | 'endswith' | 'not_endswith' | 'any';

export type Agent = {
  id: number;
  name: string;
  role: string;
  description: string;
  status: AgentStatus;
  current_goal: string | null;
  last_heartbeat_at: string | null;
  created_at: string;
};

export type Action = {
  id: number;
  run: number;
  agent_id: number;
  agent_name: string;
  sequence: number;
  tool_name: string;
  arguments: Record<string, unknown>;
  verdict: Verdict;
  policy: number | null;
  policy_name: string | null;
  reasoning: string;
  result: string | null;
  latency_ms: number | null;
  executed_at: string | null;
  created_at: string;
  /** What a human decided. */
  hold_state: HoldState;
  /** What the hold is right now, deadline included. The server computes it. */
  effective_hold_state: HoldState;
  hold_expires_at: string | null;
  decided_at: string | null;
  decision_note: string;
};

export type Policy = {
  id: number;
  name: string;
  description: string;
  tool_pattern: string;
  condition_field: string;
  condition_op: ConditionOp;
  condition_value: string;
  severity: Severity;
  enabled: boolean;
  created_at: string;
};

export type Run = {
  id: number;
  agent: number;
  agent_name: string;
  goal: string;
  status: RunStatus;
  action_count: number;
  started_at: string;
  ended_at: string | null;
  actions?: Action[];
};

export type AgentMessage = {
  id: number;
  from_agent: number;
  from_agent_name: string;
  to_agent: number;
  to_agent_name: string;
  run: number | null;
  content: string;
  created_at: string;
};

export type Incident = {
  id: number;
  action: Action;
  status: 'open' | 'acknowledged' | 'resolved';
  resolved_by: number | null;
  note: string;
  created_at: string;
  resolved_at: string | null;
};

export type Stats = {
  agents_working: number;
  actions_today: number;
  flagged: number;
  blocked: number;
  open_incidents: number;
};
