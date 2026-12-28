import React, { useState } from 'react';
import { formatCurrency, formatInt } from '../utils/format';

export default function DailyTrendChart({ dailyKpis }) {
  const [hoverIdx, setHoverIdx] = useState(null);

  if (!dailyKpis || !dailyKpis.days || dailyKpis.days.length === 0) {
    return null;
  }

  const days = dailyKpis.days;
  const maxVal = Math.max(
    1,
    ...days.map((d) => Math.max(d.sales_net_eur || 0, d.returns_net_eur || 0))
  );

  const width = 880;
  const height = 250;
  const padLeft = 68;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 36;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const slotW = plotW / days.length;
  const barW = Math.max(3, Math.min(22, slotW * 0.62));
  const retBarW = Math.max(2, Math.min(10, barW * 0.48));

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => ({
    val: maxVal * t,
    y: padTop + plotH - t * plotH,
  }));

  const labelStep = Math.max(1, Math.ceil(days.length / 8));
  const hovered = hoverIdx !== null && days[hoverIdx] ? days[hoverIdx] : null;

  return (
    <section className="panel chart-panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Evolución Diaria de Ventas y Devoluciones ({dailyKpis.country})</h2>
          <p className="panel-subtitle">
            Importes netos en EUR · Incluye todos los días del calendario ({days.length} días)
          </p>
        </div>
        <div className="chart-legend">
          <span className="legend-item">
            <span className="legend-swatch swatch-sales" /> Ventas Netas
          </span>
          <span className="legend-item">
            <span className="legend-swatch swatch-returns" /> Devoluciones
          </span>
          <span className="legend-item">
            <span className="legend-swatch swatch-empty" /> Sin actividad (has_data: false)
          </span>
        </div>
      </div>

      <div className="chart-wrapper">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="trend-svg"
          role="img"
          aria-label="Gráfico diario de ventas y devoluciones"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {yTicks.map((tk, idx) => (
            <g key={idx}>
              <line
                x1={padLeft}
                x2={width - padRight}
                y1={tk.y}
                y2={tk.y}
                className="grid-line"
              />
              <text x={padLeft - 8} y={tk.y + 4} textAnchor="end" className="axis-label mono">
                {tk.val >= 1000 ? `${(tk.val / 1000).toFixed(0)}k €` : `${tk.val.toFixed(0)} €`}
              </text>
            </g>
          ))}

          {days.map((d, i) => {
            const cx = padLeft + i * slotW + slotW / 2;
            const salesH = (Math.max(0, d.sales_net_eur) / maxVal) * plotH;
            const retH = (Math.max(0, d.returns_net_eur) / maxVal) * plotH;
            const isHovered = hoverIdx === i;

            return (
              <g key={d.date} onMouseEnter={() => setHoverIdx(i)} className="bar-group">
                <rect
                  x={padLeft + i * slotW}
                  y={padTop}
                  width={slotW}
                  height={plotH}
                  className={`slot-hit ${isHovered ? 'hovered' : ''}`}
                />
                {!d.has_data ? (
                  <rect
                    x={cx - barW / 2}
                    y={padTop + 4}
                    width={barW}
                    height={plotH - 4}
                    rx="2"
                    className="bar-no-data"
                  />
                ) : (
                  <>
                    <rect
                      x={cx - barW / 2}
                      y={padTop + plotH - salesH}
                      width={barW}
                      height={Math.max(salesH, 1.5)}
                      rx="2"
                      className="bar-sales"
                    />
                    {d.returns_net_eur > 0 && (
                      <rect
                        x={cx - retBarW / 2}
                        y={padTop + plotH - retH}
                        width={retBarW}
                        height={Math.max(retH, 1.5)}
                        rx="1.5"
                        className="bar-returns"
                      />
                    )}
                  </>
                )}

                {(i % labelStep === 0 || i === days.length - 1) && (
                  <text
                    x={cx}
                    y={height - 10}
                    textAnchor="middle"
                    className="axis-label mono"
                  >
                    {d.date.slice(5)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>

        <div className="chart-inspector">
          {hovered ? (
            <div className="inspector-row">
              <span className="inspector-date mono">{hovered.date}</span>
              <span className={`badge ${hovered.has_data ? 'badge-ok' : 'badge-muted'}`}>
                {hovered.has_data ? 'Con actividad' : 'has_data: false'}
              </span>
              <span>
                Ventas: <strong className="mono">{formatCurrency(hovered.sales_net_eur, 'EUR')}</strong>
              </span>
              <span>
                Devoluciones: <strong className="mono">{formatCurrency(hovered.returns_net_eur, 'EUR')}</strong>
              </span>
              <span>
                Tickets: <strong className="mono">{formatInt(hovered.tickets)}</strong>
              </span>
              <span>
                Unidades: <strong className="mono">{formatInt(hovered.sales_units)}</strong>
              </span>
            </div>
          ) : (
            <div className="inspector-hint">
              Pasa el cursor sobre cualquier barra del gráfico para inspeccionar el detalle diario.
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
