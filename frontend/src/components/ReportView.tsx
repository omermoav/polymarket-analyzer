import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  TrendingUp, TrendingDown, Minus, Download, BarChart3, ChevronDown,
  ChevronRight, FileText, Zap, ArrowLeft, Brain, Eye, EyeOff,
  Database, Globe, Layers, Search,
} from 'lucide-react';
import type { Analysis, LlmUsage, TavilyUsage } from '../types';
import { ResearchComparison } from './ResearchComparison';

interface ReportViewProps {
  analysis: Analysis;
  onNewAnalysis: () => void;
  onAnalysisUpdate: (updated: Analysis) => void;
}

// --- Agent metadata for display ---

const AGENT_ORDER = ['market_data', 'researcher', 'deep_source', 'analyst', 'enrichment', 'report_writer'] as const;

const AGENT_META: Record<string, {
  label: string;
  description: string;
  step: string;
  icon: typeof Database;
  color: string;
  badgeBg: string;
  badgeText: string;
}> = {
  market_data: {
    label: 'Market Data',
    description: 'Fetch event data, extract pages, classify market',
    step: 'Step 1',
    icon: Database,
    color: 'text-accent-blue',
    badgeBg: 'bg-accent-blue/10',
    badgeText: 'text-accent-blue',
  },
  researcher: {
    label: 'Researcher',
    description: 'Multi-angle news search with LLM verification',
    step: 'Step 2 \u00b7 parallel',
    icon: Globe,
    color: 'text-accent-green',
    badgeBg: 'bg-accent-green/10',
    badgeText: 'text-accent-green',
  },
  deep_source: {
    label: 'Deep Source',
    description: 'Primary source investigation via map, crawl, extract',
    step: 'Step 2 \u00b7 parallel',
    icon: Layers,
    color: 'text-accent-yellow',
    badgeBg: 'bg-accent-yellow/10',
    badgeText: 'text-accent-yellow',
  },
  analyst: {
    label: 'Analyst',
    description: 'Evidence synthesis, gap-fill, probability assessment',
    step: 'Step 3',
    icon: Brain,
    color: 'text-purple-400',
    badgeBg: 'bg-purple-500/10',
    badgeText: 'text-purple-400',
  },
  enrichment: {
    label: 'Enrichment',
    description: 'Strengthening evidence when confidence is low',
    step: 'Step 3b · conditional',
    icon: Search,
    color: 'text-orange-400',
    badgeBg: 'bg-orange-500/10',
    badgeText: 'text-orange-400',
  },
  report_writer: {
    label: 'Report Writer',
    description: 'Generate intelligence report from all evidence',
    step: 'Step 4',
    icon: FileText,
    color: 'text-pink-400',
    badgeBg: 'bg-pink-500/10',
    badgeText: 'text-pink-400',
  },
};

// --- Unified step type for interleaving Tavily + LLM calls ---

type UnifiedStep =
  | { type: 'tavily'; data: TavilyUsage }
  | { type: 'llm'; data: LlmUsage };

/** Interleave Tavily and LLM calls per agent in correct execution order. */
function interleaveAgentCalls(
  agentName: string,
  tavilyCalls: TavilyUsage[],
  llmCalls: LlmUsage[],
): UnifiedStep[] {
  // Analyst: gap_check LLM → gap-fill Tavily → evidence_inventory LLM → probability_assessment LLM
  if (agentName === 'analyst') {
    const steps: UnifiedStep[] = [];
    const gapCheck = llmCalls.find(c => c.purpose === 'gap_check');
    const otherLlm = llmCalls.filter(c => c.purpose !== 'gap_check');
    if (gapCheck) steps.push({ type: 'llm', data: gapCheck });
    steps.push(...tavilyCalls.map(t => ({ type: 'tavily' as const, data: t })));
    steps.push(...otherLlm.map(l => ({ type: 'llm' as const, data: l })));
    return steps;
  }
  // Default: all Tavily calls first, then all LLM calls (correct for market_data, researcher, deep_source, report_writer)
  return [
    ...tavilyCalls.map(t => ({ type: 'tavily' as const, data: t })),
    ...llmCalls.map(l => ({ type: 'llm' as const, data: l })),
  ];
}

// --- Sub-components ---

function ProbabilityHero({ analysis }: { analysis: Analysis }) {
  const assessment = analysis.assessment;
  const marketProb = assessment?.market_probability ?? analysis.market_data?.probability ?? 0;
  const systemProb = assessment?.probability ?? marketProb;
  const confidence = assessment?.confidence ?? 'unknown';
  const divergence = Math.abs(systemProb - marketProb);

  const getDivergenceIcon = () => {
    if (divergence < 0.05) return <Minus className="w-5 h-5 text-text-muted" />;
    if (systemProb > marketProb) return <TrendingUp className="w-5 h-5 text-accent-green" />;
    return <TrendingDown className="w-5 h-5 text-accent-red" />;
  };

  const confidenceColor = confidence === 'high' ? 'text-accent-green' :
    confidence === 'medium' ? 'text-accent-yellow' : 'text-accent-red';

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-8">
      {/* System Estimate */}
      <div className="p-6 rounded-xl bg-gradient-to-br from-primary/20 to-primary/5 border border-primary/30">
        <div className="flex items-center gap-2 mb-2">
          <BarChart3 className="w-5 h-5 text-primary-light" />
          <span className="text-sm font-medium text-text-secondary">System Estimate</span>
        </div>
        <div className="text-4xl font-bold text-text-primary">
          {(systemProb * 100).toFixed(0)}%
        </div>
        <div className="mt-2 flex items-center gap-2">
          <span className={`text-sm font-medium ${confidenceColor}`}>
            {confidence} confidence
          </span>
        </div>
        <div className="mt-2 flex items-center gap-2">
          {getDivergenceIcon()}
          <span className="text-sm text-text-secondary">
            {divergence < 0.01 ? 'Aligned with market' :
              `${(divergence * 100).toFixed(0)}pp ${systemProb > marketProb ? 'above' : 'below'} market`}
          </span>
        </div>
      </div>

      {/* Market Probability */}
      <div className="p-6 rounded-xl bg-surface-light border border-border">
        <div className="flex items-center gap-2 mb-2">
          <Zap className="w-5 h-5 text-accent-yellow" />
          <span className="text-sm font-medium text-text-secondary">Market Probability</span>
        </div>
        <div className="text-4xl font-bold text-text-primary">
          {(marketProb * 100).toFixed(0)}%
        </div>
        <div className="mt-2">
          <span className="text-sm text-text-muted">Polymarket live price</span>
        </div>
      </div>
    </div>
  );
}

/** Expandable prompt/response detail for an LLM call. */
function LlmDetail({ call }: { call: LlmUsage }) {
  const [expanded, setExpanded] = useState(false);
  const hasDetails = call.prompt || call.response_text;

  return (
    <div className="rounded-lg border border-border/50 overflow-hidden">
      <button
        onClick={() => hasDetails && setExpanded(!expanded)}
        className={`w-full flex items-center justify-between px-3 py-2 text-left text-sm
          ${hasDetails ? 'hover:bg-surface-lighter cursor-pointer' : 'cursor-default'}
          ${expanded ? 'bg-surface-lighter' : ''} transition-colors`}
      >
        <div className="flex items-center gap-2 min-w-0">
          <Brain className="w-3.5 h-3.5 text-purple-400 shrink-0" />
          <span className="px-2 py-0.5 rounded text-xs font-medium bg-purple-500/20 text-purple-400 shrink-0">
            {call.purpose}
          </span>
          <span className="text-text-muted text-xs shrink-0">{call.model || ''}</span>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <span className="text-text-muted text-xs">
            {call.response_time_ms ? `${(call.response_time_ms / 1000).toFixed(1)}s` : '-'}
          </span>
          <span className="text-text-muted text-xs">
            {call.input_tokens.toLocaleString()}&thinsp;&#x2192;&thinsp;{call.output_tokens.toLocaleString()} tok
          </span>
          {hasDetails && (
            expanded
              ? <EyeOff className="w-3.5 h-3.5 text-text-muted" />
              : <Eye className="w-3.5 h-3.5 text-text-muted" />
          )}
        </div>
      </button>

      {expanded && hasDetails && (
        <div className="border-t border-border/50 divide-y divide-border/30">
          {call.prompt && (
            <div className="p-3">
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-medium text-accent-blue px-1.5 py-0.5 rounded bg-accent-blue/10">PROMPT</span>
                <span className="text-xs text-text-muted">{call.prompt.length.toLocaleString()} chars</span>
              </div>
              <pre className="text-xs text-text-secondary whitespace-pre-wrap break-words max-h-80 overflow-y-auto
                             bg-surface rounded p-3 font-mono leading-relaxed">{call.prompt}</pre>
            </div>
          )}
          {call.response_text && (
            <div className="p-3">
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-medium text-accent-green px-1.5 py-0.5 rounded bg-accent-green/10">RESPONSE</span>
                <span className="text-xs text-text-muted">{call.response_text.length.toLocaleString()} chars</span>
              </div>
              <pre className="text-xs text-text-secondary whitespace-pre-wrap break-words max-h-80 overflow-y-auto
                             bg-surface rounded p-3 font-mono leading-relaxed">{call.response_text}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Expandable row for a Tavily API call with request/response details. */
function TavilyRow({ call }: { call: TavilyUsage }) {
  const [expanded, setExpanded] = useState(false);
  const hasDetails = call.request_args || call.response_preview;

  const methodColor =
    call.method === 'search' ? 'bg-accent-blue/20 text-accent-blue' :
    call.method === 'extract' ? 'bg-accent-green/20 text-accent-green' :
    call.method === 'crawl' ? 'bg-accent-yellow/20 text-accent-yellow' :
    'bg-primary/20 text-primary-light';

  return (
    <div className="rounded-lg border border-border/50 overflow-hidden">
      <button
        onClick={() => hasDetails && setExpanded(!expanded)}
        className={`w-full flex items-center justify-between px-3 py-2 text-left text-sm
          ${hasDetails ? 'hover:bg-surface-lighter cursor-pointer' : 'cursor-default'}
          ${expanded ? 'bg-surface-lighter' : ''} transition-colors`}
      >
        <div className="flex items-center gap-2 min-w-0">
          <Zap className="w-3.5 h-3.5 text-accent-yellow shrink-0" />
          <span className={`px-2 py-0.5 rounded text-xs font-medium shrink-0 ${methodColor}`}>
            {call.method}
          </span>
          <span className="text-text-secondary truncate" title={call.query_or_url}>
            {call.query_or_url.length > 55 ? call.query_or_url.slice(0, 55) + '...' : call.query_or_url}
          </span>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <span className="text-text-muted text-xs">
            {call.response_time_ms ? `${(call.response_time_ms / 1000).toFixed(1)}s` : '-'}
          </span>
          <span className="text-text-muted text-xs">{call.credits}cr</span>
          <span className="text-text-muted text-xs">{call.result_count} results</span>
          {hasDetails && (
            expanded
              ? <EyeOff className="w-3.5 h-3.5 text-text-muted" />
              : <Eye className="w-3.5 h-3.5 text-text-muted" />
          )}
        </div>
      </button>

      {expanded && hasDetails && (
        <div className="border-t border-border/50 divide-y divide-border/30">
          {call.request_args && (
            <div className="p-3">
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-medium text-accent-yellow px-1.5 py-0.5 rounded bg-accent-yellow/10">REQUEST</span>
                <span className="text-xs text-text-muted">{call.request_args.length.toLocaleString()} chars</span>
              </div>
              <pre className="text-xs text-text-secondary whitespace-pre-wrap break-words max-h-60 overflow-y-auto
                             bg-surface rounded p-3 font-mono leading-relaxed">{call.request_args}</pre>
            </div>
          )}
          {call.response_preview && (
            <div className="p-3">
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-medium text-accent-green px-1.5 py-0.5 rounded bg-accent-green/10">RESPONSE</span>
                <span className="text-xs text-text-muted">{call.response_preview.length.toLocaleString()} chars</span>
              </div>
              <pre className="text-xs text-text-secondary whitespace-pre-wrap break-words max-h-80 overflow-y-auto
                             bg-surface rounded p-3 font-mono leading-relaxed">{call.response_preview}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** One agent section in the execution log. */
function AgentSection({ agentName, steps }: { agentName: string; steps: UnifiedStep[] }) {
  const [isOpen, setIsOpen] = useState(true);
  const meta = AGENT_META[agentName] || {
    label: agentName,
    description: '',
    step: '',
    icon: Search,
    color: 'text-text-secondary',
    badgeBg: 'bg-surface-lighter',
    badgeText: 'text-text-muted',
  };
  const Icon = meta.icon;

  const apiCalls = steps.filter(s => s.type === 'tavily');
  const llmCalls = steps.filter(s => s.type === 'llm');
  const totalCredits = apiCalls.reduce((sum, s) => sum + ((s.data as TavilyUsage).credits || 0), 0);
  const totalTokens = llmCalls.reduce((sum, s) => {
    const d = s.data as LlmUsage;
    return sum + (d.input_tokens || 0) + (d.output_tokens || 0);
  }, 0);

  return (
    <div className="rounded-lg border border-border/60 overflow-hidden">
      {/* Agent header */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between p-3 bg-surface-light hover:bg-surface-lighter transition-colors"
      >
        <div className="flex items-center gap-3">
          <Icon className={`w-4.5 h-4.5 ${meta.color}`} />
          <span className="font-medium text-sm text-text-primary">{meta.label}</span>
          <span className={`px-2 py-0.5 rounded text-[11px] font-medium ${meta.badgeBg} ${meta.badgeText}`}>
            {meta.step}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-text-muted">
            {apiCalls.length > 0 && `${apiCalls.length} API \u00b7 ${totalCredits}cr`}
            {apiCalls.length > 0 && llmCalls.length > 0 && ' \u00b7 '}
            {llmCalls.length > 0 && `${llmCalls.length} LLM \u00b7 ${totalTokens.toLocaleString()} tok`}
          </span>
          {isOpen ? <ChevronDown className="w-4 h-4 text-text-muted" /> : <ChevronRight className="w-4 h-4 text-text-muted" />}
        </div>
      </button>

      {/* Agent description + steps */}
      {isOpen && (
        <div className="px-3 pb-3 pt-1 bg-surface">
          <p className="text-xs text-text-muted mb-2 pl-1">{meta.description}</p>
          <div className="space-y-1.5">
            {steps.map((step, i) =>
              step.type === 'tavily'
                ? <TavilyRow key={`t-${i}`} call={step.data as TavilyUsage} />
                : <LlmDetail key={`l-${i}`} call={step.data as LlmUsage} />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function ExecutionLog({ analysis }: { analysis: Analysis }) {
  const [isOpen, setIsOpen] = useState(false);
  const usage = analysis.tavily_usage || [];
  const llmUsage = analysis.llm_usage || [];
  const totalCredits = usage.reduce((sum, u) => sum + (u.credits || 0), 0);
  const totalTokens = llmUsage.reduce((sum, u) => sum + (u.input_tokens || 0) + (u.output_tokens || 0), 0);
  const totalTime = analysis.execution_time_ms;

  // Group calls by agent
  const tavilyByAgent = new Map<string, TavilyUsage[]>();
  for (const call of usage) {
    const list = tavilyByAgent.get(call.agent) || [];
    list.push(call);
    tavilyByAgent.set(call.agent, list);
  }
  const llmByAgent = new Map<string, LlmUsage[]>();
  for (const call of llmUsage) {
    const list = llmByAgent.get(call.agent) || [];
    list.push(call);
    llmByAgent.set(call.agent, list);
  }

  // Build agent sections in pipeline order, then any unexpected agents
  const allAgents = new Set([...tavilyByAgent.keys(), ...llmByAgent.keys()]);
  const orderedAgents: string[] = [];
  for (const name of AGENT_ORDER) {
    if (allAgents.has(name)) {
      orderedAgents.push(name);
      allAgents.delete(name);
    }
  }
  for (const name of allAgents) {
    orderedAgents.push(name);
  }

  return (
    <div className="mt-8 rounded-xl border border-border overflow-hidden">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between p-4 bg-surface-light hover:bg-surface-lighter transition-colors"
      >
        <div className="flex items-center gap-2">
          <FileText className="w-5 h-5 text-primary-light" />
          <span className="font-medium">Execution Log</span>
          <span className="text-sm text-text-muted">
            {usage.length} API calls \u00b7 {totalCredits} credits
            {llmUsage.length > 0 ? ` \u00b7 ${llmUsage.length} LLM calls \u00b7 ${totalTokens.toLocaleString()} tokens` : ''}
            {totalTime ? ` \u00b7 ${(totalTime / 1000).toFixed(1)}s` : ''}
          </span>
        </div>
        {isOpen ? <ChevronDown className="w-5 h-5" /> : <ChevronRight className="w-5 h-5" />}
      </button>

      {isOpen && (
        <div className="p-4 bg-surface space-y-3">
          {orderedAgents.map(agentName => {
            const steps = interleaveAgentCalls(
              agentName,
              tavilyByAgent.get(agentName) || [],
              llmByAgent.get(agentName) || [],
            );
            return <AgentSection key={agentName} agentName={agentName} steps={steps} />;
          })}

          {analysis.errors && analysis.errors.length > 0 && (
            <div className="p-3 rounded-lg bg-accent-red/10 border border-accent-red/20">
              <p className="text-sm font-medium text-accent-red mb-1">Warnings/Errors</p>
              {analysis.errors.map((err, i) => (
                <p key={i} className="text-sm text-text-secondary">{err}</p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function ReportView({ analysis, onNewAnalysis, onAnalysisUpdate }: ReportViewProps) {
  const handleExport = () => {
    const report = analysis.report || 'No report available';
    const blob = new Blob([report], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `analysis-${analysis._id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="w-full max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <button
          onClick={onNewAnalysis}
          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-surface-light border border-border
                     hover:bg-surface-lighter transition-colors text-sm text-text-secondary"
        >
          <ArrowLeft className="w-4 h-4" />
          New Analysis
        </button>
        <button
          onClick={handleExport}
          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-primary hover:bg-primary-dark
                     transition-colors text-sm text-white font-medium"
        >
          <Download className="w-4 h-4" />
          Export .md
        </button>
      </div>

      {/* Probability Hero */}
      <ProbabilityHero analysis={analysis} />

      {/* Markdown Report */}
      <div className="p-6 rounded-xl bg-surface border border-border">
        <div className="prose max-w-none text-text-secondary">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {analysis.report || 'No report generated.'}
          </ReactMarkdown>
        </div>
      </div>

      {/* Execution Log */}
      <ExecutionLog analysis={analysis} />

      {/* Research API Comparison */}
      <ResearchComparison analysis={analysis} onAnalysisUpdate={onAnalysisUpdate} />
    </div>
  );
}
