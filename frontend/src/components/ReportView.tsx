import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  TrendingUp, TrendingDown, Minus, Download, BarChart3, ChevronDown,
  ChevronRight, FileText, Zap, ArrowLeft, Brain, Eye, EyeOff,
} from 'lucide-react';
import type { Analysis, LlmUsage } from '../types';

interface ReportViewProps {
  analysis: Analysis;
  onNewAnalysis: () => void;
}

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

function LlmCallCard({ call, index }: { call: LlmUsage; index: number }) {
  const [expanded, setExpanded] = useState(false);
  const hasDetails = call.prompt || call.response_text;

  return (
    <div className="rounded-lg border border-border/50 overflow-hidden">
      <button
        onClick={() => hasDetails && setExpanded(!expanded)}
        className={`w-full flex items-center justify-between p-3 text-left text-sm
          ${hasDetails ? 'hover:bg-surface-lighter cursor-pointer' : 'cursor-default'}
          ${expanded ? 'bg-surface-lighter' : 'bg-surface-light'} transition-colors`}
      >
        <div className="flex items-center gap-3 min-w-0">
          <span className="text-text-muted text-xs w-5 shrink-0">#{index + 1}</span>
          <span className="text-text-secondary shrink-0">{call.agent}</span>
          <span className="px-2 py-0.5 rounded text-xs font-medium bg-purple-500/20 text-purple-400 shrink-0">
            {call.purpose}
          </span>
          <span className="text-text-muted shrink-0">{call.model || '-'}</span>
        </div>
        <div className="flex items-center gap-4 shrink-0">
          <span className="text-text-muted text-xs">
            {call.response_time_ms ? `${(call.response_time_ms / 1000).toFixed(1)}s` : '-'}
          </span>
          <span className="text-text-muted text-xs">
            {call.input_tokens.toLocaleString()} in / {call.output_tokens.toLocaleString()} out
          </span>
          {hasDetails && (
            expanded
              ? <EyeOff className="w-4 h-4 text-text-muted" />
              : <Eye className="w-4 h-4 text-text-muted" />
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
                             bg-surface-light rounded p-3 font-mono leading-relaxed">{call.prompt}</pre>
            </div>
          )}
          {call.response_text && (
            <div className="p-3">
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-medium text-accent-green px-1.5 py-0.5 rounded bg-accent-green/10">RESPONSE</span>
                <span className="text-xs text-text-muted">{call.response_text.length.toLocaleString()} chars</span>
              </div>
              <pre className="text-xs text-text-secondary whitespace-pre-wrap break-words max-h-80 overflow-y-auto
                             bg-surface-light rounded p-3 font-mono leading-relaxed">{call.response_text}</pre>
            </div>
          )}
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
            {usage.length} API calls | {totalCredits} credits
            {llmUsage.length > 0 ? ` | ${llmUsage.length} LLM calls | ${totalTokens.toLocaleString()} tokens` : ''}
            {totalTime ? ` | ${(totalTime / 1000).toFixed(1)}s` : ''}
          </span>
        </div>
        {isOpen ? <ChevronDown className="w-5 h-5" /> : <ChevronRight className="w-5 h-5" />}
      </button>

      {isOpen && (
        <div className="p-4 bg-surface space-y-6">
          {/* Tavily API Calls */}
          <div>
            <h4 className="text-sm font-medium text-text-secondary mb-2 flex items-center gap-2">
              <Zap className="w-4 h-4 text-accent-yellow" />
              Tavily API Calls ({usage.length})
            </h4>
            {usage.length === 0 ? (
              <p className="text-sm text-text-muted">No API calls recorded.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-text-muted border-b border-border">
                      <th className="pb-2 pr-4">Agent</th>
                      <th className="pb-2 pr-4">Method</th>
                      <th className="pb-2 pr-4">Query/URL</th>
                      <th className="pb-2 pr-4 text-right">Time</th>
                      <th className="pb-2 pr-4 text-right">Credits</th>
                      <th className="pb-2 text-right">Results</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage.map((u, i) => (
                      <tr key={i} className="border-b border-border/50">
                        <td className="py-2 pr-4 text-text-secondary">{u.agent}</td>
                        <td className="py-2 pr-4">
                          <span className={`px-2 py-0.5 rounded text-xs font-medium
                            ${u.method === 'search' ? 'bg-accent-blue/20 text-accent-blue' :
                              u.method === 'extract' ? 'bg-accent-green/20 text-accent-green' :
                              u.method === 'crawl' ? 'bg-accent-yellow/20 text-accent-yellow' :
                              'bg-primary/20 text-primary-light'}`}>
                            {u.method}
                          </span>
                        </td>
                        <td className="py-2 pr-4 text-text-secondary truncate max-w-xs" title={u.query_or_url}>
                          {u.query_or_url.length > 60 ? u.query_or_url.slice(0, 60) + '...' : u.query_or_url}
                        </td>
                        <td className="py-2 pr-4 text-right text-text-muted">
                          {u.response_time_ms ? `${(u.response_time_ms / 1000).toFixed(1)}s` : '-'}
                        </td>
                        <td className="py-2 pr-4 text-right">{u.credits}</td>
                        <td className="py-2 text-right">{u.result_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* LLM Calls */}
          {llmUsage.length > 0 && (
            <div>
              <h4 className="text-sm font-medium text-text-secondary mb-2 flex items-center gap-2">
                <Brain className="w-4 h-4 text-purple-400" />
                LLM Calls ({llmUsage.length})
              </h4>
              <div className="space-y-2">
                {llmUsage.map((u, i) => (
                  <LlmCallCard key={i} call={u} index={i} />
                ))}
              </div>
            </div>
          )}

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

export function ReportView({ analysis, onNewAnalysis }: ReportViewProps) {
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
    </div>
  );
}
