import { useEffect, useState } from "react";
import { Bell, BellOff, CheckCircle2, Send, Loader2, Trash2 } from "lucide-react";

export default function AlertSetupCard({
  settings,
  alertTargets = [],
  recentAlerts,
  onSaveSettings,
  onUpsertTarget,
  onToggleTarget,
  onChangeTargetMode,
  onDeleteTarget,
  onTestAlert,
  onClearAlerts,
}) {
  const [targetPrice, setTargetPrice] = useState("");
  const [alertsEnabled, setAlertsEnabled] = useState(settings.alerts_enabled);
  const [alertMode, setAlertMode] = useState("one_time");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testFeedback, setTestFeedback] = useState(null);

  useEffect(() => {
    setAlertsEnabled(settings.alerts_enabled);
  }, [settings.alerts_enabled]);

  async function handleSave(e) {
    e.preventDefault();
    const numericTarget = parseFloat(targetPrice);
    if (Number.isNaN(numericTarget) || numericTarget <= 0) return;
    setSaving(true);
    try {
      await onUpsertTarget(numericTarget, alertMode);
      setTargetPrice("");
      setTestFeedback({
        ok: true,
        text: `Saved ₹${numericTarget.toLocaleString("en-IN")}/g (${
          alertMode === "one_time"
            ? "One-Time — triggers once on cross"
            : "Every-Time — triggers on every crossing"
        })`,
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleAlerts() {
    const next = !alertsEnabled;
    setAlertsEnabled(next);
    await onSaveSettings({ alerts_enabled: next });
  }

  async function handleTestAlert() {
    setTesting(true);
    setTestFeedback(null);
    try {
      const res = await onTestAlert();
      setTestFeedback({
        ok: res.success,
        text: res.detail,
      });
    } catch (err) {
      setTestFeedback({
        ok: false,
        text: err.message || "Failed to send test alert",
      });
    } finally {
      setTesting(false);
    }
  }

  return (
    <section className="rounded-3xl border border-slate-800/90 bg-slate-900/75 p-5 shadow-lg">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          {alertsEnabled ? (
            <Bell className="h-4 w-4 text-amber-400" />
          ) : (
            <BellOff className="h-4 w-4 text-slate-500" />
          )}
          <h2 className="text-sm font-bold tracking-wide text-slate-100">
            Target Price Alert
          </h2>
          <span
            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
              settings.telegram_configured
                ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
                : "border-amber-500/30 bg-amber-500/15 text-amber-300"
            }`}
          >
            {settings.telegram_configured ? "Telegram Live" : "Simulated"}
          </span>
        </div>

        <button
          type="button"
          onClick={handleToggleAlerts}
          role="switch"
          aria-checked={alertsEnabled}
          className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
            alertsEnabled ? "bg-amber-500" : "bg-slate-700"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 transform rounded-full bg-slate-950 transition-transform ${
              alertsEnabled ? "translate-x-6" : "translate-x-1"
            }`}
          />
        </button>
      </div>

      <form onSubmit={handleSave} className="mt-4 flex flex-wrap gap-2">
        <div className="relative min-w-[110px] flex-1">
          <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-sm font-semibold text-slate-400">
            ₹
          </span>
          <input
            type="number"
            step="1"
            min="1000"
            value={targetPrice}
            onChange={(e) => setTargetPrice(e.target.value)}
            placeholder="Target 22K /g"
            className="w-full rounded-2xl border border-slate-700/80 bg-slate-950 py-2.5 pl-8 pr-3 font-mono text-sm font-semibold text-white placeholder-slate-500 focus:border-amber-400 focus:outline-none"
          />
        </div>

        <select
          value={alertMode}
          onChange={(e) => setAlertMode(e.target.value)}
          aria-label="Alert frequency"
          className="rounded-2xl border border-slate-700/80 bg-slate-950 px-3 py-2.5 text-xs font-semibold text-slate-200 focus:border-amber-400 focus:outline-none"
        >
          <option value="one_time">One-Time</option>
          <option value="repeat">Every-Time</option>
        </select>

        <button
          type="submit"
          disabled={saving}
          className="rounded-2xl bg-amber-500 px-4 py-2.5 text-sm font-bold text-slate-950 transition hover:bg-amber-400 disabled:opacity-50"
        >
          {saving ? "Saving..." : "Set Target"}
        </button>
      </form>

      {/* Saved Alert Targets Table (backed by SQLite alert_targets) */}
      <div className="mt-4 overflow-hidden rounded-2xl border border-slate-800 bg-slate-950/70">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
              <th className="px-3 py-2 font-semibold">Target (22K/g)</th>
              <th className="px-3 py-2 font-semibold">Mode</th>
              <th className="px-3 py-2 font-semibold">Status</th>
              <th className="px-3 py-2 text-right font-semibold">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60 tabular-nums">
            {alertTargets.length > 0 ? (
              alertTargets.map((t) => (
                <tr key={t.id}>
                  <td className="px-3 py-2.5 font-mono font-bold text-white">
                    ₹{t.target_price.toLocaleString("en-IN")}
                  </td>
                  <td className="px-3 py-2.5 text-slate-300">
                    {t.alert_mode === "one_time"
                      ? "One-Time"
                      : "Every-Time"}
                    {t.trigger_count > 0 && (
                      <span className="ml-1 text-[10px] text-slate-500">
                        ({t.trigger_count}x)
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => onToggleTarget(t.id, !t.enabled)}
                      title="Click to pause or arm"
                      className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-bold transition ${
                        t.status === "Completed"
                          ? "bg-sky-500/15 text-sky-300"
                          : t.enabled
                            ? "bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                            : "bg-slate-800 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {t.status === "Completed"
                        ? "Completed"
                        : t.enabled
                          ? "Active"
                          : "Paused"}
                    </button>
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => {
                        setTestFeedback(null);
                        onDeleteTarget(t.id);
                      }}
                      title="Delete target alert"
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[11px] font-semibold text-rose-300 transition hover:bg-rose-500/20"
                    >
                      <Trash2 className="h-3 w-3" />
                      Delete
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td
                  colSpan={4}
                  className="px-3 py-3 text-center text-[11px] text-slate-500"
                >
                  No target alerts set. Add one or more prices above.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="mt-3 flex items-center justify-between gap-3">
        <p className="text-[11px] text-slate-400">
          Alerts when price crosses target (up or down)
        </p>
        <button
          type="button"
          onClick={handleTestAlert}
          disabled={testing}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:border-amber-500/50 hover:text-amber-300 disabled:opacity-50"
        >
          {testing ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Send className="h-3.5 w-3.5" />
          )}
          Send Test Alert
        </button>
      </div>

      {testFeedback && (
        <div
          className={`mt-3 flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
            testFeedback.ok
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/30 bg-rose-500/10 text-rose-200"
          }`}
        >
          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{testFeedback.text}</span>
        </div>
      )}

      {recentAlerts && recentAlerts.length > 0 && (
        <div className="mt-4 border-t border-slate-800/80 pt-3">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Recent Alert Logs
            </p>
            <button
              type="button"
              onClick={onClearAlerts}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400 hover:text-rose-400 transition"
            >
              <Trash2 className="h-3 w-3" />
              Clear
            </button>
          </div>
          <ul className="mt-2 space-y-2 max-h-36 overflow-y-auto pr-1">
            {recentAlerts.slice(0, 4).map((log) => (
              <li
                key={log.id}
                className="flex items-center justify-between rounded-xl bg-slate-950/70 px-3 py-2 text-xs border border-slate-800/60"
              >
                <div>
                  <span className="font-semibold uppercase text-amber-300">
                    {log.alert_type}
                  </span>{" "}
                  <span className="text-slate-300 tabular-nums">
                    • ₹{log.expected_22k_1g.toFixed(2)}
                  </span>
                  <p className="text-[10px] text-slate-500 truncate max-w-[210px]">
                    {log.delivery_detail}
                  </p>
                </div>
                <span className="text-[10px] text-slate-500 tabular-nums">
                  {new Date(log.created_at).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
