import React from 'react';
import { formatCurrency, formatInt, formatPercent } from '../utils/format';

export default function StoreExplorer({
  stores,
  selectedStore,
  onSelectStore,
  storeKpis,
  storeLoading,
}) {
  const localCcy = storeKpis?.currency || 'EUR';
  const showDualCurrency = localCcy !== 'EUR';

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Análisis Detallado por Tienda</h2>
          <p className="panel-subtitle">
            Moneda local y conversión a EUR · Región vigente y tasa de devolución (unidades)
          </p>
        </div>

        <div className="store-select-wrap">
          <label htmlFor="store-selector" className="filter-label">Tienda</label>
          <select
            id="store-selector"
            className="store-select mono"
            value={selectedStore}
            onChange={(e) => onSelectStore(e.target.value)}
            disabled={stores.length === 0}
          >
            {stores.map((st) => (
              <option key={st.store_code} value={st.store_code}>
                {st.store_code} · {st.region} ({st.currency})
              </option>
            ))}
          </select>
        </div>
      </div>

      {storeLoading && !storeKpis ? (
        <div className="empty-box">Consultando KPIs de tienda...</div>
      ) : storeKpis ? (
        <>
          <div className="store-summary-strip">
            <div className="store-stat">
              <span className="store-stat-label">Región Vigente</span>
              <strong className="mono">{storeKpis.region}</strong>
            </div>
            <div className="store-stat">
              <span className="store-stat-label">Divisa Local</span>
              <strong className="mono">{localCcy}</strong>
            </div>
            <div className="store-stat">
              <span className="store-stat-label">Ventas Netas ({localCcy})</span>
              <strong className="mono">
                {formatCurrency(storeKpis.totals.sales_net_local, localCcy)}
              </strong>
            </div>
            {showDualCurrency && (
              <div className="store-stat">
                <span className="store-stat-label">Ventas Netas (EUR)</span>
                <strong className="mono">
                  {formatCurrency(storeKpis.totals.sales_net_eur, 'EUR')}
                </strong>
              </div>
            )}
            <div className="store-stat">
              <span className="store-stat-label">Devoluciones ({localCcy})</span>
              <strong className="mono">
                {formatCurrency(storeKpis.totals.returns_net_local, localCcy)}
              </strong>
            </div>
            <div className="store-stat">
              <span className="store-stat-label">Tasa Devolución (Unid.)</span>
              <strong className="mono highlight-rate">
                {formatPercent(storeKpis.totals.returns_rate)}
              </strong>
            </div>
          </div>

          <div className="table-scroll table-compact">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Fecha</th>
                  <th>Estado</th>
                  <th className="num">Tickets</th>
                  <th className="num">Unid. Venta</th>
                  <th className="num">Ventas ({localCcy})</th>
                  <th className="num">Ventas (EUR)</th>
                  <th className="num">Unid. Dev.</th>
                  <th className="num">Devoluciones ({localCcy})</th>
                </tr>
              </thead>
              <tbody>
                {storeKpis.days.map((d) => (
                  <tr key={d.date} className={!d.has_data ? 'row-muted' : ''}>
                    <td className="mono">{d.date}</td>
                    <td>
                      <span className={`badge ${d.has_data ? 'badge-ok' : 'badge-muted'}`}>
                        {d.has_data ? 'Activo' : 'Sin datos'}
                      </span>
                    </td>
                    <td className="num mono">{formatInt(d.tickets)}</td>
                    <td className="num mono">{formatInt(d.sales_units)}</td>
                    <td className="num mono">{formatCurrency(d.sales_net_local, localCcy)}</td>
                    <td className="num mono">{formatCurrency(d.sales_net_eur, 'EUR')}</td>
                    <td className="num mono">{formatInt(d.returns_units)}</td>
                    <td className="num mono">{formatCurrency(d.returns_net_local, localCcy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="empty-box">Selecciona una tienda para inspeccionar su serie diaria.</div>
      )}
    </section>
  );
}
