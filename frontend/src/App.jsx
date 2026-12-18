import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  CalendarDays,
  RefreshCw,
  SlidersHorizontal,
  TrendingUp,
} from "lucide-react";
import {
  clearAlertLogs,
  deleteAlertTargetById,
  fetchDashboard,
  triggerTestAlert,
  updateAlertTarget,
  updateSettings,
  upsertAlertTarget,
} from "./api";
import HeroCard from "./components/HeroCard";
import MarketBreakdownCard from "./components/MarketBreakdownCard";
import AlertSetupCard from "./components/AlertSetupCard";
import CalibrationDrawer from "./components/CalibrationDrawer";
import ChennaiHistoryCard from "./components/ChennaiHistoryCard";
import PredictionMovementChart from "./components/PredictionMovementChart";
import AccuracyDashboard from "./components/AccuracyDashboard";

export default function App() {
  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [activeTab, setActiveTab] = useState("pulse");
  const [toast, setToast] = useState(null);
  const inFlightRef = useRef(false);

  const showToast = useCallback((message) => {
    setToast(message);
    setTimeout(() => setToast(null), 3000);
  }, []);

  const loadDashboard = useCallback(async (isManual = false) => {
    if (!isManual && inFlightRef.current) return;
    inFlightRef.current = true;
    if (isManual) setRefreshing(true);
    try {
      const data = await fetchDashboard(isManual);
      setDashboard(data);
      setError(null);
      if (isManual) {
        showToast("Live rates refreshed");
      }
    } catch (err) {
      setError(err.message || "Unable to reach TN Gold Pulse backend");
    } finally {
      inFlightRef.current = false;
      setLoading(false);
      setRefreshing(false);
    }
  }, [showToast]);

  useEffect(() => {
    loadDashboard(false);
    const interval = setInterval(() => loadDashboard(false), 1000);
    return () => clearInterval(interval);
  }, [loadDashboard]);

  async function handleSaveSettings(partialSettings) {
    await updateSettings(partialSettings);
    await loadDashboard(false);
    showToast("Settings updated & prediction recalculated");
  }

  async function handleTestAlert() {
    const res = await triggerTestAlert();
    await loadDashboard(false);
    return res;
  }

  async function handleClearAlerts() {
    await clearAlertLogs();
    await loadDashboard(false);
    showToast("Alert logs cleared");
  }

  async function handleUpsertTarget(targetPrice, alertMode) {
    await upsertAlertTarget(targetPrice, alertMode);
    await loadDashboard(false);
    showToast(`Target ₹${targetPrice.toLocaleString("en-IN")} saved`);
  }

  async function handleToggleTarget(id, nextEnabled) {
    await updateAlertTarget(id, { enabled: nextEnabled });
    await loadDashboard(false);
  }

  async function handleChangeTargetMode(id, nextMode) {
    await updateAlertTarget(id, { alert_mode: nextMode });
    await loadDashboard(false);
    showToast(
      `Alert mode updated to ${nextMode === "one_time" ? "One-Time" : "Every Hit (2h)"}`
    );
  }

  async function handleDeleteTarget(id) {
    await deleteAlertTargetById(id);
    await loadDashboard(false);
    showToast("Target alert deleted");
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 pb-24">
      <div className="mx-auto max-w-md px-4 pt-5">
        {/* Top Mobile Header */}
        <header className="flex items-center justify-between pb-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-amber-400 to-amber-600 text-slate-950 shadow-lg shadow-amber-500/20">
              <Activity className="h-5 w-5 stroke-[2.5]" />
            </div>
            <div>
              <h1 className="text-lg font-extrabold tracking-tight text-white">
                TN Gold Pulse
              </h1>
              <p className="text-[11px] font-medium text-slate-400 flex items-center gap-1.5">
                <span className="inline-block h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
                {dashboard?.prediction?.fetched_at
                  ? `Live • Updated ${new Date(dashboard.prediction.fetched_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
                  : "Chennai 22K / 24K Rate Predictor"}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => loadDashboard(true)}
            disabled={refreshing}
            aria-label="Refresh rates"
            className="flex h-10 w-10 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900 text-slate-300 transition hover:border-amber-500/40 hover:text-amber-300"
          >
            <RefreshCw
              className={`h-4 w-4 ${refreshing ? "animate-spin text-amber-400" : ""}`}
            />
          </button>
        </header>

        {toast && (
          <div className="mb-4 rounded-2xl border border-amber-500/40 bg-amber-500/15 px-4 py-2.5 text-center text-xs font-semibold text-amber-200">
            {toast}
          </div>
        )}

        {loading && !dashboard ? (
          <div className="space-y-4 py-8">
            <div className="h-44 animate-pulse rounded-3xl bg-slate-900" />
            <div className="h-36 animate-pulse rounded-3xl bg-slate-900" />
            <div className="h-40 animate-pulse rounded-3xl bg-slate-900" />
          </div>
        ) : error && !dashboard ? (
          <div className="rounded-3xl border border-rose-500/40 bg-rose-500/10 p-6 text-center">
            <p className="text-sm font-semibold text-rose-200">{error}</p>
            <button
              type="button"
              onClick={() => loadDashboard(true)}
              className="mt-4 rounded-xl bg-rose-500 px-4 py-2 text-xs font-bold text-white"
            >
              Retry Connection
            </button>
          </div>
        ) : (
          <main className="space-y-4">
            {activeTab === "pulse" ? (
              <>
                <HeroCard prediction={dashboard.prediction} />
                <MarketBreakdownCard
                  prediction={dashboard.prediction}
                  settings={dashboard.settings}
                />
                <PredictionMovementChart
                  refreshTrigger={dashboard.prediction.fetched_at}
                  livePrediction={dashboard.prediction}
                />
                <AlertSetupCard
                  settings={dashboard.settings}
                  alertTargets={dashboard.alert_targets}
                  recentAlerts={dashboard.recent_alerts}
                  onSaveSettings={handleSaveSettings}
                  onUpsertTarget={handleUpsertTarget}
                  onToggleTarget={handleToggleTarget}
                  onChangeTargetMode={handleChangeTargetMode}
                  onDeleteTarget={handleDeleteTarget}
                  onTestAlert={handleTestAlert}
                  onClearAlerts={handleClearAlerts}
                />
              </>
            ) : activeTab === "history" ? (
              <>
                <AccuracyDashboard
                  refreshTrigger={dashboard.prediction.fetched_at}
                />
                <ChennaiHistoryCard history={dashboard.chennai_history} />
              </>
            ) : (
              <>
                <HeroCard prediction={dashboard.prediction} />
                <CalibrationDrawer
                  settings={dashboard.settings}
                  prediction={dashboard.prediction}
                  onSaveSettings={handleSaveSettings}
                />
              </>
            )}
          </main>
        )}
      </div>

      {/* Fixed Mobile Bottom Tab Bar */}
      <nav className="fixed bottom-0 left-0 right-0 z-30 border-t border-slate-800/90 bg-slate-950/90 backdrop-blur-lg">
        <div className="mx-auto flex max-w-md items-center justify-around px-6 py-2.5">
          <button
            type="button"
            onClick={() => setActiveTab("pulse")}
            className={`flex flex-1 flex-col items-center gap-1 rounded-2xl py-1.5 text-xs font-semibold transition ${
              activeTab === "pulse"
                ? "text-amber-400"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <TrendingUp className="h-5 w-5" />
            <span>Pulse & Alerts</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("history")}
            className={`flex flex-1 flex-col items-center gap-1 rounded-2xl py-1.5 text-xs font-semibold transition ${
              activeTab === "history"
                ? "text-amber-400"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <CalendarDays className="h-5 w-5" />
            <span>History</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("calibration")}
            className={`flex flex-1 flex-col items-center gap-1 rounded-2xl py-1.5 text-xs font-semibold transition ${
              activeTab === "calibration"
                ? "text-amber-400"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <SlidersHorizontal className="h-5 w-5" />
            <span>Calibration</span>
          </button>
        </div>
      </nav>
    </div>
  );
}
