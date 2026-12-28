import React, { useCallback, useEffect, useState } from 'react';
import {
  fetchDailyKpis,
  fetchFreshness,
  fetchStoreKpis,
  fetchStores,
  fetchTopProducts,
} from './api/client';
import DailyTrendChart from './components/DailyTrendChart';
import FilterBar from './components/FilterBar';
import HeaderBar from './components/HeaderBar';
import KpiCards from './components/KpiCards';
import StoreExplorer from './components/StoreExplorer';
import TopProductsPanel from './components/TopProductsPanel';
import { shiftIsoDate } from './utils/format';

export default function App() {
  const [freshness, setFreshness] = useState(null);
  const [country, setCountry] = useState('ES');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [topLimit, setTopLimit] = useState(10);

  const [dailyKpis, setDailyKpis] = useState(null);
  const [topProducts, setTopProducts] = useState(null);
  const [stores, setStores] = useState([]);
  const [selectedStore, setSelectedStore] = useState('');
  const [storeKpis, setStoreKpis] = useState(null);

  const [loadingMain, setLoadingMain] = useState(true);
  const [loadingStore, setLoadingStore] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);

  // 1. Descubrimiento dinamico del rango de fechas desde /v1/meta/freshness
  useEffect(() => {
    let cancelled = false;
    async function initFreshness() {
      try {
        const meta = await fetchFreshness();
        if (cancelled) return;
        setFreshness(meta);
        const endIso = meta.last_business_date;
        const startIso = shiftIsoDate(endIso, -29);
        setFromDate((prev) => prev || startIso);
        setToDate((prev) => prev || endIso);
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(err.message || 'No se pudo conectar con la Serving API (:5000).');
          setLoadingMain(false);
        }
      }
    }
    initFreshness();
    return () => {
      cancelled = true;
    };
  }, [refreshTick]);

  // 2. Carga de KPIs de pais, Top Modelos y listado de tiendas del pais
  useEffect(() => {
    if (!fromDate || !toDate) return;
    let cancelled = false;

    async function loadCountryView() {
      setLoadingMain(true);
      setErrorMsg(null);
      try {
        const [kpisRes, topRes, storesRes] = await Promise.all([
          fetchDailyKpis(country, fromDate, toDate),
          fetchTopProducts(country, fromDate, toDate, topLimit),
          fetchStores(country),
        ]);
        if (cancelled) return;
        setDailyKpis(kpisRes);
        setTopProducts(topRes);
        const storeItems = storesRes?.items || [];
        setStores(storeItems);
        setSelectedStore((prev) => {
          if (storeItems.some((s) => s.store_code === prev)) {
            return prev;
          }
          return storeItems.length > 0 ? storeItems[0].store_code : '';
        });
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(err.message || 'Error consultando datos en la API.');
        }
      } finally {
        if (!cancelled) {
          setLoadingMain(false);
        }
      }
    }

    loadCountryView();
    return () => {
      cancelled = true;
    };
  }, [country, fromDate, toDate, topLimit, refreshTick]);

  // 3. Carga de KPIs de la tienda seleccionada
  useEffect(() => {
    if (!selectedStore || !fromDate || !toDate) {
      setStoreKpis(null);
      return;
    }
    let cancelled = false;

    async function loadStoreView() {
      setLoadingStore(true);
      try {
        const res = await fetchStoreKpis(selectedStore, fromDate, toDate);
        if (!cancelled) {
          setStoreKpis(res);
        }
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(err.message || 'Error consultando la tienda seleccionada.');
        }
      } finally {
        if (!cancelled) {
          setLoadingStore(false);
        }
      }
    }

    loadStoreView();
    return () => {
      cancelled = true;
    };
  }, [selectedStore, fromDate, toDate, refreshTick]);

  const handleRangeChange = useCallback((nextFrom, nextTo) => {
    setFromDate(nextFrom);
    setToDate(nextTo);
  }, []);

  const handleManualRefresh = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  return (
    <div className="app-shell">
      <HeaderBar
        freshness={freshness}
        loading={loadingMain}
        onRefresh={handleManualRefresh}
      />

      <main className="main-container">
        <FilterBar
          country={country}
          onCountryChange={setCountry}
          fromDate={fromDate}
          toDate={toDate}
          maxAnchorDate={freshness?.last_business_date}
          onRangeChange={handleRangeChange}
        />

        {errorMsg && (
          <div className="alert-error" role="alert">
            <strong>Aviso de API:</strong> {errorMsg}
          </div>
        )}

        <KpiCards dailyKpis={dailyKpis} />

        <DailyTrendChart dailyKpis={dailyKpis} />

        <div className="two-col-grid">
          <TopProductsPanel
            topProducts={topProducts}
            limit={topLimit}
            onLimitChange={setTopLimit}
          />

          <StoreExplorer
            stores={stores}
            selectedStore={selectedStore}
            onSelectStore={setSelectedStore}
            storeKpis={storeKpis}
            storeLoading={loadingStore}
          />
        </div>
      </main>
    </div>
  );
}
