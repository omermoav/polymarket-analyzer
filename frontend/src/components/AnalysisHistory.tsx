import { useEffect, useState } from 'react';
import { Clock, CheckCircle2, XCircle, Loader2 } from 'lucide-react';
import { listAnalyses } from '../api';
import type { Analysis } from '../types';

interface AnalysisHistoryProps {
  onSelect: (id: string) => void;
  refreshTrigger: number;
}

function StatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'completed':
      return <CheckCircle2 className="w-4 h-4 text-accent-green" />;
    case 'failed':
      return <XCircle className="w-4 h-4 text-accent-red" />;
    case 'running':
      return <Loader2 className="w-4 h-4 text-primary-light animate-spin" />;
    default:
      return <Clock className="w-4 h-4 text-text-muted" />;
  }
}

export function AnalysisHistory({ onSelect, refreshTrigger }: AnalysisHistoryProps) {
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    listAnalyses(10)
      .then(setAnalyses)
      .catch(() => setAnalyses([]))
      .finally(() => setLoading(false));
  }, [refreshTrigger]);

  if (loading) {
    return (
      <div className="text-center py-8 text-text-muted">
        <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2" />
        Loading history...
      </div>
    );
  }

  if (analyses.length === 0) {
    return (
      <div className="text-center py-8 text-text-muted text-sm">
        No previous analyses
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <h3 className="text-sm font-medium text-text-muted uppercase tracking-wider px-1 mb-3">
        Recent Analyses
      </h3>
      {analyses.map((a) => (
        <button
          key={a._id}
          onClick={() => onSelect(a._id)}
          className="w-full text-left p-3 rounded-lg bg-surface hover:bg-surface-light
                     border border-border/50 hover:border-border transition-all duration-200
                     group"
        >
          <div className="flex items-start gap-2">
            <StatusBadge status={a.status} />
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-text-primary truncate group-hover:text-primary-light transition-colors">
                {a.market_data?.question || a.polymarket_url.split('/event/')[1] || 'Unknown'}
              </p>
              <div className="flex items-center gap-2 mt-1">
                <span className="text-xs text-text-muted">
                  {a.created_at ? new Date(a.created_at).toLocaleDateString() : ''}
                </span>
                {a.execution_time_ms && (
                  <span className="text-xs text-text-muted">
                    {(a.execution_time_ms / 1000).toFixed(1)}s
                  </span>
                )}
              </div>
            </div>
          </div>
        </button>
      ))}
    </div>
  );
}
