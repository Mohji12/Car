/** Where the FastAPI backend is served (nginx → :5000). */
export const API_HOST = 'https://new.carwebs.co.uk';

/** Production API origin. Override with VITE_API_BASE_URL for local backends. */
function resolveApiBaseUrl(): string {
  const fromEnv = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (fromEnv?.trim()) {
    return fromEnv.trim().replace(/\/+$/, '');
  }

  if (import.meta.env.DEV) {
    return API_HOST;
  }

  // Production: same-origin /api only on the API host. carwebs.co.uk has no /api proxy → use API_HOST.
  if (typeof window !== 'undefined') {
    const host = window.location.hostname.toLowerCase();
    if (host === 'new.carwebs.co.uk') {
      return '';
    }
  }

  return API_HOST;
}

export const API_BASE_URL = resolveApiBaseUrl();

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}