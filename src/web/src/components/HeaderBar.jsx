import React from 'react';
import { formatUtcTimestamp } from '../utils/format';

export default function HeaderBar({ freshness, loading, onRefresh }) {
  return (
    <header className="topbar">
      <div className="topbar-brand">
        <div className="brand-mark" aria-hidden="true">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
            <rect x="3" y="12" width="4" height="9" rx="1" fill="currentColor" opacity="0.65" />
            <rect x="10" y="7" width="4" height="14" rx="1" fill="currentColor" opacity="0.85" />
            <rect x="17" y="3" width="4" height="18" rx="1" fill="currentColor" />
          </svg>
        </div>
        <div>
          <h1 className="brand-title">Retail Sales Lakehouse</h1>
          <p className="brand-subtitle">Cuadro de Mando Analítico · Capa Gold Snowflake</p>
        </div>
      </div>

      <div className="topbar-meta">
        {freshness && (
          <div className="freshness-pill" title={`Última carga Gold: ${formatUtcTimestamp(freshness.loaded_at)}`}>
            <span className="status-dot" />
            <span className="freshness-label">Datos hasta:</span>
            <strong className="mono">{freshness.last_business_date}</strong>
            <span className="freshness-sep">·</span>
            <span className="freshness-ts mono">{formatUtcTimestamp(freshness.loaded_at)}</span>
          </div>
        )}
        <button
          type="button"
          className="btn-refresh"
          onClick={onRefresh}
          disabled={loading}
        >
          <svg
            className={loading ? 'spin' : ''}
            width="15"
            height="15"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M21 12a9 9 0 1 1-2.64-6.36" />
            <polyline points="21 3 21 9 15 9" />
          </svg>
          <span>{loading ? 'Cargando...' : 'Actualizar'}</span>
        </button>
      </div>
    </header>
  );
}
