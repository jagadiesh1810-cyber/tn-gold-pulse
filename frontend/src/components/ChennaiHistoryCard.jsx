import { CalendarDays } from "lucide-react";

function formatINR(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
}

export default function ChennaiHistoryCard({ history }) {
  if (!history || history.length === 0) {
    return null;
  }

  return (
    <section className="rounded-3xl border border-slate-800/90 bg-slate-900/75 p-5 shadow-lg">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <CalendarDays className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-bold tracking-wide text-slate-100">
            Chennai 10-Day Rate History
          </h2>
        </div>
        <span className="text-[11px] font-medium text-slate-400">
          22K &amp; 24K (MJDMA)
        </span>
      </div>

      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <th className="pb-2 font-semibold">Date</th>
              <th className="pb-2 text-right font-semibold">24K (1g)</th>
              <th className="pb-2 text-right font-semibold">22K (1g)</th>
              <th className="pb-2 text-right font-semibold">22K (8g)</th>
              <th className="pb-2 text-right font-semibold">Chg</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60 tabular-nums">
            {history.map((row, idx) => {
              const chg = row.change_22k_1g;
              const chgColor =
                chg > 0
                  ? "text-emerald-400"
                  : chg < 0
                    ? "text-rose-400"
                    : "text-slate-500";
              const chgLabel =
                chg === null || chg === undefined
                  ? "—"
                  : chg > 0
                    ? `+${chg}`
                    : chg < 0
                      ? `${chg}`
                      : "0";

              return (
                <tr
                  key={row.date}
                  className={idx === 0 ? "bg-amber-500/5" : ""}
                >
                  <td className="py-2.5 pr-2 font-medium text-slate-200 whitespace-nowrap">
                    {row.date.replace("/2026", "")}
                  </td>
                  <td className="py-2.5 px-1 text-right font-mono text-slate-300">
                    {formatINR(row.rate_24k_1g)}
                  </td>
                  <td className="py-2.5 px-1 text-right font-mono font-semibold text-white">
                    {formatINR(row.rate_22k_1g)}
                  </td>
                  <td className="py-2.5 px-1 text-right font-mono text-slate-300">
                    {formatINR(row.rate_22k_8g)}
                  </td>
                  <td
                    className={`py-2.5 pl-1 text-right font-mono font-semibold ${chgColor}`}
                  >
                    {chgLabel}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
