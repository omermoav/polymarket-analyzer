/** API client for the Polymarket analyzer backend. */

import type { Analysis, AnalyzeResponse, ComparisonResponse, EventMarkets, ProgressUpdate } from './types';

const API_BASE = import.meta.env.VITE_API_URL || '/api';
const WS_BASE = import.meta.env.VITE_WS_URL || `ws://${window.location.host}/ws`;

export async function fetchEventMarkets(url: string): Promise<EventMarkets> {
  const response = await fetch(
    `${API_BASE}/event/markets?url=${encodeURIComponent(url)}`,
  );
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export async function startAnalysis(
  url: string,
  marketId?: string,
): Promise<AnalyzeResponse> {
  const body: Record<string, string> = { url };
  if (marketId) body.market_id = marketId;

  const response = await fetch(`${API_BASE}/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export async function getAnalysis(id: string): Promise<Analysis> {
  const response = await fetch(`${API_BASE}/analysis/${id}`);
  if (!response.ok) {
    throw new Error(`Analysis not found (${response.status})`);
  }
  return response.json();
}

export async function listAnalyses(limit = 20, skip = 0): Promise<Analysis[]> {
  const response = await fetch(`${API_BASE}/analyses?limit=${limit}&skip=${skip}`);
  if (!response.ok) {
    throw new Error(`Failed to list analyses (${response.status})`);
  }
  return response.json();
}

export async function getAnalysisLogs(id: string): Promise<{ analysis_id: string; logs: any[] }> {
  const response = await fetch(`${API_BASE}/analysis/${id}/logs`);
  if (!response.ok) {
    throw new Error(`Failed to get logs (${response.status})`);
  }
  return response.json();
}

export async function triggerComparison(id: string, force = false): Promise<ComparisonResponse> {
  const url = force
    ? `${API_BASE}/analysis/${id}/compare?force=true`
    : `${API_BASE}/analysis/${id}/compare`;
  const response = await fetch(url, {
    method: 'POST',
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Comparison failed' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export function connectWebSocket(
  analysisId: string,
  onMessage: (data: ProgressUpdate) => void,
  onClose?: () => void,
): WebSocket {
  const ws = new WebSocket(`${WS_BASE}/analysis/${analysisId}`);

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      onMessage(data);
    } catch (e) {
      console.error('WebSocket parse error:', e);
    }
  };

  ws.onclose = () => {
    onClose?.();
  };

  ws.onerror = (error) => {
    console.error('WebSocket error:', error);
  };

  return ws;
}
