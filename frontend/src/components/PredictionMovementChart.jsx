import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { LineChart, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import { fetchPredictionChart } from "../api";

const RANGES = [
  { key: "1h", label: "1H" },
  { key: "6h", label: "6H" },
  { key: "12h", label: "12H" },
  { key: "24h", label: "24H" },
  { key: "7d", label: "7D" },
  { key: "custom", label: "Custom" },
];

function formatIST(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

function formatINR(val) {
  if (val === null || val === undefined) return "—";
  return `₹${Number(val).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export default function PredictionMovementChart({
  refreshTrigger,
  livePrediction,
}) {
  const [range, setRange] = useState("24h");
  const [customStart, setCustomStart] = useState("");
  const [customEnd, setCustomEnd] = useState("");
  const [chartData, setChartData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [zoom, setZoom] = useState(1);
  const [panOffset, setPanOffset] = useState(0);
  const [hoverIdx, setHoverIdx] = useState(null);
  const dragStartX = useRef(null);
  const svgRef = useRef(null);

  const loadChart = useCallback(async () => {
    if (range === "custom" && (!customStart || !customEnd)) return;
    try {
      const data = await fetchPredictionChart(
        range,
        range === "custom" ? new Date(customStart).toISOString() : null,
        range === "custom" ? new Date(customEnd).toISOString() : null
      );
      setChartData(data);
    } catch {
      // keep previous chart data if transient error
    } finally {
      setLoading(false);
    }
  }, [range, customStart, customEnd]);

  useEffect(() => {
    loadChart();
  }, [loadChart, refreshTrigger]);

  const dbPredictions = chartData?.predictions || [];
  const predictions = useMemo(() => {
    if (
      range === "custom" ||
      !livePrediction ||
      !livePrediction.fetched_at ||
      dbPredictions.length === 0
    ) {
      return dbPredictions;
    }
    const lastDb = dbPredictions[dbPredictions.length - 1];
    const lastMs = new Date(lastDb.timestamp).getTime();
    const liveMs = new Date(livePrediction.fetched_at).getTime();
    if (liveMs <= lastMs) {
      return dbPredictions;
    }
    return [
      ...dbPredictions,
      {
        id: "live-now",
        timestamp: livePrediction.fetched_at,
        expected_22k_1g: livePrediction.expected_22k_1g,
        expected_24k_1g: livePrediction.expected_24k_1g,
        baseline_predicted_22k: livePrediction.baseline_predicted_22k,
        actual_22k_1g: livePrediction.current_tn_22k_rate,
        xau_usd: livePrediction.xau_usd,
        usd_inr: livePrediction.usd_inr,
        signal: livePrediction.signal,
        source: livePrediction.data_source,
        freshness: livePrediction.data_freshness_status,
      },
    ];
  }, [dbPredictions, livePrediction, range]);
  const publications = chartData?.publications || [];
  const alertEvents = chartData?.alert_events || [];
  const references = chartData?.references || [];
  const targets = chartData?.targets || [];
  const summary = chartData?.summary || {};

  // Compute visible slice for zoom & pan
  const visibleSlice = useMemo(() => {
    const n = predictions.length;
    if (n === 0) return [];
    const windowSize = Math.max(2, Math.round(n / zoom));
    const maxStart = Math.max(0, n - windowSize);
    const startIdx = Math.min(maxStart, Math.max(0, Math.round(panOffset * maxStart)));
    return predictions.slice(startIdx, startIdx + windowSize);
  }, [predictions, zoom, panOffset]);

  const chartBounds = useMemo(() => {
    if (visibleSlice.length === 0) return null;
    const vals = [];
    visibleSlice.forEach((p) => {
      vals.push(p.expected_22k_1g, p.actual_22k_1g);
    });
    targets.forEach((t) => vals.push(t.target_price));
    const minV = Math.min(...vals);
    const maxV = Math.max(...vals);
    const pad = Math.max(15, (maxV - minV) * 0.15);

    const sliceMinT = new Date(visibleSlice[0].timestamp).getTime();
    const sliceMaxT = new Date(visibleSlice[visibleSlice.length - 1].timestamp).getTime();
    const winMinT = chartData?.window_start ? new Date(chartData.window_start).getTime() : sliceMinT;
    const winMaxT = chartData?.window_end ? new Date(chartData.window_end).getTime() : sliceMaxT;

    return {
      minY: minV - pad,
      maxY: maxV + pad,
      minT: zoom === 1 ? winMinT : sliceMinT,
      maxT: zoom === 1 ? winMaxT : sliceMaxT,
    };
  }, [visibleSlice, targets, chartData, zoom]);

  const W = 380;
  const H = 190;
  const PAD_L = 48;
  const PAD_R = 10;
  const PAD_T = 14;
  const PAD_B = 24;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;

  const getX = useCallback(
    (tsMs, idx, total) => {
      if (!chartBounds) return PAD_L;
      const span = chartBounds.maxT - chartBounds.minT;
      if (span <= 0) {
        return PAD_L + (total > 1 ? (idx / (total - 1)) * plotW : plotW / 2);
      }
      return PAD_L + ((tsMs - chartBounds.minT) / span) * plotW;
    },
    [chartBounds, plotW]
  );

  const getY = useCallback(
    (price) => {
      if (!chartBounds) return PAD_T + plotH / 2;
      const span = chartBounds.maxY - chartBounds.minY || 1;
      return PAD_T + ((chartBounds.maxY - price) / span) * plotH;
    },
    [chartBounds, plotH]
  );

  const predictedPath = useMemo(() => {
    if (!chartBounds || visibleSlice.length < 2) return "";
    const GAP_MS = 30 * 60 * 1000; // break line across outages > 30 minutes
    return visibleSlice
      .map((p, i) => {
        const ts = new Date(p.timestamp).getTime();
        const x = getX(ts, i, visibleSlice.length);
        const y = getY(p.expected_22k_1g);
        const isGap =
          i > 0 && ts - new Date(visibleSlice[i - 1].timestamp).getTime() > GAP_MS;
        return `${i === 0 || isGap ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [chartBounds, visibleSlice, getX, getY]);

  const actualStepPath = useMemo(() => {
    if (!chartBounds || visibleSlice.length < 2) return "";
    let d = "";
    visibleSlice.forEach((p, i) => {
      const x = getX(new Date(p.timestamp).getTime(), i, visibleSlice.length);
      const y = getY(p.actual_22k_1g);
      if (i === 0) {
        d += `M${x.toFixed(1)},${y.toFixed(1)}`;
      } else {
        const prevY = getY(visibleSlice[i - 1].actual_22k_1g);
        d += ` L${x.toFixed(1)},${prevY.toFixed(1)} L${x.toFixed(1)},${y.toFixed(1)}`;
      }
    });
    return d;
  }, [chartBounds, visibleSlice, getX, getY]);

  function handlePointerMove(clientX) {
    if (!svgRef.current || visibleSlice.length === 0 || !chartBounds) return;
    const rect = svgRef.current.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * W;
    const frac = Math.min(1, Math.max(0, (relX - PAD_L) / plotW));
    const targetMs =
      chartBounds.minT + frac * (chartBounds.maxT - chartBounds.minT);

    let bestIdx = 0;
    let bestDiff = Infinity;
    for (let i = 0; i < visibleSlice.length; i += 1) {
      const tMs = new Date(visibleSlice[i].timestamp).getTime();
      const diff = Math.abs(tMs - targetMs);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = i;
      }
    }
    setHoverIdx(bestIdx);

    if (dragStartX.current !== null && zoom > 1) {
      const dx = (dragStartX.current - clientX) / rect.width;
      dragStartX.current = clientX;
      setPanOffset((prev) => Math.min(1, Math.max(0, prev + dx)));
    }
  }

  const activePoint =
    hoverIdx !== null && visibleSlice[hoverIdx]
      ? visibleSlice[hoverIdx]
      : visibleSlice[visibleSlice.length - 1] || null;

  return (
    <section className="rounded-3xl border border-slate-800/90 bg-slate-900/75 p-5 shadow-lg">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <LineChart className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-bold tracking-wide text-slate-100">
            24h Prediction Movement
          </h2>
          <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] font-semibold text-slate-300">
            {range.toUpperCase()} • {predictions.length} pts
          </span>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(8, z * 1.5))}
            title="Zoom in"
            className="rounded-lg border border-slate-800 bg-slate-950 p-1.5 text-slate-300 hover:border-amber-500/40"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(1, z / 1.5))}
            title="Zoom out"
            className="rounded-lg border border-slate-800 bg-slate-950 p-1.5 text-slate-300 hover:border-amber-500/40"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setZoom(1);
              setPanOffset(0);
              setHoverIdx(null);
            }}
            title="Reset zoom"
            className="rounded-lg border border-slate-800 bg-slate-950 p-1.5 text-slate-300 hover:border-amber-500/40"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Time Filter Pills */}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {RANGES.map((r) => (
          <button
            key={r.key}
            type="button"
            onClick={() => {
              setRange(r.key);
              setZoom(1);
              setPanOffset(0);
            }}
            className={`rounded-xl px-2.5 py-1 text-[11px] font-semibold transition ${
              range === r.key
                ? "bg-amber-500 text-slate-950"
                : "border border-slate-800 bg-slate-950/80 text-slate-400 hover:text-slate-200"
            }`}
          >
            {r.label}
          </button>
        ))}
      </div>

      {range === "custom" && (
        <div className="mt-2.5 grid grid-cols-2 gap-2">
          <input
            type="datetime-local"
            value={customStart}
            onChange={(e) => setCustomStart(e.target.value)}
            className="rounded-xl border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-200"
          />
          <input
            type="datetime-local"
            value={customEnd}
            onChange={(e) => setCustomEnd(e.target.value)}
            className="rounded-xl border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-200"
          />
        </div>
      )}

      {/* Summary Metrics */}
      <div className="mt-3 grid grid-cols-3 gap-2 rounded-2xl border border-slate-800/80 bg-slate-950/60 p-3 text-[11px] tabular-nums">
        <div>
          <p className="text-slate-400">24h High / Low</p>
          <p className="font-mono font-semibold text-slate-200">
            {summary.high_24h ? `₹${Math.round(summary.high_24h).toLocaleString("en-IN")}` : "—"}{" "}
            /{" "}
            {summary.low_24h ? `₹${Math.round(summary.low_24h).toLocaleString("en-IN")}` : "—"}
          </p>
        </div>
        <div>
          <p className="text-slate-400">24h Move</p>
          <p
            className={`font-mono font-semibold ${
              (summary.movement_24h || 0) > 0
                ? "text-emerald-400"
                : (summary.movement_24h || 0) < 0
                  ? "text-rose-400"
                  : "text-slate-300"
            }`}
          >
            {summary.movement_24h !== null && summary.movement_24h !== undefined
              ? `${summary.movement_24h > 0 ? "+" : ""}${formatINR(summary.movement_24h)}`
              : "—"}
          </p>
        </div>
        <div>
          <p className="text-slate-400">Pred vs Actual</p>
          <p className="font-mono font-semibold text-amber-300">
            {summary.diff_inr !== null && summary.diff_inr !== undefined
              ? `${summary.diff_inr > 0 ? "+" : ""}${formatINR(summary.diff_inr)}`
              : "—"}
          </p>
        </div>
      </div>

      {/* Interactive SVG Chart */}
      {loading ? (
        <div className="mt-3 h-48 animate-pulse rounded-2xl bg-slate-950/70" />
      ) : visibleSlice.length < 2 ? (
        <div className="mt-3 rounded-2xl border border-dashed border-slate-800 bg-slate-950/50 p-5 text-center text-xs text-slate-400">
          {visibleSlice.length === 1
            ? `1 prediction recorded so far (${formatINR(visibleSlice[0].expected_22k_1g)} at ${formatIST(visibleSlice[0].timestamp)}). Chart line appears automatically after the next 5-minute poll.`
            : "No historical prediction snapshots in this time range yet. Snapshots are recorded automatically every 5 minutes."}
        </div>
      ) : (
        <div className="mt-3 select-none">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${W} ${H}`}
            className="w-full touch-none overflow-visible rounded-2xl border border-slate-800/70 bg-slate-950/80"
            onMouseDown={(e) => {
              dragStartX.current = e.clientX;
            }}
            onMouseUp={() => {
              dragStartX.current = null;
            }}
            onMouseLeave={() => {
              dragStartX.current = null;
              setHoverIdx(null);
            }}
            onMouseMove={(e) => handlePointerMove(e.clientX)}
            onTouchStart={(e) => {
              if (e.touches[0]) {
                dragStartX.current = e.touches[0].clientX;
                handlePointerMove(e.touches[0].clientX);
              }
            }}
            onTouchMove={(e) => {
              if (e.touches[0]) handlePointerMove(e.touches[0].clientX);
            }}
            onTouchEnd={() => {
              dragStartX.current = null;
            }}
          >
            {/* Horizontal grid + Y labels */}
            {[0, 0.25, 0.5, 0.75, 1].map((t) => {
              const price =
                chartBounds.minY + (1 - t) * (chartBounds.maxY - chartBounds.minY);
              const y = PAD_T + t * plotH;
              return (
                <g key={t}>
                  <line
                    x1={PAD_L}
                    x2={W - PAD_R}
                    y1={y}
                    y2={y}
                    stroke="#1e293b"
                    strokeWidth="1"
                  />
                  <text
                    x={PAD_L - 4}
                    y={y + 3}
                    textAnchor="end"
                    fill="#64748b"
                    fontSize="8"
                    fontFamily="monospace"
                  >
                    {Math.round(price)}
                  </text>
                </g>
              );
            })}

            {/* Configured Target Lines */}
            {targets.map((t) => {
              const y = getY(t.target_price);
              if (y < PAD_T || y > PAD_T + plotH) return null;
              return (
                <line
                  key={`t-${t.id}`}
                  x1={PAD_L}
                  x2={W - PAD_R}
                  y1={y}
                  y2={y}
                  stroke={t.enabled ? "#f43f5e" : "#475569"}
                  strokeDasharray="4 3"
                  strokeWidth="1"
                />
              );
            })}

            {/* Actual Chennai Step Line */}
            <path
              d={actualStepPath}
              fill="none"
              stroke="#38bdf8"
              strokeWidth="1.75"
            />

            {/* Predicted 22K Continuous Line */}
            <path
              d={predictedPath}
              fill="none"
              stroke="#fbbf24"
              strokeWidth="2.25"
              strokeLinecap="round"
              strokeLinejoin="round"
            />

            {/* Reference Snapshot Markers */}
            {references.map((r) => {
              const ms = new Date(r.timestamp).getTime();
              if (ms < chartBounds.minT || ms > chartBounds.maxT) return null;
              const cx = getX(ms, 0, 2);
              const cy = getY(r.actual_22k_rate);
              return (
                <circle
                  key={`ref-${r.id}`}
                  cx={cx}
                  cy={cy}
                  r="3.5"
                  fill="#a78bfa"
                  stroke="#020617"
                  strokeWidth="1"
                />
              );
            })}

            {/* Publication Markers */}
            {publications.map((pub) => {
              const ms = new Date(pub.timestamp).getTime();
              if (ms < chartBounds.minT || ms > chartBounds.maxT) return null;
              const cx = getX(ms, 0, 2);
              const cy = getY(pub.actual_22k_rate);
              return (
                <rect
                  key={`pub-${pub.id}`}
                  x={cx - 3.5}
                  y={cy - 3.5}
                  width="7"
                  height="7"
                  transform={`rotate(45 ${cx} ${cy})`}
                  fill="#34d399"
                  stroke="#020617"
                  strokeWidth="1"
                />
              );
            })}

            {/* Alert Trigger Markers */}
            {alertEvents.map((ev) => {
              const ms = new Date(ev.timestamp).getTime();
              if (ms < chartBounds.minT || ms > chartBounds.maxT) return null;
              const cx = getX(ms, 0, 2);
              const cy = getY(ev.current_price);
              return (
                <polygon
                  key={`ev-${ev.id}`}
                  points={`${cx},${cy - 5} ${cx - 4},${cy + 3} ${cx + 4},${cy + 3}`}
                  fill="#fb7185"
                  stroke="#020617"
                  strokeWidth="1"
                />
              );
            })}

            {/* Crosshair */}
            {activePoint && (
              <g>
                <line
                  x1={getX(
                    new Date(activePoint.timestamp).getTime(),
                    hoverIdx ?? visibleSlice.length - 1,
                    visibleSlice.length
                  )}
                  x2={getX(
                    new Date(activePoint.timestamp).getTime(),
                    hoverIdx ?? visibleSlice.length - 1,
                    visibleSlice.length
                  )}
                  y1={PAD_T}
                  y2={PAD_T + plotH}
                  stroke="#94a3b8"
                  strokeDasharray="2 2"
                  strokeWidth="1"
                />
              </g>
            )}

            {/* Start / End IST X-axis labels */}
            <text x={PAD_L} y={H - 6} fill="#64748b" fontSize="8">
              {formatIST(new Date(chartBounds.minT).toISOString())}
            </text>
            <text x={W - PAD_R} y={H - 6} textAnchor="end" fill="#64748b" fontSize="8">
              {formatIST(new Date(chartBounds.maxT).toISOString())}
            </text>
          </svg>

          {/* Interactive Crosshair Tooltip */}
          {activePoint && (
            <div className="mt-2 rounded-2xl border border-slate-800 bg-slate-950/90 px-3 py-2 text-[11px] tabular-nums">
              <div className="flex items-center justify-between text-slate-400">
                <span>{formatIST(activePoint.timestamp)}</span>
                <span className="font-semibold text-amber-300">
                  {activePoint.signal.split(" ")[0]}
                </span>
              </div>
              <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                <span>
                  Pred:{" "}
                  <strong className="font-mono text-amber-300">
                    {formatINR(activePoint.expected_22k_1g)}
                  </strong>
                </span>
                <span>
                  Actual:{" "}
                  <strong className="font-mono text-sky-300">
                    {formatINR(activePoint.actual_22k_1g)}
                  </strong>
                </span>
                <span className="text-slate-400">
                  XAU ${activePoint.xau_usd.toFixed(1)} • FX ₹{activePoint.usd_inr.toFixed(2)}
                </span>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Legend */}
      <div className="mt-3 flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-1">
          <span className="h-0.5 w-3 bg-amber-400" /> Predicted 22K
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="h-0.5 w-3 bg-sky-400" /> Actual (Step)
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="h-0.5 w-3 border-t border-dashed border-rose-400" /> Target
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="h-2 w-2 rotate-45 bg-emerald-400" /> Publication
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="h-2 w-2 rounded-full bg-violet-400" /> Reference
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="text-rose-400">▲</span> Alert
        </span>
      </div>
    </section>
  );
}
