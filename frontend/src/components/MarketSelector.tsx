import { ArrowLeft, TrendingUp, BarChart3, Calendar, ChevronRight } from 'lucide-react';
import type { MarketOption } from '../types';

interface MarketSelectorProps {
  title: string;
  markets: MarketOption[];
  onSelect: (marketId: string) => void;
  onBack: () => void;
}

function formatVolume(volume: number): string {
  if (volume >= 1_000_000) return `$${(volume / 1_000_000).toFixed(1)}M`;
  if (volume >= 1_000) return `$${(volume / 1_000).toFixed(0)}K`;
  return `$${volume.toFixed(0)}`;
}

function formatDate(dateStr: string): string {
  if (!dateStr) return '';
  try {
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  } catch {
    return dateStr;
  }
}

function probabilityColor(p: number): string {
  if (p >= 0.7) return 'text-accent-green';
  if (p >= 0.4) return 'text-accent-yellow';
  return 'text-accent-red';
}

export function MarketSelector({ title, markets, onSelect, onBack }: MarketSelectorProps) {
  return (
    <div className="w-full max-w-3xl mx-auto">
      {/* Header */}
      <div className="mb-8">
        <button
          onClick={onBack}
          className="flex items-center gap-1.5 text-sm text-text-secondary hover:text-text-primary
                     transition-colors mb-4"
        >
          <ArrowLeft className="w-4 h-4" />
          Back
        </button>
        <h2 className="text-2xl font-bold text-text-primary mb-2">
          Select a Market
        </h2>
        <p className="text-text-secondary">
          <span className="font-medium text-text-primary">{title}</span>
          {' '}has {markets.length} market{markets.length !== 1 ? 's' : ''}.
          Choose one to analyze.
        </p>
      </div>

      {/* Market Cards */}
      <div className="space-y-3">
        {markets.map((market) => (
          <button
            key={market.market_id}
            onClick={() => onSelect(market.market_id)}
            className="w-full text-left p-5 rounded-xl bg-surface border border-border/50
                       hover:border-primary/40 hover:bg-surface-light hover:shadow-lg hover:shadow-primary/5
                       transition-all duration-200 group cursor-pointer"
          >
            <div className="flex items-start gap-4">
              {/* Probability */}
              <div className="flex-shrink-0 text-center min-w-[70px]">
                <div className={`text-3xl font-bold ${probabilityColor(market.probability)}`}>
                  {market.probability > 0 && market.probability < 0.01
                    ? '<1%'
                    : `${(market.probability * 100).toFixed(0)}%`}
                </div>
                <div className="text-xs text-text-muted mt-0.5">
                  {market.outcomes[0] || 'Yes'}
                </div>
              </div>

              {/* Question & Meta */}
              <div className="flex-1 min-w-0">
                <p className="font-medium text-text-primary text-base leading-snug mb-2 pr-6">
                  {market.question}
                </p>
                <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-muted">
                  <span className="flex items-center gap-1">
                    <BarChart3 className="w-3.5 h-3.5" />
                    {formatVolume(market.volume)} vol
                  </span>
                  {market.end_date && (
                    <span className="flex items-center gap-1">
                      <Calendar className="w-3.5 h-3.5" />
                      Closes {formatDate(market.end_date)}
                    </span>
                  )}
                  {market.outcomes.length > 0 && (
                    <span className="flex items-center gap-1">
                      <TrendingUp className="w-3.5 h-3.5" />
                      {market.outcomes.join(' / ')}
                    </span>
                  )}
                </div>
              </div>

              {/* Arrow indicator */}
              <div className="flex-shrink-0 self-center">
                <ChevronRight className="w-5 h-5 text-text-muted group-hover:text-primary-light transition-colors" />
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
