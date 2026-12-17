import { useEffect, useState } from "react";
import { RotateCcw, Save, SlidersHorizontal } from "lucide-react";

export default function CalibrationDrawer({
  settings,
  prediction,
  onSaveSettings,
}) {
  const [currentRate, setCurrentRate] = useState(
    String(settings.current_tn_22k_rate)
  );
  const [dutyPct, setDutyPct] = useState(String(settings.customs_duty_pct));
  const [premiumPct, setPremiumPct] = useState(
    String(settings.local_premium_pct)
  );
  const [offsetInr, setOffsetInr] = useState(
    String(settings.calibration_offset_inr)
  );
  const [autoSync, setAutoSync] = useState(
    Boolean(settings.auto_sync_chennai_rate)
  );
  const [validationReports, setValidationReports] = useState(
    settings.validation_reports_enabled !== false
  );
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setCurrentRate(String(settings.current_tn_22k_rate));
    setDutyPct(String(settings.customs_duty_pct));
    setPremiumPct(String(settings.local_premium_pct));
    setOffsetInr(String(settings.calibration_offset_inr));
    setAutoSync(Boolean(settings.auto_sync_chennai_rate));
    setValidationReports(settings.validation_reports_enabled !== false);
  }, [settings]);

  async function handleSubmit(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await onSaveSettings({
        current_tn_22k_rate: parseFloat(currentRate),
        customs_duty_pct: parseFloat(dutyPct),
        local_premium_pct: parseFloat(premiumPct),
        calibration_offset_inr: parseFloat(offsetInr) || 0,
        auto_sync_chennai_rate: autoSync,
        validation_reports_enabled: validationReports,
      });
    } finally {
      setSaving(false);
    }
  }

  function handleResetDefaults() {
    setDutyPct("6.0");
    setPremiumPct("1.8");
    setOffsetInr("0");
  }

  function handleAutoCalibrate() {
    // Adjust 24K calibration offset so expected 22K matches today's actual TN 22K board
    const tn22k = parseFloat(currentRate);
    if (Number.isNaN(tn22k) || tn22k <= 0) return;
    const diff22k = tn22k - prediction.expected_22k_1g;
    const delta24k = diff22k / 0.916;
    const nextOffset = (parseFloat(offsetInr) || 0) + delta24k;
    setOffsetInr(nextOffset.toFixed(2));
  }

  return (
    <section className="rounded-3xl border border-slate-800/90 bg-slate-900/80 p-5 shadow-xl">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <SlidersHorizontal className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-bold tracking-wide text-slate-100">
            Calibration & Tax Controls
          </h2>
        </div>
        <button
          type="button"
          onClick={handleResetDefaults}
          className="inline-flex items-center gap-1 text-xs font-medium text-slate-400 hover:text-amber-300"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Taxes
        </button>
      </div>

      <p className="mt-2 text-xs text-slate-400">
        Update today&apos;s Chennai MJDMA 22K board rate and fine-tune import duty
        or jeweler spread to match local pricing.
      </p>

      <form onSubmit={handleSubmit} className="mt-4 space-y-4">
        <div className="flex items-center justify-between rounded-2xl border border-slate-800 bg-slate-950/60 px-3.5 py-2.5">
          <div>
            <p className="text-xs font-semibold text-slate-200">
              Auto-Sync Chennai Morning Rate
            </p>
            <p className="text-[11px] text-slate-400">
              Locks morning MJDMA fix &amp; tracks live spot changes for tomorrow
            </p>
          </div>
          <button
            type="button"
            onClick={() => setAutoSync((v) => !v)}
            role="switch"
            aria-checked={autoSync}
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${
              autoSync ? "bg-amber-500" : "bg-slate-700"
            }`}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-slate-950 transition-transform ${
                autoSync ? "translate-x-6" : "translate-x-1"
              }`}
            />
          </button>
        </div>

        <div className="flex items-center justify-between rounded-2xl border border-slate-800 bg-slate-950/60 px-3.5 py-2.5">
          <div>
            <p className="text-xs font-semibold text-slate-200">
              Telegram Rate Validation Reports
            </p>
            <p className="text-[11px] text-slate-400">
              Send accuracy report when new Chennai actual rate publishes (v{settings.parameter_version || 1})
            </p>
          </div>
          <button
            type="button"
            onClick={() => setValidationReports((v) => !v)}
            role="switch"
            aria-checked={validationReports}
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${
              validationReports ? "bg-amber-500" : "bg-slate-700"
            }`}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-slate-950 transition-transform ${
                validationReports ? "translate-x-6" : "translate-x-1"
              }`}
            />
          </button>
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-300">
            Today&apos;s Actual TN 22K Rate (₹ / 1g)
          </label>
          <div className="mt-1.5 flex gap-2">
            <input
              type="number"
              step="1"
              min="1000"
              value={currentRate}
              onChange={(e) => setCurrentRate(e.target.value)}
              className="w-full rounded-2xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 font-mono text-sm font-semibold text-white focus:border-amber-400 focus:outline-none"
            />
            <button
              type="button"
              onClick={handleAutoCalibrate}
              className="shrink-0 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs font-semibold text-amber-300 hover:bg-amber-500/20"
            >
              Align Offset
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-slate-300">
              Customs Duty (%)
            </label>
            <input
              type="number"
              step="0.1"
              min="0"
              max="50"
              value={dutyPct}
              onChange={(e) => setDutyPct(e.target.value)}
              className="mt-1.5 w-full rounded-2xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 font-mono text-sm text-white focus:border-amber-400 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300">
              Local Premium (%)
            </label>
            <input
              type="number"
              step="0.1"
              min="0"
              max="50"
              value={premiumPct}
              onChange={(e) => setPremiumPct(e.target.value)}
              className="mt-1.5 w-full rounded-2xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 font-mono text-sm text-white focus:border-amber-400 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-300">
            Calibration Offset (₹ / 1g on 24K)
          </label>
          <input
            type="number"
            step="0.5"
            value={offsetInr}
            onChange={(e) => setOffsetInr(e.target.value)}
            className="mt-1.5 w-full rounded-2xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 font-mono text-sm text-white focus:border-amber-400 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={saving}
          className="flex w-full items-center justify-center gap-2 rounded-2xl bg-amber-500 py-3 text-sm font-bold text-slate-950 transition hover:bg-amber-400 disabled:opacity-50"
        >
          <Save className="h-4 w-4" />
          {saving ? "Saving Calibration..." : "Save Calibration & Recalculate"}
        </button>
      </form>
    </section>
  );
}
