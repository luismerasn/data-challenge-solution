import React from 'react';
import { formatCurrency, formatInt } from '../utils/format';

const LIMITS = [5, 10, 20];

export default function TopProductsPanel({ topProducts, limit, onLimitChange }) {
  const items = topProducts?.items || [];
  const topSales = items.length > 0 ? Math.max(1, items[0].sales_net_eur) : 1;

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Modelos Más Vendidos ({topProducts?.country || ''})</h2>
          <p className="panel-subtitle">
            Agregado por código de modelo (todas las tallas y colores) · Familia vigente actual
          </p>
        </div>
        <div className="limit-selector">
          {LIMITS.map((n) => (
            <button
              key={n}
              type="button"
              className={`preset-btn mono ${limit === n ? 'active' : ''}`}
              onClick={() => onLimitChange(n)}
            >
              Top {n}
            </button>
          ))}
        </div>
      </div>

      {items.length === 0 ? (
        <div className="empty-box">Sin ventas de productos registradas en este rango de fechas.</div>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th className="col-rank">#</th>
                <th>Modelo</th>
                <th>Familia Actual</th>
                <th className="num">Unidades</th>
                <th className="num">Ventas Netas (EUR)</th>
                <th className="col-share">Peso Relativo</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const pct = Math.max(3, Math.round((item.sales_net_eur / topSales) * 100));
                return (
                  <tr key={item.model_code}>
                    <td className="col-rank mono">{item.rank}</td>
                    <td>
                      <div className="product-cell">
                        <strong>{item.model_name}</strong>
                        <span className="sku-code mono">{item.model_code}</span>
                      </div>
                    </td>
                    <td>
                      <span className="family-pill mono">{item.family}</span>
                    </td>
                    <td className="num mono">{formatInt(item.units)}</td>
                    <td className="num mono">{formatCurrency(item.sales_net_eur, 'EUR')}</td>
                    <td className="col-share">
                      <div className="share-track">
                        <div className="share-fill" style={{ width: `${pct}%` }} />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
