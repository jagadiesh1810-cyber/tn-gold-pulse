import { ArrowDownRight, ArrowUpRight, Minus, Sparkles } from "lucide-react";

const SIGNAL_STYLES = {
  BUY: {
    badge: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
    glow: "from-emerald-500/15 via-slate-900 to-slate-900",
    diffText: "text-emerald-400",
    Icon: ArrowUpRight,
    hint: "International spot suggests retail board may revise upward.",
  },
  WAIT: {
    badge: "bg-amber-500/15 text-amber-300 border-amber-500/40",
    glow: "from-amber-500/15 via-slate-900 to-slate-900",
    diffText: "text-rose-400",
    Icon: ArrowDownRight,
    hint: "Expected rate is lower than today's board. Waiting could save.",
  },
  NEUTRAL: {
    badge: "bg-slate-700/50 text-slate-200 border-slate-600/60",
    glow: "from-amber-500/10 via-slate-900 to-slate-900",
    diffText: "text-slate-300",
    Icon: Minus,
    hint: "Minimal spread against current Chennai MJDMA board.",
  },
};

function formatINR(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(value);
}

export default function HeroCard({ prediction }) {
  const style = SIGNAL_STYLES[prediction.signal_code] || SIGNAL_STYLES.NEUTRAL;
  const { Icon } = style;
  const diffSign = prediction.diff_inr > 0 ? "+" : "";
  const sovereignDiff = prediction.diff_inr * 8;

  return (
    <section
      className={`relative overflow-hidden rounded-3xl border border-slate-800/90 bg-gradient-to-br ${style.glow} p-5 shadow-2xl`}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-amber-300/90">
          <Sparkles className="h-3.5 w-3.5" />
          <span>Chennai MJDMA 22K Forecast</span>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold tracking-wide ${style.badge}`}
        >
          <Icon className="h-3.5 w-3.5" />
          {prediction.signal}
        </span>
      </div>

      <div className="mt-5">
        <p className="text-xs font-medium text-slate-400">
          Expected Tomorrow 22K (1g)
        </p>
        <div className="mt-1 flex flex-wrap items-baseline justify-between gap-2">
          <p className="font-mono text-3xl font-bold tracking-tight text-white tabular-nums sm:text-4xl">
            {formatINR(prediction.expected_22k_1g)}
          </p>
          <p className="text-xs text-slate-400 tabular-nums">
            8g (1 Pavan):{" "}
            <span className="font-mono font-semibold text-slate-200">
              {formatINR(prediction.expected_22k_1g * 8)}
            </span>
          </p>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-4 border-t border-slate-800/80 pt-3.5">
          <div className="min-w-0">
            <p className="text-[11px] font-medium text-slate-400">
              Current TN 22K (1g)
            </p>
            <p className="mt-0.5 font-mono text-lg font-semibold text-slate-200 tabular-nums sm:text-xl">
              {formatINR(prediction.current_tn_22k_rate)}
            </p>
            {prediction.today_vs_yesterday_22k !== null &&
              prediction.today_vs_yesterday_22k !== undefined && (
                <p
                  className={`text-[11px] font-semibold tabular-nums ${
                    prediction.today_vs_yesterday_22k > 0
                      ? "text-emerald-400"
                      : prediction.today_vs_yesterday_22k < 0
                        ? "text-rose-400"
                        : "text-slate-400"
                  }`}
                >
                  {prediction.today_vs_yesterday_22k > 0
                    ? `▲ +${formatINR(prediction.today_vs_yesterday_22k)}`
                    : prediction.today_vs_yesterday_22k < 0
                      ? `▼ ${formatINR(prediction.today_vs_yesterday_22k)}`
                      : "● ₹0.00"}{" "}
                  <span className="font-normal text-slate-400">
                    vs yest ({formatINR(prediction.yesterday_tn_22k_rate)})
                  </span>
                </p>
              )}
          </div>

          <div className="min-w-0 border-l border-slate-800/80 pl-4">
            <p className="text-[11px] font-medium text-slate-400">
              Projected Change
            </p>
            <p className={`mt-0.5 font-mono text-lg font-semibold tabular-nums sm:text-xl ${style.diffText}`}>
              {diffSign}
              {formatINR(prediction.diff_inr)}
            </p>
            <p className="text-[11px] text-slate-400 tabular-nums">
              {diffSign}
              {formatINR(sovereignDiff)} /8g
            </p>
          </div>
        </div>
      </div>

      <p className="mt-4 rounded-xl bg-slate-950/60 px-3.5 py-2.5 text-xs text-slate-300 border border-slate-800/70">
        {style.hint}
      </p>
      {prediction.chennai_last_updated && (
        <p className="mt-2 text-[11px] text-slate-400 text-right">
          Chennai board fixed: <span className="text-slate-300 font-medium">{prediction.chennai_last_updated}</span>
        </p>
      )}
    </section>
  );
}
