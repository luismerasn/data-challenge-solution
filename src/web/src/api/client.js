const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export class ApiClientError extends Error {
  constructor(status, title, detail) {
    super(detail || title || `Error HTTP ${status}`);
    this.name = 'ApiClientError';
    this.status = status;
    this.title = title;
    this.detail = detail;
  }
}

async function requestJson(path, params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== '') {
      search.set(key, String(val));
    }
  });
  const qs = search.toString();
  const url = `${API_BASE}${path}${qs ? `?${qs}` : ''}`;

  const resp = await fetch(url, {
    method: 'GET',
    headers: { Accept: 'application/json, application/problem+json' },
  });

  if (!resp.ok) {
    let title = `Error ${resp.status}`;
    let detail = resp.statusText;
    try {
      const problem = await resp.json();
      if (problem && typeof problem === 'object') {
        title = problem.title || title;
        detail = problem.detail || detail;
      }
    } catch {
      // Ignorar si el cuerpo no es JSON
    }
    throw new ApiClientError(resp.status, title, detail);
  }

  return resp.json();
}

export function fetchFreshness() {
  return requestJson('/v1/meta/freshness');
}

export function fetchDailyKpis(country, from, to) {
  return requestJson('/v1/kpis/daily', { country, from, to });
}

export function fetchTopProducts(country, from, to, limit = 10) {
  return requestJson('/v1/products/top', { country, from, to, limit });
}

export function fetchStores(country) {
  return requestJson('/v1/stores', { country });
}

export function fetchStoreKpis(storeCode, from, to) {
  return requestJson(`/v1/stores/${encodeURIComponent(storeCode)}/kpis`, { from, to });
}
