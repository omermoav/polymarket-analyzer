import { CheckCircle2, XCircle, Loader2, Clock, Circle } from 'lucide-react';
import type { ProgressUpdate, AgentProgress } from '../types';

interface ProgressTrackerProps {
  progress: ProgressUpdate | null;
}

const AGENT_INFO: Record<string, { label: string; description: string }> = {
  market_data: { label: 'Market Data', description: 'Fetching market data & classifying' },
  researcher: { label: 'Researcher', description: 'Searching news & analysis' },
  deep_source: { label: 'Deep Source', description: 'Investigating primary sources' },
  analyst: { label: 'Analyst', description: 'Synthesizing evidence & probability' },
  enrichment: { label: 'Enrichment', description: 'Strengthening evidence (low confidence)' },
  report_writer: { label: 'Report Writer', description: 'Generating intelligence report' },
};

const AGENT_ORDER = ['market_data', 'researcher', 'deep_source', 'analyst', 'enrichment', 'report_writer'];

/**
 * Infer whether a "pending" agent should display as "started" based on the
 * pipeline DAG flow. This covers the timing gap between one agent completing
 * and the next agent's log_agent_start() being written to MongoDB.
 *
 * DAG: market_data → [researcher | deep_source] (parallel) → analyst → {enrichment?} → report_writer
 */
function inferDisplayStatus(
  agentName: string,
  agents: Record<string, AgentProgress>,
  pipelineStatus: string,
): string {
  const agent = agents[agentName];
  if (!agent) return 'pending';

  // If the agent already has a real status from the backend, use it
  if (agent.status !== 'pending') return agent.status;

  // Only infer "started" when the pipeline is still running
  if (pipelineStatus !== 'running') return 'pending';

  const done = (name: string) => {
    const s = agents[name]?.status;
    return s === 'completed' || s === 'failed';
  };

  switch (agentName) {
    case 'market_data':
      // First agent — if pipeline is running and it's still pending, it's about to start
      return 'started';
    case 'researcher':
    case 'deep_source':
      return done('market_data') ? 'started' : 'pending';
    case 'analyst':
      return done('researcher') && done('deep_source') ? 'started' : 'pending';
    case 'enrichment':
      // Enrichment is conditional — never infer started, only show real backend status
      return 'pending';
    case 'report_writer':
      // Report writer starts after analyst (or enrichment if it ran)
      return (done('analyst') && (!agents['enrichment'] || done('enrichment'))) ? 'started' : 'pending';
    default:
      return 'pending';
  }
}

function StatusIcon({ status }: { status: string }) {
  switch (status) {
    case 'completed':
      return <CheckCircle2 className="w-6 h-6 text-accent-green" />;
    case 'failed':
      return <XCircle className="w-6 h-6 text-accent-red" />;
    case 'started':
      return <Loader2 className="w-6 h-6 text-primary-light animate-spin" />;
    default:
      return <Circle className="w-6 h-6 text-text-muted" />;
  }
}

export function ProgressTracker({ progress }: ProgressTrackerProps) {
  if (!progress) return null;

  return (
    <div className="w-full max-w-2xl mx-auto space-y-3">
      <div className="text-center mb-6">
        <h2 className="text-xl font-semibold text-text-primary">
          {progress.status === 'completed' ? 'Analysis Complete' :
           progress.status === 'failed' ? 'Analysis Failed' :
           'Analyzing Market...'}
        </h2>
        {progress.execution_time_ms && (
          <p className="text-sm text-text-secondary mt-1 flex items-center justify-center gap-1">
            <Clock className="w-4 h-4" />
            {(progress.execution_time_ms / 1000).toFixed(1)}s
          </p>
        )}
      </div>

      {AGENT_ORDER.map((agentName) => {
        const agent = progress.agents[agentName];
        const info = AGENT_INFO[agentName];
        if (!info) return null;
        // Enrichment is conditional — only show if backend reports it
        if (agentName === 'enrichment' && !agent) return null;
        if (!agent) return null;

        const displayStatus = inferDisplayStatus(agentName, progress.agents, progress.status);

        return (
          <div
            key={agentName}
            className={`flex items-center gap-4 p-4 rounded-xl border transition-all duration-300
              ${displayStatus === 'started'
                ? 'bg-surface-light border-primary/40 shadow-lg shadow-primary/5'
                : displayStatus === 'completed'
                ? 'bg-surface border-accent-green/20'
                : displayStatus === 'failed'
                ? 'bg-surface border-accent-red/20'
                : 'bg-surface border-border opacity-60'
              }`}
          >
            <StatusIcon status={displayStatus} />
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <span className="font-medium text-text-primary">{info.label}</span>
                {agentName === 'enrichment' && (
                  <span className="text-xs px-2 py-0.5 rounded-full bg-orange-500/15 text-orange-400">
                    Conditional
                  </span>
                )}
                {displayStatus === 'started' && (
                  <span className="text-xs px-2 py-0.5 rounded-full bg-primary/20 text-primary-light">
                    Running
                  </span>
                )}
              </div>
              <p className="text-sm text-text-secondary truncate">
                {agent.output_summary || info.description}
              </p>
            </div>
            {agent.duration_ms != null && (
              <span className="text-sm text-text-muted whitespace-nowrap">
                {(agent.duration_ms / 1000).toFixed(1)}s
              </span>
            )}
            {agent.error && (
              <span className="text-xs text-accent-red truncate max-w-48" title={agent.error}>
                {agent.error}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}
