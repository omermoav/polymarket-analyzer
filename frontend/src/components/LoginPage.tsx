import { useState } from 'react';
import { Activity, ArrowRight, Loader2 } from 'lucide-react';
import { login } from '../api';

interface LoginPageProps {
  onLogin: (email: string) => void;
}

export function LoginPage({ onLogin }: LoginPageProps) {
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    const trimmed = email.trim().toLowerCase();
    if (!trimmed || !trimmed.includes('@')) {
      setError('Please enter a valid email address');
      return;
    }

    setIsLoading(true);
    try {
      const response = await login(trimmed);
      onLogin(response.email);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex p-3 rounded-xl bg-primary/20 mb-4">
            <Activity className="w-8 h-8 text-primary-light" />
          </div>
          <h1 className="text-2xl font-bold text-text-primary">
            Polymarket Analyzer
          </h1>
          <p className="text-sm text-text-muted mt-1">
            Sign in to start analyzing prediction markets
          </p>
        </div>

        {/* Login form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="email" className="block text-sm font-medium text-text-secondary mb-1.5">
              Email address
            </label>
            <input
              id="email"
              type="email"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setError('');
              }}
              placeholder="you@example.com"
              className="w-full px-4 py-3 rounded-xl bg-surface-light border border-border
                         text-text-primary placeholder-text-muted
                         focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent
                         transition-all duration-200"
              disabled={isLoading}
              autoFocus
            />
          </div>

          {error && (
            <p className="text-sm text-accent-red">{error}</p>
          )}

          <button
            type="submit"
            disabled={isLoading || !email.trim()}
            className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-xl
                       bg-primary hover:bg-primary-dark disabled:opacity-50 disabled:hover:bg-primary
                       text-white font-medium transition-colors duration-200"
          >
            {isLoading ? (
              <Loader2 className="w-5 h-5 animate-spin" />
            ) : (
              <>
                Continue
                <ArrowRight className="w-4 h-4" />
              </>
            )}
          </button>
        </form>

        <p className="text-xs text-text-muted text-center mt-6">
          No password needed — just your email to keep sessions separate.
        </p>
      </div>
    </div>
  );
}
