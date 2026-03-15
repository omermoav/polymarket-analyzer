import { useState, useCallback, useRef, useEffect } from 'react';
import { Activity, LogOut } from 'lucide-react';
import { UrlInput } from './components/UrlInput';
import { ProgressTracker } from './components/ProgressTracker';
import { ReportView } from './components/ReportView';
import { AnalysisHistory } from './components/AnalysisHistory';
import { MarketSelector } from './components/MarketSelector';
import { LoginPage } from './components/LoginPage';
import { startAnalysis, getAnalysis, connectWebSocket, fetchEventMarkets, getStoredAuth, logout } from './api';
import type { Analysis, EventMarkets, ProgressUpdate } from './types';

type View = 'input' | 'select' | 'progress' | 'report';

function App() {
  const [userEmail, setUserEmail] = useState<string | null>(() => {
    return getStoredAuth()?.email ?? null;
  });

  const handleLogout = useCallback(() => {
    logout();
    setUserEmail(null);
  }, []);

  if (!userEmail) {
    return <LoginPage onLogin={(email) => setUserEmail(email)} />;
  }

  return <AuthenticatedApp userEmail={userEmail} onLogout={handleLogout} />;
}

function AuthenticatedApp({ userEmail, onLogout }: { userEmail: string; onLogout: () => void }) {
  const [view, setView] = useState<View>('input');
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [progress, setProgress] = useState<ProgressUpdate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [refreshTrigger, setRefreshTrigger] = useState(0);
  const wsRef = useRef<WebSocket | null>(null);
  const activeAnalysisIdRef = useRef<string | null>(null);
  const hasTransitionedRef = useRef(false);

  // Market selection state
  const [pendingUrl, setPendingUrl] = useState<string>('');
  const [eventMarkets, setEventMarkets] = useState<EventMarkets | null>(null);

  // Clean up WebSocket on unmount
  useEffect(() => {
    return () => {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, []);

  // Helper: transition to report view (idempotent)
  const transitionToReport = useCallback((full: Analysis) => {
    if (hasTransitionedRef.current) return;
    hasTransitionedRef.current = true;
    setAnalysis(full);
    setView('report');
    setRefreshTrigger((t) => t + 1);
  }, []);

  // Helper: poll for completed analysis (fallback when WebSocket closes)
  const pollForResult = useCallback((analysisId: string, attempts = 0) => {
    if (hasTransitionedRef.current || attempts >= 10) {
      if (attempts >= 10 && !hasTransitionedRef.current) {
        setError('Analysis timed out. Check history for results.');
        setView('input');
      }
      return;
    }
    setTimeout(() => {
      getAnalysis(analysisId)
        .then((full) => {
          if (full.status === 'completed' || full.status === 'failed') {
            transitionToReport(full);
          } else {
            pollForResult(analysisId, attempts + 1);
          }
        })
        .catch(() => {
          pollForResult(analysisId, attempts + 1);
        });
    }, 3000);
  }, [transitionToReport]);

  // Start the pipeline for a given URL + optional marketId, then wire WebSocket
  const launchPipeline = useCallback(async (url: string, marketId?: string) => {
    hasTransitionedRef.current = false;

    const response = await startAnalysis(url, marketId);
    activeAnalysisIdRef.current = response.analysis_id;
    setProgress(null);
    setView('progress');

    // Connect WebSocket for real-time progress
    if (wsRef.current) {
      wsRef.current.close();
    }

    wsRef.current = connectWebSocket(
      response.analysis_id,
      (data) => {
        setProgress(data);

        // When pipeline completes or fails, fetch full analysis
        if (data.status === 'completed' || data.status === 'failed') {
          getAnalysis(response.analysis_id)
            .then((full) => {
              transitionToReport(full);
            })
            .catch((err) => {
              if (!hasTransitionedRef.current) {
                setError(`Failed to load results: ${err.message}`);
                setView('input');
              }
            });
        }
      },
      () => {
        // WebSocket closed — poll for result as fallback
        wsRef.current = null;
        if (!hasTransitionedRef.current && activeAnalysisIdRef.current) {
          getAnalysis(activeAnalysisIdRef.current)
            .then((full) => {
              if (full.status === 'completed' || full.status === 'failed') {
                transitionToReport(full);
              } else {
                pollForResult(activeAnalysisIdRef.current!);
              }
            })
            .catch(() => {
              pollForResult(activeAnalysisIdRef.current!);
            });
        }
      },
    );
  }, [transitionToReport, pollForResult]);

  // URL submission: fetch markets first, then decide flow
  const handleSubmit = useCallback(async (url: string) => {
    setError(null);
    setIsSubmitting(true);

    try {
      // Fetch available markets for this event
      const eventData = await fetchEventMarkets(url);
      setPendingUrl(url);

      if (eventData.markets.length <= 1) {
        // Single market — go straight to pipeline
        await launchPipeline(url, eventData.markets[0]?.market_id);
      } else {
        // Multiple markets — show selection UI
        setEventMarkets(eventData);
        setView('select');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start analysis');
      setView('input');
    } finally {
      setIsSubmitting(false);
    }
  }, [launchPipeline]);

  // User selects a market from the selector
  const handleMarketSelect = useCallback(async (marketId: string) => {
    setError(null);
    try {
      await launchPipeline(pendingUrl, marketId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start analysis');
      setView('input');
    }
  }, [pendingUrl, launchPipeline]);

  const handleSelectHistory = useCallback(async (id: string) => {
    setError(null);
    hasTransitionedRef.current = false;
    try {
      const full = await getAnalysis(id);

      if (full.status === 'running') {
        // Re-connect WebSocket for in-progress analysis
        activeAnalysisIdRef.current = id;
        setProgress(null);
        setView('progress');

        if (wsRef.current) {
          wsRef.current.close();
        }

        wsRef.current = connectWebSocket(
          id,
          (data) => {
            setProgress(data);
            if (data.status === 'completed' || data.status === 'failed') {
              getAnalysis(id)
                .then((updated) => {
                  transitionToReport(updated);
                })
                .catch(() => {});
            }
          },
          () => {
            wsRef.current = null;
            if (!hasTransitionedRef.current && activeAnalysisIdRef.current) {
              getAnalysis(activeAnalysisIdRef.current)
                .then((updated) => {
                  if (updated.status === 'completed' || updated.status === 'failed') {
                    transitionToReport(updated);
                  } else {
                    pollForResult(activeAnalysisIdRef.current!);
                  }
                })
                .catch(() => {
                  pollForResult(activeAnalysisIdRef.current!);
                });
            }
          },
        );
      } else {
        setAnalysis(full);
        setView('report');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load analysis');
    }
  }, [transitionToReport, pollForResult]);

  const handleAnalysisUpdate = useCallback((updated: Analysis) => {
    setAnalysis(updated);
  }, []);

  const handleNewAnalysis = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    hasTransitionedRef.current = true; // Prevent any pending polls from transitioning
    activeAnalysisIdRef.current = null;
    setView('input');
    setAnalysis(null);
    setProgress(null);
    setError(null);
    setPendingUrl('');
    setEventMarkets(null);
  }, []);

  return (
    <div className="min-h-screen">
      {/* Header */}
      <header className="border-b border-border/50 bg-surface/50 backdrop-blur-sm sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex items-center justify-between w-full">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-primary/20">
                <Activity className="w-6 h-6 text-primary-light" />
              </div>
              <div>
                <h1 className="text-lg font-semibold text-text-primary">
                  Polymarket Analyzer
                </h1>
                <p className="text-xs text-text-muted">
                  Multi-agent prediction market intelligence
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className="text-sm text-text-muted hidden sm:inline">{userEmail}</span>
              <button
                onClick={onLogout}
                className="p-2 rounded-lg hover:bg-surface-light text-text-muted hover:text-text-primary transition-colors"
                title="Sign out"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {error && (
          <div className="max-w-2xl mx-auto mb-6 p-4 rounded-xl bg-accent-red/10 border border-accent-red/30 text-accent-red text-sm">
            {error}
          </div>
        )}

        {view === 'input' && (
          <div className="flex flex-col lg:flex-row gap-8">
            {/* Input Area */}
            <div className="flex-1">
              <div className="text-center mb-12 mt-12">
                <h2 className="text-4xl font-bold text-text-primary mb-4">
                  Analyze Any{' '}
                  <span className="text-transparent bg-clip-text bg-gradient-to-r from-primary-light to-primary">
                    Prediction Market
                  </span>
                </h2>
                <p className="text-lg text-text-secondary max-w-xl mx-auto">
                  Paste a Polymarket URL to get AI-powered analysis with probability estimates,
                  evidence synthesis, and cross-platform comparison.
                </p>
              </div>
              <UrlInput onSubmit={handleSubmit} isLoading={isSubmitting} />

              {/* Feature highlights */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mt-16 max-w-2xl mx-auto">
                {[
                  { title: '5 AI Agents', desc: 'Specialized pipeline for deep analysis' },
                  { title: 'Cross-Platform', desc: 'Compare across prediction markets' },
                  { title: 'Full Traceability', desc: 'Every API call logged and inspectable' },
                ].map((f) => (
                  <div key={f.title} className="text-center p-4 rounded-xl bg-surface/50 border border-border/30">
                    <p className="font-medium text-text-primary text-sm">{f.title}</p>
                    <p className="text-xs text-text-muted mt-1">{f.desc}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* History Sidebar */}
            <div className="lg:w-80 shrink-0">
              <AnalysisHistory onSelect={handleSelectHistory} refreshTrigger={refreshTrigger} />
            </div>
          </div>
        )}

        {view === 'select' && eventMarkets && (
          <div className="py-8">
            <MarketSelector
              title={eventMarkets.title}
              markets={eventMarkets.markets}
              onSelect={handleMarketSelect}
              onBack={handleNewAnalysis}
            />
          </div>
        )}

        {view === 'progress' && (
          <div className="py-8">
            <ProgressTracker progress={progress} />
          </div>
        )}

        {view === 'report' && analysis && (
          <ReportView analysis={analysis} onNewAnalysis={handleNewAnalysis} onAnalysisUpdate={handleAnalysisUpdate} />
        )}
      </main>
    </div>
  );
}

export default App;
