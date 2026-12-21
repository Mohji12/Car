/** Production API origin. Override with VITE_API_BASE_URL for local backends. */
function resolveApiBaseUrl(): string {
  const fromEnv = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (fromEnv?.trim()) {
    return fromEnv.trim().replace(/\/+$/, '');
  }
  // Built app on new.carwebs.co.uk should call same-origin /api (nginx proxies to :5000).
  if (import.meta.env.PROD) {
    return '';
  }
  return 'https://new.carwebs.co.uk';
}

export const API_BASE_URL = resolveApiBaseUrl();

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}
