import { useState } from 'react';
import { Search, Loader2 } from 'lucide-react';

interface UrlInputProps {
  onSubmit: (url: string) => void;
  isLoading: boolean;
}

export function UrlInput({ onSubmit, isLoading }: UrlInputProps) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (!url.includes('polymarket.com/event/')) {
      setError('Please enter a valid Polymarket event URL');
      return;
    }

    onSubmit(url);
  };

  return (
    <form onSubmit={handleSubmit} className="w-full max-w-2xl mx-auto">
      <div className="relative">
        <input
          type="url"
          value={url}
          onChange={(e) => {
            setUrl(e.target.value);
            setError('');
          }}
          placeholder="https://polymarket.com/event/..."
          className="w-full px-5 py-4 pr-14 rounded-xl bg-surface-light border border-border
                     text-text-primary placeholder-text-muted text-lg
                     focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent
                     transition-all duration-200"
          disabled={isLoading}
        />
        <button
          type="submit"
          disabled={isLoading || !url}
          className="absolute right-2 top-1/2 -translate-y-1/2 p-2.5 rounded-lg
                     bg-primary hover:bg-primary-dark disabled:opacity-50 disabled:hover:bg-primary
                     text-white transition-colors duration-200"
        >
          {isLoading ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Search className="w-5 h-5" />
          )}
        </button>
      </div>
      {error && (
        <p className="mt-2 text-sm text-accent-red">{error}</p>
      )}
    </form>
  );
}
