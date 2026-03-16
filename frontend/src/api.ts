/** API client for the Polymarket analyzer backend. */

import type { Analysis, AnalyzeResponse, ComparisonResponse, EventMarkets, JudgeResult, LoginResponse, ProgressUpdate } from './types';

const API_BASE = import.meta.env.VITE_API_URL || '/api';
const WS_PROTOCOL = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
const WS_BASE = import.meta.env.VITE_WS_URL || `${WS_PROTOCOL}//${window.location.host}/ws`;

// --- Auth token management ---

const TOKEN_KEY = 'auth_token';
const EMAIL_KEY = 'auth_email';

export function getStoredAuth(): { token: string; email: string } | null {
  const token = localStorage.getItem(TOKEN_KEY);
  const email = localStorage.getItem(EMAIL_KEY);
  if (token && email) return { token, email };
  return null;
}

export function setStoredAuth(token: string, email: string): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(EMAIL_KEY, email);
}

export function clearStoredAuth(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(EMAIL_KEY);
}

function authHeaders(): Record<string, string> {
  const auth = getStoredAuth();
  if (!auth) return { 'Content-Type': 'application/json' };
  return {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${auth.token}`,
  };
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (response.status === 401) {
    clearStoredAuth();
    window.location.reload();
    throw new Error('Session expired');
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

// --- Auth ---

export async function login(email: string): Promise<LoginResponse> {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Login failed' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  const data: LoginResponse = await response.json();
  setStoredAuth(data.token, data.email);
  return data;
}

export function logout(): void {
  clearStoredAuth();
}

// --- Protected API calls ---

export async function fetchEventMarkets(url: string): Promise<EventMarkets> {
  const response = await fetch(
    `${API_BASE}/event/markets?url=${encodeURIComponent(url)}`,
    { headers: authHeaders() },
  );
  return handleResponse<EventMarkets>(response);
}

export async function startAnalysis(
  url: string,
  marketId?: string,
): Promise<AnalyzeResponse> {
  const body: Record<string, string> = { url };
  if (marketId) body.market_id = marketId;

  const response = await fetch(`${API_BASE}/analyze`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(body),
  });
  return handleResponse<AnalyzeResponse>(response);
}

export async function getAnalysis(id: string): Promise<Analysis> {
  const response = await fetch(`${API_BASE}/analysis/${id}`, {
    headers: authHeaders(),
  });
  return handleResponse<Analysis>(response);
}

export async function listAnalyses(limit = 20, skip = 0): Promise<Analysis[]> {
  const response = await fetch(`${API_BASE}/analyses?limit=${limit}&skip=${skip}`, {
    headers: authHeaders(),
  });
  return handleResponse<Analysis[]>(response);
}

export async function getAnalysisLogs(id: string): Promise<{ analysis_id: string; logs: any[] }> {
  const response = await fetch(`${API_BASE}/analysis/${id}/logs`, {
    headers: authHeaders(),
  });
  return handleResponse<{ analysis_id: string; logs: any[] }>(response);
}

export async function triggerComparison(id: string, force = false): Promise<ComparisonResponse> {
  const url = force
    ? `${API_BASE}/analysis/${id}/compare?force=true`
    : `${API_BASE}/analysis/${id}/compare`;
  const response = await fetch(url, {
    method: 'POST',
    headers: authHeaders(),
  });
  return handleResponse<ComparisonResponse>(response);
}

export async function triggerJudge(id: string, force = false): Promise<JudgeResult> {
  const url = force
    ? `${API_BASE}/analysis/${id}/judge?force=true`
    : `${API_BASE}/analysis/${id}/judge`;
  const response = await fetch(url, {
    method: 'POST',
    headers: authHeaders(),
  });
  return handleResponse<JudgeResult>(response);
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
