// Thin client for our FastAPI server, reached through the /api rewrite (next.config.ts).

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...init,
  });
  if (
    res.status === 401 &&
    typeof window !== "undefined" &&
    !path.startsWith("/auth/login")
  ) {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
  }
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message =
        typeof body.detail === "string"
          ? body.detail
          : JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export type Me = {
  id: string;
  email: string;
  name: string;
  role: "admin" | "viewer";
  tenants: string[];
};

export type Tenant = {
  tenant_id: string;
  display_name: string;
  lifecycle?: "active" | "demo";
  packs: string[];
};

export type LeadCheck = {
  external_id: string | null;
  row_number: number | null;
  status: string;
  reason_codes: string[];
};

export type ImportReport = {
  import_id: string;
  tenant_id: string;
  source: string;
  total: number;
  ready: number;
  rejected: number;
  rejected_by_reason: Record<string, number>;
  checks: LeadCheck[];
  created_at: string;
};

export type ImportSummary = Omit<ImportReport, "checks" | "tenant_id"> & {
  pack_id: string;
};

export type Lead = {
  external_id: string | null;
  phone_e164: string | null;
  first_name: string | null;
  last_name: string | null;
  state: string | null;
  timezone: string | null;
  consent: boolean | null;
  attributes: Record<string, string>;
  status: "ready" | "rejected" | "called" | "done";
  reason_codes: string[];
  pack_id: string;
  updated_at: string;
};

export type LeadList = { counts: Record<string, number>; leads: Lead[] };

export type FlowState = {
  id: string;
  ask: string;
  slot: string | null;
  slot_type: string | null;
  enum_values: string[];
  next: string | null;
};

export type Rule = {
  id: string;
  slot: string;
  op: string;
  value: number | boolean | string | string[] | null;
  reason_code: string;
  educate_attempts: number;
};

export type PackView = {
  pack: {
    meta: {
      id: string;
      tenant_id: string;
      version: string;
      industry: string;
      language: string;
    };
    persona: {
      agent_name: string;
      voice_id: string;
      llm_model: string;
      temperature: number;
      handoff_role: string;
      prompt_sections: Record<string, string>;
    };
    classifier: {
      context: string;
      categories: {
        id: string;
        phrases: string[];
        description: string | null;
      }[];
    };
    on_qualified: ("transfer" | "book_meeting" | "follow_up")[];
    flow: FlowState[];
    lines: {
      first_message: string;
      disclosure: string | null;
      transfer: string;
      book_meeting: string | null;
      fallback: string;
      dnc: string;
      wrong_person: string;
      filler: string;
      close: Record<string, string>;
      objections: Record<string, string>;
      lead_sources: Record<string, string>;
    };
    data_collection: { id: string; type: string; description: string }[];
    eval_criteria: Record<string, string>;
    connectors: Record<string, string>;
  };
  rules: {
    rules: Rule[];
    lead_rules: Rule[];
    computed: {
      id: string;
      kind: string;
      of_slot: string;
      percent: number;
      floor: number;
    }[];
  };
};

export type SlotValue = number | boolean | string;

export type CallState = {
  conversation_id: string;
  tenant_id: string;
  lead_id: string | null;
  pack_id: string;
  pack_version: string;
  state: string;
  slots: Record<string, SlotValue>;
  objections: string[];
  educate_attempts: Record<string, number>;
  qualified: boolean | null;
  disqualify_reason: string | null;
  outcome: string | null;
  started_at: string;
  updated_at: string;
};

export type DecisionResponse = {
  decision_id: string;
  state: string;
  intent: string;
  instructions: string;
  approved_line: string | null;
  allowed_next_actions: string[];
  is_fallback: boolean;
};

export type DecisionRecord = {
  decision_id: string;
  at: string;
  latency_ms: number;
  event: string;
  slot: string | null;
  value: string | null;
  caller_utterance: string;
  category: string | null;
  response: DecisionResponse;
  state: CallState | null;
};

export type TestCallSession = {
  signed_url: string;
  agent_id: string;
  pack_id: string;
  pack_version: string;
  dynamic_variables: Record<string, string>;
};

export type ComputedRule = {
  id: string;
  kind: "percent_with_floor";
  of_slot: string;
  percent: number;
  floor: number;
};

export type FlowConfigUpdate = {
  name: string;
  flow: FlowState[];
  rules: Rule[];
  lead_rules: Rule[];
  computed: ComputedRule[];
  is_active: boolean;
};

export type FlowConfigView = FlowConfigUpdate & {
  tenant_id: string;
  pack_id: string;
  source: "db" | "yaml";
  yaml_baseline: FlowConfigUpdate;
  updated_by: string | null;
  updated_at: string | null;
};

export type QualificationRun = {
  run_id: string;
  pack_id: string;
  lead_id: string | null;
  action: string;
  status: "queued" | "running" | "done" | "failed";
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  actor_email: string | null;
  created_at: string;
  updated_at: string;
};

export type QualificationEvent = {
  run_id: string;
  tenant_id: string;
  pack_id: string;
  lead_id: string | null;
  action: string;
  status: "queued" | "running" | "done" | "failed";
  result: Record<string, unknown>;
  at: string;
};

export type WorkbenchState = {
  conversation_id: string;
  state: CallState | null;
};

export type KnowledgeDoc = {
  uri: string;
  title: string;
  kind: string;
  category: string | null;
  source: string;
  is_placeholder: boolean;
  chunk_count: number;
  embedding_model: string | null;
  updated_at: string | null;
};

export type KnowledgeOverview = {
  pack_id: string;
  mode: "vector" | "keyword";
  mode_reason: string | null;
  embedding_model: string | null;
  config: {
    min_score: number;
    top_k: number;
    retrieval_budget_ms: number;
  } | null;
  documents: KnowledgeDoc[];
};

export type KnowledgeHit = {
  chunk_id: string;
  document_uri: string;
  document_title: string;
  text: string;
  score: number;
};

export type KnowledgeSearch = {
  mode: "vector" | "keyword";
  warning: string | null;
  min_score: number | null;
  hits: KnowledgeHit[];
};

export type IngestReport = {
  documents: number;
  unchanged: number;
  chunks: number;
  embedded_chunks: number;
  removed: number;
  mode: "vector" | "keyword";
  warning: string | null;
  titles: string[];
};

export type MarketProfile = {
  code: string;
  name?: string;
  region?: string;
  status: "approved" | "draft" | "blocked" | "missing";
  timezones?: string[];
  calling_hours?: {
    weekdays: { start: number; end: number } | null;
    saturday: { start: number; end: number } | null;
    sunday: { start: number; end: number } | null;
    public_holidays_allowed: boolean;
  };
  dnc_registers?: string[];
  consent_required_for_ai_calls?: boolean;
  b2b_dnc_exempt?: boolean;
  ai_disclosure?: string;
  recording_announcement_required?: boolean;
  notes?: string;
};
