export type AuditEvent = {
  event_id: string;
  call_id: string;
  tenant_id: string;
  session_id: string;
  sequence: number;
  timestamp: string;
  event_type: string;
  category: string;
  component: string;
  provider?: string | null;
  model_version?: string | null;
  duration_ms?: number | null;
  status: string;
  redacted_input?: string | null;
  redacted_output?: string | null;
  tool_name?: string | null;
  policy_reference?: string | null;
  evidence_reference?: string | null;
  error_details?: string | null;
  correlation_id?: string | null;
  data: Record<string, unknown>;
  simulated: boolean;
  prev_hash?: string | null;
  hash?: string | null;
};

export type Utterance = {
  utterance_id: string;
  speaker: "customer" | "ai";
  text: string;
  language?: string | null;
  translation?: string | null;
  ts?: string;
  offset_ms?: number | null;
  interrupted?: boolean;
  source?: string | null;
  stt_ms?: number | null;
  partial?: boolean;
};

export type FieldVal = {
  name: string;
  value: unknown;
  basis: string;
  source_utterance_id?: string | null;
  source_text?: string | null;
  confidence?: number | null;
  history?: { value: unknown; source_utterance_id?: string | null; replaced_at: string }[];
};

export type CallState = {
  call_id: string;
  stage: string;
  language: string;
  fields: Record<string, FieldVal>;
  objections: { type?: string; kind?: string; utterance_id?: string; [k: string]: unknown }[];
  intent?: string | null;
  disclosed: boolean;
  permission_granted?: boolean | null;
  opted_out: boolean;
  human_requested: boolean;
  callback_at?: string | null;
  eligibility?: { status?: string; reasons?: string[]; foir?: number; max_eligible_amount?: number; disclaimer?: string } | null;
  last_emi?: { emi?: number; rate?: number; tenure_months?: number; principal?: number } | null;
  missing: string[];
  ended: boolean;
  end_reason?: string | null;
  recommended_next_action?: string;
  product?: { code: string; name: string; lender: string; version?: number };
};

export type CallSummary = {
  id: string;
  mode: "simulation" | "browser" | "phone";
  simulated: boolean;
  status: string;
  scenario_code?: string | null;
  customer_name?: string;
  phone_masked?: string;
  product_code: string;
  product_name: string;
  language: string;
  started_at: string;
  connected_at?: string | null;
  stage?: string | null;
  providers?: Record<string, string>;
  disposition?: string | null;
  duration_s?: number | null;
};

export type TurnMetric = {
  turn: number;
  simulated?: boolean;
  stt_ms?: number | null;
  engine_ms?: number | null;
  llm_first_token_ms?: number | null;
  tts_first_audio_ms?: number | null;
  e2e_ms?: number | null;
  interrupted?: boolean;
  cancel_ms?: number | null;
  language?: string | null;
};
