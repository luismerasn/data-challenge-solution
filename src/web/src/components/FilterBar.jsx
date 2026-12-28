import React from 'react';
import { COUNTRIES, countRangeDays, shiftIsoDate } from '../utils/format';

const PRESETS = [
  { label: '7D', days: 7 },
  { label: '14D', days: 14 },
  { label: '30D', days: 30 },
  { label: '90D', days: 90 },
];

export default function FilterBar({
  country,
  onCountryChange,
  fromDate,
  toDate,
  maxAnchorDate,
  onRangeChange,
}) {
  const spanDays = countRangeDays(fromDate, toDate);
  const invalidSpan = spanDays <= 0 || spanDays > 92;

  const applyPreset = (days) => {
    const anchor = maxAnchorDate || toDate;
    if (!anchor) return;
    const nextFrom = shiftIsoDate(anchor, -(days - 1));
    onRangeChange(nextFrom, anchor);
  };

  return (
    <section className="filter-bar" aria-label="Filtros globales">
      <div className="filter-group">
        <span className="filter-label">País</span>
        <div className="country-tabs" role="tablist">
          {COUNTRIES.map((c) => (
            <button
              key={c.code}
              type="button"
              role="tab"
              aria-selected={country === c.code}
              className={`country-tab ${country === c.code ? 'active' : ''}`}
              onClick={() => onCountryChange(c.code)}
            >
              <span className="country-code mono">{c.code}</span>
              <span className="country-name">{c.name}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="filter-group filter-dates">
        <div className="date-field">
          <label htmlFor="filter-from" className="filter-label">Desde</label>
          <input
            id="filter-from"
            type="date"
            className="date-input mono"
            value={fromDate}
            onChange={(e) => onRangeChange(e.target.value, toDate)}
          />
        </div>

        <div className="date-field">
          <label htmlFor="filter-to" className="filter-label">Hasta</label>
          <input
            id="filter-to"
            type="date"
            className="date-input mono"
            value={toDate}
            onChange={(e) => onRangeChange(fromDate, e.target.value)}
          />
        </div>

        <div className="preset-group" aria-label="Rangos rápidos">
          {PRESETS.map((p) => {
            const active = spanDays === p.days && (!maxAnchorDate || toDate === maxAnchorDate);
            return (
              <button
                key={p.label}
                type="button"
                className={`preset-btn mono ${active ? 'active' : ''}`}
                onClick={() => applyPreset(p.days)}
              >
                {p.label}
              </button>
            );
          })}
        </div>

        <div className={`range-badge mono ${invalidSpan ? 'warn' : ''}`}>
          {spanDays > 0 ? `${spanDays} días (máx. 92)` : 'Rango inválido'}
        </div>
      </div>
    </section>
  );
}
