import { DollarSign, Globe, IndianRupee, Layers } from "lucide-react";

function formatINR(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(value);
}

export default function MarketBreakdownCard({ prediction, settings }) {
  const sourceLabel =
    prediction.data_source === "live"
      ? "Live Feed"
      : prediction.data_source === "partial"
        ? "Partial Live"
        : "Simulated Feed";

  const sourceStyle =
    prediction.data_source === "live"
      ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
      : "bg-sky-500/15 text-sky-300 border-sky-500/30";

  return (
    <section className="rounded-3xl border border-slate-800/90 bg-slate-900/75 p-5 shadow-lg">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Globe className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-bold tracking-wide text-slate-100">
            Market Breakdown
          </h2>
        </div>
        <span
          className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${sourceStyle}`}
        >
          {sourceLabel}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-3 gap-2 sm:gap-2.5">
        <div className="min-w-0 rounded-2xl border border-slate-800 bg-slate-950/70 p-2.5 sm:p-3">
          <div className="flex items-center gap-1 text-[10px] sm:text-[11px] font-medium text-slate-400">
            <DollarSign className="h-3 w-3 shrink-0 text-amber-400" />
            <span className="truncate">XAU / USD</span>
          </div>
          <p className="mt-1 font-mono text-[13px] sm:text-base font-bold text-white tabular-nums tracking-tight">
            ${prediction.xau_usd.toLocaleString("en-US", { minimumFractionDigits: 2 })}
          </p>
          {prediction.xau_change_pct !== null &&
          prediction.xau_change_pct !== undefined ? (
            <p
              className={`text-[10px] font-semibold tabular-nums ${
                prediction.xau_change_pct > 0
                  ? "text-emerald-400"
                  : prediction.xau_change_pct < 0
                    ? "text-rose-400"
                    : "text-slate-400"
              }`}
            >
              {prediction.xau_change_pct > 0
                ? `▲ +${prediction.xau_change_pct.toFixed(2)}%`
                : prediction.xau_change_pct < 0
                  ? `▼ ${prediction.xau_change_pct.toFixed(2)}%`
                  : "0.00%"}
            </p>
          ) : (
            <p className="text-[10px] text-slate-500">per troy oz</p>
          )}
        </div>

        <div className="min-w-0 rounded-2xl border border-slate-800 bg-slate-950/70 p-2.5 sm:p-3">
          <div className="flex items-center gap-1 text-[10px] sm:text-[11px] font-medium text-slate-400">
            <IndianRupee className="h-3 w-3 shrink-0 text-emerald-400" />
            <span className="truncate">USD / INR</span>
          </div>
          <p className="mt-1 font-mono text-[13px] sm:text-base font-bold text-white tabular-nums tracking-tight">
            ₹{prediction.usd_inr.toFixed(2)}
          </p>
          <p className="text-[10px] text-slate-500">FX spot</p>
        </div>

        <div className="min-w-0 rounded-2xl border border-slate-800 bg-slate-950/70 p-2.5 sm:p-3">
          <div className="flex items-center gap-1 text-[10px] sm:text-[11px] font-medium text-slate-400">
            <Layers className="h-3 w-3 shrink-0 text-amber-300" />
            <span className="truncate">24K (1g)</span>
          </div>
          <p className="mt-1 font-mono text-[13px] sm:text-base font-bold text-amber-300 tabular-nums tracking-tight">
            {formatINR(prediction.expected_24k_1g)}
          </p>
          <p className="text-[10px] text-slate-500">99.9% landed</p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-950/50 px-3.5 py-2 text-[11px] text-slate-400">
        <span>
          Base 1g: <strong className="text-slate-200 tabular-nums">{formatINR(prediction.base_24k_1g)}</strong>
        </span>
        <span>
          Duty: <strong className="text-slate-200">{settings.customs_duty_pct}%</strong> • Premium:{" "}
          <strong className="text-slate-200">{settings.local_premium_pct}%</strong>
        </span>
      </div>
    </section>
  );
}
