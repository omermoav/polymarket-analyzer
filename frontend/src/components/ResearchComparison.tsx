import { useState, useEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  FlaskConical, Play, Loader2, ChevronDown, ChevronRight,
  Clock, FileSearch, Coins, FileText, CheckCircle2, Minus,
  ArrowUpRight, ArrowDownRight,
} from 'lucide-react';
import type { Analysis, ComparisonMetrics } from '../types';
import { triggerComparison, getAnalysis } from '../api';

interface ResearchComparisonProps {
  analysis: Analysis;
  onAnalysisUpdate: (updated: Analysis) => void;
}

// --- Metrics computation ---

function extractDomain(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

function wordCount(text: string | null | undefined): number {
  if (!text) return 0;
  return text.split(/\s+/).filter(Boolean).length;
}

function computeMetrics(analysis: Analysis): ComparisonMetrics | null {
  if (!analysis.tavily_research_result || !analysis.tavily_research_sources) {
    return null;
  }

  // Pipeline sources: deduplicated URLs from articles + deep_sources + cross_platform
  const pipelineUrlSet = new Set<string>();
  for (const a of analysis.articles || []) {
    if (a.url) pipelineUrlSet.add(a.url);
  }
  for (const d of analysis.deep_sources || []) {
    if (d.url) pipelineUrlSet.add(d.url);
  }
  for (const c of analysis.cross_platform || []) {
    if (c.url) pipelineUrlSet.add(c.url);
  }
  const pipelineSources = [...pipelineUrlSet];
  const pipelineDomains = [...new Set(pipelineSources.map(extractDomain))];

  // Research sources
  const researchSources = (analysis.tavily_research_sources || []).map(s => s.url).filter(Boolean);
  const researchUrlSet = new Set(researchSources);
  const researchDomains = [...new Set(researchSources.map(extractDomain))];

  // Overlaps
  const overlapUrls = pipelineSources.filter(u => researchUrlSet.has(u));
  const overlapDomainSet = new Set(pipelineDomains.filter(d => researchDomains.includes(d)));
  const pipelineExclusiveUrls = pipelineSources.filter(u => !researchUrlSet.has(u));
  const researchExclusiveUrls = researchSources.filter(u => !pipelineUrlSet.has(u));
  const pipelineExclusiveDomains = pipelineDomains.filter(d => !overlapDomainSet.has(d));
  const researchExclusiveDomains = researchDomains.filter(d => !overlapDomainSet.has(d));

  // Pipeline aggregates
  const totalCredits = (analysis.tavily_usage || []).reduce((s, u) => s + (u.credits || 0), 0);
  const apiCalls = (analysis.tavily_usage || []).length;
  const llmCalls = (analysis.llm_usage || []).length;

  return {
    pipeline: {
      time_ms: analysis.execution_time_ms || 0,
      credits: totalCredits,
      api_calls: apiCalls,
      llm_calls: llmCalls,
      source_count: pipelineSources.length,
      domain_count: pipelineDomains.length,
      report_words: wordCount(analysis.report),
      sources: pipelineSources,
      domains: pipelineDomains,
    },
    research: {
      time_ms: analysis.tavily_research_time_ms || 0,
      source_count: researchSources.length,
      domain_count: researchDomains.length,
      report_words: wordCount(analysis.tavily_research_result),
      sources: researchSources,
      domains: researchDomains,
    },
    overlap: { urls: overlapUrls, domains: [...overlapDomainSet] },
    pipeline_exclusive: { urls: pipelineExclusiveUrls, domains: pipelineExclusiveDomains },
    research_exclusive: { urls: researchExclusiveUrls, domains: researchExclusiveDomains },
  };
}

// --- Sub-components ---

function MetricCard({ icon: Icon, label, pipelineValue, researchValue, pipelineLabel, researchLabel }: {
  icon: typeof Clock;
  label: string;
  pipelineValue: string;
  researchValue: string;
  pipelineLabel?: string;
  researchLabel?: string;
}) {
  return (
    <div className="p-4 rounded-xl bg-surface-light border border-border">
      <div className="flex items-center gap-2 mb-3">
        <Icon className="w-4 h-4 text-text-muted" />
        <span className="text-sm font-medium text-text-secondary">{label}</span>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <div className="text-xs text-text-muted mb-1">{pipelineLabel || 'Pipeline'}</div>
          <div className="text-lg font-semibold text-primary-light">{pipelineValue}</div>
        </div>
        <div>
          <div className="text-xs text-text-muted mb-1">{researchLabel || 'Research'}</div>
          <div className="text-lg font-semibold text-accent-yellow">{researchValue}</div>
        </div>
      </div>
    </div>
  );
}

function SourceCoverage({ metrics }: { metrics: ComparisonMetrics }) {
  const [showDomains, setShowDomains] = useState(false);

  return (
    <div className="rounded-xl bg-surface-light border border-border p-4">
      <div className="flex items-center justify-between mb-3">
        <h4 className="text-sm font-medium text-text-secondary">Source Coverage</h4>
        <button
          onClick={() => setShowDomains(!showDomains)}
          className="text-xs text-text-muted hover:text-text-secondary transition-colors"
        >
          {showDomains ? 'Hide' : 'Show'} domains
        </button>
      </div>

      <div className="flex gap-2 flex-wrap">
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium bg-primary/15 text-primary-light">
          <ArrowUpRight className="w-3.5 h-3.5" />
          Pipeline only: {metrics.pipeline_exclusive.urls.length}
        </span>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium bg-accent-green/15 text-accent-green">
          <CheckCircle2 className="w-3.5 h-3.5" />
          Shared: {metrics.overlap.urls.length}
        </span>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium bg-accent-yellow/15 text-accent-yellow">
          <ArrowDownRight className="w-3.5 h-3.5" />
          Research only: {metrics.research_exclusive.urls.length}
        </span>
      </div>

      {showDomains && (
        <div className="mt-3 space-y-2 text-xs">
          {metrics.overlap.domains.length > 0 && (
            <div>
              <span className="text-accent-green font-medium">Shared: </span>
              <span className="text-text-muted">{metrics.overlap.domains.join(', ')}</span>
            </div>
          )}
          {metrics.pipeline_exclusive.domains.length > 0 && (
            <div>
              <span className="text-primary-light font-medium">Pipeline only: </span>
              <span className="text-text-muted">{metrics.pipeline_exclusive.domains.join(', ')}</span>
            </div>
          )}
          {metrics.research_exclusive.domains.length > 0 && (
            <div>
              <span className="text-accent-yellow font-medium">Research only: </span>
              <span className="text-text-muted">{metrics.research_exclusive.domains.join(', ')}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function CapabilitiesTable() {
  const capabilities = [
    { name: 'Probability Estimate', pipeline: true, research: false },
    { name: 'Evidence Categorization', pipeline: true, research: false },
    { name: 'Cross-Platform Data', pipeline: true, research: false },
    { name: 'Structured Assessment', pipeline: true, research: false },
    { name: 'Narrative Report', pipeline: true, research: true },
    { name: 'Source Citations', pipeline: true, research: true },
  ];

  return (
    <div className="rounded-xl bg-surface-light border border-border p-4">
      <h4 className="text-sm font-medium text-text-secondary mb-3">Capabilities</h4>
      <div className="space-y-1.5">
        {capabilities.map(cap => (
          <div key={cap.name} className="flex items-center justify-between py-1.5 px-2 rounded-lg hover:bg-surface-lighter transition-colors">
            <span className="text-sm text-text-secondary">{cap.name}</span>
            <div className="flex items-center gap-8">
              <div className="w-16 text-center">
                {cap.pipeline
                  ? <CheckCircle2 className="w-4 h-4 text-accent-green inline" />
                  : <Minus className="w-4 h-4 text-text-muted inline" />}
              </div>
              <div className="w-16 text-center">
                {cap.research
                  ? <CheckCircle2 className="w-4 h-4 text-accent-green inline" />
                  : <Minus className="w-4 h-4 text-text-muted inline" />}
              </div>
            </div>
          </div>
        ))}
        {/* Column headers at bottom for clean look */}
        <div className="flex items-center justify-end pt-1 border-t border-border/50">
          <div className="flex items-center gap-8">
            <span className="w-16 text-center text-xs text-primary-light font-medium">Pipeline</span>
            <span className="w-16 text-center text-xs text-accent-yellow font-medium">Research</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function SideBySideReports({ pipelineReport, researchReport }: {
  pipelineReport: string;
  researchReport: string;
}) {
  return (
    <div className="rounded-xl bg-surface-light border border-border overflow-hidden">
      <h4 className="text-sm font-medium text-text-secondary p-4 pb-0">Reports</h4>
      <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-border">
        <div className="p-4">
          <div className="flex items-center gap-2 mb-3">
            <span className="text-xs font-medium text-primary-light px-2 py-0.5 rounded bg-primary/15">Pipeline Report</span>
            <span className="text-xs text-text-muted">{wordCount(pipelineReport).toLocaleString()} words</span>
          </div>
          <div className="prose max-w-none text-text-secondary max-h-[500px] overflow-y-auto text-sm">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{pipelineReport}</ReactMarkdown>
          </div>
        </div>
        <div className="p-4">
          <div className="flex items-center gap-2 mb-3">
            <span className="text-xs font-medium text-accent-yellow px-2 py-0.5 rounded bg-accent-yellow/15">Research Report</span>
            <span className="text-xs text-text-muted">{wordCount(researchReport).toLocaleString()} words</span>
          </div>
          <div className="prose max-w-none text-text-secondary max-h-[500px] overflow-y-auto text-sm">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{researchReport}</ReactMarkdown>
          </div>
        </div>
      </div>
    </div>
  );
}

// --- Main component ---

type ComparisonState = 'idle' | 'loading' | 'done' | 'error';

export function ResearchComparison({ analysis, onAnalysisUpdate }: ResearchComparisonProps) {
  // Only treat as existing result if time_ms is set (null means a previous error was stored)
  const hasExistingResult = !!analysis.tavily_research_result && analysis.tavily_research_time_ms != null;
  const [state, setState] = useState<ComparisonState>(hasExistingResult ? 'done' : 'idle');
  const [isOpen, setIsOpen] = useState(hasExistingResult);
  const [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Compute metrics when result exists
  const metrics = state === 'done' ? computeMetrics(analysis) : null;

  // Cleanup timer on unmount
  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, []);

  const handleRunComparison = async (force = false) => {
    setState('loading');
    setError(null);
    setElapsed(0);

    // Start elapsed timer
    const startTime = Date.now();
    timerRef.current = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startTime) / 1000));
    }, 1000);

    try {
      await triggerComparison(analysis._id, force);

      // Refresh analysis to get the stored result
      const updated = await getAnalysis(analysis._id);
      onAnalysisUpdate(updated);

      setState('done');
      setIsOpen(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Comparison failed');
      setState('error');
    } finally {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
    }
  };

  const formatTime = (ms: number) => `${(ms / 1000).toFixed(1)}s`;

  // Header summary text
  const summaryText = metrics
    ? `${metrics.pipeline.source_count} vs ${metrics.research.source_count} sources \u00b7 ${formatTime(metrics.pipeline.time_ms)} vs ${formatTime(metrics.research.time_ms)}`
    : null;

  return (
    <div className="mt-8 rounded-xl border border-border overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between p-4 bg-surface-light">
        <button
          onClick={() => state === 'done' && setIsOpen(!isOpen)}
          className={`flex items-center gap-2 ${state === 'done' ? 'cursor-pointer hover:opacity-80' : 'cursor-default'}`}
        >
          <FlaskConical className="w-5 h-5 text-accent-yellow" />
          <span className="font-medium">Research API Comparison</span>
          {summaryText && (
            <span className="text-sm text-text-muted ml-1">{summaryText}</span>
          )}
          {state === 'done' && (
            isOpen
              ? <ChevronDown className="w-4 h-4 text-text-muted ml-1" />
              : <ChevronRight className="w-4 h-4 text-text-muted ml-1" />
          )}
        </button>

        {state === 'idle' && (
          <button
            onClick={() => handleRunComparison()}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-accent-yellow/15 text-accent-yellow
                       hover:bg-accent-yellow/25 transition-colors text-sm font-medium"
          >
            <Play className="w-4 h-4" />
            Run Comparison
          </button>
        )}

        {state === 'loading' && (
          <div className="flex items-center gap-2 text-sm text-text-muted">
            <Loader2 className="w-4 h-4 animate-spin text-accent-yellow" />
            Running Research API... {elapsed}s
          </div>
        )}

        {state === 'error' && (
          <button
            onClick={() => handleRunComparison()}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-accent-red/15 text-accent-red
                       hover:bg-accent-red/25 transition-colors text-sm font-medium"
          >
            <Play className="w-4 h-4" />
            Retry
          </button>
        )}

        {state === 'done' && (
          <button
            onClick={() => handleRunComparison(true)}
            className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-surface-lighter text-text-muted
                       hover:bg-surface-lighter hover:text-text-secondary transition-colors text-xs"
          >
            <Play className="w-3 h-3" />
            Re-run
          </button>
        )}
      </div>

      {/* Idle description */}
      {state === 'idle' && (
        <div className="px-4 pb-4 bg-surface-light border-t border-border/30">
          <p className="text-sm text-text-muted">
            Run the same market question through Tavily's Research API for a side-by-side comparison
            of sources, coverage, and output quality.
          </p>
        </div>
      )}

      {/* Error message */}
      {state === 'error' && error && (
        <div className="px-4 pb-4 bg-surface-light border-t border-border/30">
          <p className="text-sm text-accent-red">{error}</p>
        </div>
      )}

      {/* Results dashboard */}
      {state === 'done' && isOpen && metrics && (
        <div className="p-4 bg-surface space-y-4">
          {/* A. Performance Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <MetricCard
              icon={Clock}
              label="Execution Time"
              pipelineValue={formatTime(metrics.pipeline.time_ms)}
              researchValue={formatTime(metrics.research.time_ms)}
            />
            <MetricCard
              icon={FileSearch}
              label="Sources Found"
              pipelineValue={String(metrics.pipeline.source_count)}
              researchValue={String(metrics.research.source_count)}
            />
            <MetricCard
              icon={Coins}
              label="Tavily Credits"
              pipelineValue={String(metrics.pipeline.credits)}
              researchValue="4-110"
              researchLabel="Research (mini)"
            />
            <MetricCard
              icon={FileText}
              label="Report Length"
              pipelineValue={`${metrics.pipeline.report_words.toLocaleString()} words`}
              researchValue={`${metrics.research.report_words.toLocaleString()} words`}
            />
          </div>

          {/* B. Source Coverage */}
          <SourceCoverage metrics={metrics} />

          {/* C. Capabilities */}
          <CapabilitiesTable />

          {/* D. Side-by-Side Reports */}
          <SideBySideReports
            pipelineReport={analysis.report || 'No report generated.'}
            researchReport={analysis.tavily_research_result || 'No research report.'}
          />
        </div>
      )}
    </div>
  );
}
