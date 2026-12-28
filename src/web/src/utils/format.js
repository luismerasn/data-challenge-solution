export const COUNTRIES = [
  { code: 'ES', name: 'España' },
  { code: 'FR', name: 'Francia' },
  { code: 'GB', name: 'Reino Unido' },
  { code: 'MX', name: 'México' },
  { code: 'PT', name: 'Portugal' },
];

const currencyFormatters = new Map();

export function formatCurrency(value, currency = 'EUR') {
  const ccy = (currency || 'EUR').toUpperCase();
  let fmt = currencyFormatters.get(ccy);
  if (!fmt) {
    fmt = new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency: ccy,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    currencyFormatters.set(ccy, fmt);
  }
  return fmt.format(Number(value || 0));
}

const intFormatter = new Intl.NumberFormat('es-ES', {
  maximumFractionDigits: 0,
});

export function formatInt(value) {
  return intFormatter.format(Math.round(Number(value || 0)));
}

export function formatPercent(ratio) {
  if (ratio === null || ratio === undefined || Number.isNaN(Number(ratio))) {
    return 'Sin ventas';
  }
  return `${(Number(ratio) * 100).toFixed(2)} %`;
}

export function shiftIsoDate(isoStr, deltaDays) {
  const dt = new Date(`${isoStr}T00:00:00Z`);
  dt.setUTCDate(dt.getUTCDate() + deltaDays);
  return dt.toISOString().slice(0, 10);
}

export function countRangeDays(fromIso, toIso) {
  if (!fromIso || !toIso) return 0;
  const d1 = new Date(`${fromIso}T00:00:00Z`);
  const d2 = new Date(`${toIso}T00:00:00Z`);
  const diff = Math.round((d2.getTime() - d1.getTime()) / 86400000) + 1;
  return Number.isFinite(diff) ? diff : 0;
}

export function formatUtcTimestamp(isoTs) {
  if (!isoTs) return '—';
  try {
    const dt = new Date(isoTs);
    return dt.toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
  } catch {
    return isoTs;
  }
}
