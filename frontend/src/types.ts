/** TypeScript interfaces matching the backend models. */

export interface Analysis {
  _id: string;
  polymarket_url: string;
  status: 'running' | 'completed' | 'failed';
  created_at: string | null;
  completed_at: string | null;
  execution_time_ms: number | null;
  slug: string | null;
  market_data: MarketData | null;
  classification: Classification | null;
  articles: Article[];
  deep_sources: DeepSource[];
  cross_platform: DeepSource[];
  evidence_inventory: EvidenceInventory | null;
  assessment: ProbabilityAssessment | null;
  report: string | null;
  sources: Record<string, string[]> | null;
  errors: string[];
  tavily_usage: TavilyUsage[];
  llm_usage: LlmUsage[];
  tavily_research_result: string | null;
  tavily_research_sources: ResearchSource[] | null;
  tavily_research_time_ms: number | null;
  llm_judge_result: JudgeResult | null;
}

export interface MarketData {
  question: string;
  description: string;
  outcomes: string[];
  probability: number;
  volume: number;
  end_date: string;
  resolution_source_url?: string;
}

export interface Classification {
  category: string;
  search_queries: string[];
  key_entities: string[];
  has_resolution_source: boolean;
  resolution_domain: string | null;
}

export interface Article {
  title: string;
  url: string;
  content: string;
  source: string;
  score: number;
  published_date?: string | null;
}

export interface DeepSource {
  url: string;
  content: string;
  source_type: string;
  relevance_note: string;
}

export interface EvidenceInventory {
  verified_facts: Record<string, string>[];
  unverified_signals: Record<string, string>[];
  contradictions: Record<string, string>[];
}

export interface ProbabilityAssessment {
  probability: number;
  confidence: string;
  reasoning: string;
  key_factors: {
    bull_case?: string[];
    bear_case?: string[];
  };
  market_probability: number;
  divergence_explanation: string;
}

export interface TavilyUsage {
  agent: string;
  method: string;
  query_or_url: string;
  credits: number;
  response_time_ms: number;
  result_count: number;
  request_args: string;
  response_preview: string;
}

export interface LlmUsage {
  agent: string;
  purpose: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  response_time_ms: number;
  prompt: string;
  response_text: string;
}

export interface ResearchSource {
  url: string;
  title?: string;
  citation?: string;
}

export interface AgentProgress {
  status: string;
  duration_ms?: number | null;
  output_summary?: string | null;
  error?: string | null;
}

export interface ProgressUpdate {
  status: string;
  agents: Record<string, AgentProgress>;
  execution_time_ms?: number | null;
}

export interface AnalyzeResponse {
  analysis_id: string;
  status: string;
}

export interface MarketOption {
  market_id: string;
  question: string;
  probability: number;
  volume: number;
  outcomes: string[];
  end_date: string;
}

export interface EventMarkets {
  slug: string;
  title: string;
  markets: MarketOption[];
}

export interface ComparisonMetrics {
  pipeline: {
    time_ms: number;
    credits: number;
    api_calls: number;
    llm_calls: number;
    source_count: number;
    domain_count: number;
    report_words: number;
    sources: string[];
    domains: string[];
  };
  research: {
    time_ms: number;
    source_count: number;
    domain_count: number;
    report_words: number;
    sources: string[];
    domains: string[];
  };
  overlap: { urls: string[]; domains: string[] };
  pipeline_exclusive: { urls: string[]; domains: string[] };
  research_exclusive: { urls: string[]; domains: string[] };
}

export interface JudgeDimension {
  name: string;
  pipeline_score: number;
  research_score: number;
  explanation: string;
}

export interface JudgeResult {
  dimensions: JudgeDimension[];
  pipeline_overall: number;
  research_overall: number;
  verdict: string;
  model: string;
  time_ms: number;
}

export interface ComparisonResponse {
  status: string;
  result: string;
  sources: ResearchSource[];
  time_ms: number | null;
}

export interface LoginResponse {
  token: string;
  email: string;
}

export interface AuthState {
  token: string;
  email: string;
}
