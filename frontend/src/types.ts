export interface CostByNode {
  node: string;
  model: string;
  cost_usd: number;
  usage?: {
    input_tokens: number;
    output_tokens: number;
    cached_input_tokens: number;
  };
}

export interface CostSummary {
  total_usage: {
    input_tokens: number;
    output_tokens: number;
    cached_input_tokens: number;
  };
  total_cost_usd: number;
  llm_calls: number;
  by_node: CostByNode[];
}

export type JsonRecord = Record<string, unknown>;

export interface ChatResponse {
  session_id: string;
  answer: string;
  category: string | null;
  operation: string | null;
  pipeline: JsonRecord[] | null;
  rationale: string | null;
  results: JsonRecord[];
  result_count: number;
  retries: number;
  warnings: string[];
  cost: CostSummary;
  took_ms: number;
  followups: string[];
  is_truncated: boolean;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  /** Present on assistant turns that ran a query, powering the transparency panel. */
  meta?: ChatResponse;
  error?: boolean;
}
