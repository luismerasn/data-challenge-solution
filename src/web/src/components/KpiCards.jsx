import React from 'react';
import { formatCurrency, formatInt } from '../utils/format';

export default function KpiCards({ dailyKpis }) {
  if (!dailyKpis) return null;

  const { totals, days } = dailyKpis;
  const activeDays = days.filter((d) => d.has_data).length;
  const avgTicketEur = totals.tickets > 0 ? totals.sales_net_eur / totals.tickets : 0;
  const unitsPerTicket = totals.tickets > 0 ? totals.sales_units / totals.tickets : 0;
  const returnEurRatio =
    totals.sales_net_eur > 0
      ? ((totals.returns_net_eur / totals.sales_net_eur) * 100).toFixed(2)
      : '0.00';

  return (
    <section className="kpi-grid" aria-label="Indicadores clave del país">
      <article className="kpi-card accent-primary">
        <div className="kpi-header">
          <span className="kpi-title">Ventas Netas (EUR)</span>
          <span className="kpi-tag mono">SIN IMPUESTOS</span>
        </div>
        <div className="kpi-value mono">{formatCurrency(totals.sales_net_eur, 'EUR')}</div>
        <div className="kpi-foot">
          <span>Días con actividad:</span>
          <strong className="mono">{activeDays} / {days.length}</strong>
        </div>
      </article>

      <article className="kpi-card accent-amber">
        <div className="kpi-header">
          <span className="kpi-title">Devoluciones Netas (EUR)</span>
          <span className="kpi-tag mono">IMPORTE DEVUELTO</span>
        </div>
        <div className="kpi-value mono">{formatCurrency(totals.returns_net_eur, 'EUR')}</div>
        <div className="kpi-foot">
          <span>Peso sobre ventas:</span>
          <strong className="mono">{returnEurRatio} %</strong>
        </div>
      </article>

      <article className="kpi-card accent-teal">
        <div className="kpi-header">
          <span className="kpi-title">Tickets de Venta</span>
          <span className="kpi-tag mono">TICKET MEDIO</span>
        </div>
        <div className="kpi-value mono">{formatInt(totals.tickets)}</div>
        <div className="kpi-foot">
          <span>Ticket medio neto:</span>
          <strong className="mono">{formatCurrency(avgTicketEur, 'EUR')}</strong>
        </div>
      </article>

      <article className="kpi-card accent-slate">
        <div className="kpi-header">
          <span className="kpi-title">Unidades Vendidas</span>
          <span className="kpi-tag mono">VOLUMEN</span>
        </div>
        <div className="kpi-value mono">{formatInt(totals.sales_units)}</div>
        <div className="kpi-foot">
          <span>Unidades / ticket:</span>
          <strong className="mono">{unitsPerTicket.toFixed(2)}</strong>
        </div>
      </article>
    </section>
  );
}
