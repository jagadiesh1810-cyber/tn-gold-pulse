import { useEffect, useState } from "react";
import { Award, ChevronRight, Target, TrendingUp, X } from "lucide-react";
import { fetchAccuracyDashboard, fetchAccuracySessionDetail } from "../api";

function formatIST(iso) {
  if (!iso) return "Unknown";
  return new Date(iso).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

function formatINR(v) {
  if (v === null || v === undefined) return "—";
  return `₹${Number(v).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export default function AccuracyDashboard({ refreshTrigger }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [selectedSession, setSelectedSession] = useState(null);
  const [sessionDetail, setSessionDetail] = useState(null);

  useEffect(() => {
    let active = true;
    fetchAccuracyDashboard()
      .then((res) => {
        if (active) setData(res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [refreshTrigger]);

  async function openSessionDetail(pubId) {
    setSelectedSession(pubId);
    setSessionDetail(null);
    try {
      const detail = await fetchAccuracySessionDetail(pubId);
      setSessionDetail(detail);
    } catch {
      setSessionDetail({ error: true });
    }
  }

  if (loading) {
    return <div className="h-48 animate-pulse rounded-3xl bg-slate-900" />;
  }

  const overall = data?.summary?.overall || {};
  const bySession = data?.summary?.by_session || {};
  const byLead = data?.summary?.by_lead_time || {};
  const sessions = data?.sessions || [];

  return (
    <section className="space-y-4">
      {/* Accuracy Summary Card */}
      <div className="rounded-3xl border border-slate-800/90 bg-slate-900/75 p-5 shadow-lg">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Award className="h-4 w-4 text-amber-400" />
            <h2 className="text-sm font-bold tracking-wide text-slate-100">
              Prediction Accuracy &amp; Validation
            </h2>
          </div>
          <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-[10px] font-semibold text-slate-300">
            {overall.count || 0} Evaluated
          </span>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-2.5 tabular-nums sm:grid-cols-3">
          <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-3">
            <p className="text-[11px] text-slate-400">Avg Error (MAE)</p>
            <p className="mt-0.5 font-mono text-base font-bold text-amber-300">
              {overall.count ? formatINR(overall.mae) : "—"}
            </p>
            <p className="text-[10px] text-slate-500">
              RMSE: {overall.count ? formatINR(overall.rmse) : "—"}
            </p>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-3">
            <p className="text-[11px] text-slate-400">Direction Accuracy</p>
            <p className="mt-0.5 font-mono text-base font-bold text-emerald-400">
              {overall.count ? `${overall.directional_accuracy_pct}%` : "—"}
            </p>
            <p className="text-[10px] text-slate-500">
              Avg Lead: {overall.count ? `${overall.avg_lead_time_minutes}m` : "—"}
            </p>
          </div>

          <div className="col-span-2 rounded-2xl border border-slate-800 bg-slate-950/70 p-3 sm:col-span-1">
            <p className="text-[11px] text-slate-400">Best / Worst Error</p>
            <p className="mt-0.5 font-mono text-sm font-semibold text-slate-200">
              {overall.count
                ? `₹${overall.best_error.toFixed(0)} / ₹${overall.worst_error.toFixed(0)}`
                : "—"}
            </p>
            <p className="text-[10px] text-slate-500">
              Within ₹25: {overall.count ? `${overall.within_25_pct}%` : "—"} • ₹50:{" "}
              {overall.count ? `${overall.within_50_pct}%` : "—"}
            </p>
          </div>
        </div>

        {/* Session & Lead-Time Breakdown */}
        {(Object.keys(bySession).length > 0 || Object.keys(byLead).length > 0) && (
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-2xl border border-slate-800 bg-slate-950/50 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                By Session (MAE / Dir)
              </p>
              <div className="mt-2 space-y-1.5 text-xs tabular-nums">
                {Object.entries(bySession).map(([sess, m]) => (
                  <div key={sess} className="flex items-center justify-between">
                    <span className="capitalize text-slate-300">{sess}</span>
                    <span className="font-mono text-slate-200">
                      ₹{m.mae} ({m.directional_accuracy_pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-800 bg-slate-950/50 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                By Lead Time (MAE)
              </p>
              <div className="mt-2 space-y-1.5 text-xs tabular-nums">
                {Object.entries(byLead).map(([cp, m]) => (
                  <div key={cp} className="flex items-center justify-between">
                    <span className="text-slate-300">{cp.replace(/_/g, " ")}</span>
                    <span className="font-mono text-amber-300">
                      ₹{m.mae} ({m.count})
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Evaluated Sessions List */}
        <div className="mt-4 border-t border-slate-800/80 pt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Published Sessions &amp; Validations
          </p>

          {sessions.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">
              No validated rate publications recorded yet. Validation runs automatically whenever a new Chennai rate is published or manually entered.
            </p>
          ) : (
            <div className="mt-2 space-y-2">
              {sessions.map(({ publication, primary_validation }) => (
                <button
                  key={publication.id}
                  type="button"
                  onClick={() => openSessionDetail(publication.id)}
                  className="flex w-full items-center justify-between rounded-2xl border border-slate-800 bg-slate-950/70 px-3 py-2.5 text-left text-xs transition hover:border-amber-500/40"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-white">
                        {publication.publication_date}
                      </span>
                      <span className="rounded-md bg-slate-800 px-1.5 py-0.5 text-[10px] capitalize text-amber-300">
                        {publication.session}
                      </span>
                      {primary_validation && (
                        <span
                          className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${
                            primary_validation.directional_correct
                              ? "bg-emerald-500/15 text-emerald-300"
                              : "bg-rose-500/15 text-rose-300"
                          }`}
                        >
                          {primary_validation.directional_correct ? "Dir ✓" : "Dir ✕"}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400 tabular-nums">
                      Actual: <strong className="text-slate-200">{formatINR(publication.actual_22k_rate)}</strong>
                      {primary_validation ? (
                        <>
                          {" "}
                          • Pred: <strong className="text-amber-300">{formatINR(primary_validation.predicted_rate)}</strong>{" "}
                          • Err: <strong>₹{primary_validation.absolute_error}</strong>
                        </>
                      ) : (
                        " • Baseline reference recorded"
                      )}
                    </p>
                  </div>
                  <ChevronRight className="h-4 w-4 text-slate-500" />
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Session Drill-Down Modal */}
      {selectedSession !== null && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/80 p-4 backdrop-blur-sm sm:items-center">
          <div className="max-h-[85vh] w-full max-w-md overflow-y-auto rounded-3xl border border-slate-800 bg-slate-900 p-5 shadow-2xl">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Target className="h-4 w-4 text-amber-400" />
                <h3 className="text-sm font-bold text-white">
                  Session Validation Detail
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setSelectedSession(null)}
                className="rounded-xl bg-slate-800 p-1.5 text-slate-300 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {!sessionDetail ? (
              <div className="mt-4 h-32 animate-pulse rounded-2xl bg-slate-800" />
            ) : sessionDetail.error ? (
              <p className="mt-4 text-xs text-rose-400">
                Unable to load session details.
              </p>
            ) : (
              <div className="mt-4 space-y-3 text-xs">
                <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-3">
                  <p className="font-semibold text-white">
                    {sessionDetail.publication.publication_date} (
                    {sessionDetail.publication.session})
                  </p>
                  <p className="mt-1 text-slate-400">
                    Actual: <strong className="text-white">{formatINR(sessionDetail.publication.actual_22k_rate)}</strong>{" "}
                    • Published: {formatIST(sessionDetail.publication.publication_timestamp || sessionDetail.publication.detection_timestamp)}
                  </p>
                </div>

                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Lead-Time Checkpoints
                  </p>
                  {sessionDetail.checkpoints.length === 0 ? (
                    <p className="mt-1 text-slate-500">
                      No pre-publication predictions existed before this reference.
                    </p>
                  ) : (
                    <div className="mt-1.5 space-y-1.5">
                      {sessionDetail.checkpoints.map((cp) => (
                        <div
                          key={cp.id}
                          className="flex items-center justify-between rounded-xl bg-slate-950/70 px-3 py-2 tabular-nums"
                        >
                          <div>
                            <span className="font-semibold text-slate-200">
                              {cp.checkpoint.replace(/_/g, " ")}
                            </span>
                            <p className="text-[10px] text-slate-500">
                              {formatIST(cp.prediction_generated_at)} ({cp.lead_time_minutes}m lead)
                            </p>
                          </div>
                          <div className="text-right font-mono">
                            <span className="text-amber-300">{formatINR(cp.predicted_rate)}</span>
                            <p className="text-[10px] text-slate-400">
                              Err: ₹{cp.absolute_error} ({cp.percentage_error.toFixed(2)}%)
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <p className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    <TrendingUp className="h-3.5 w-3.5" />
                    24h Pre-Publication Movement ({sessionDetail.pre_publication_movement.length} pts)
                  </p>
                  {(() => {
                    const pts = sessionDetail.pre_publication_movement || [];
                    const actualRate = sessionDetail.publication.actual_22k_rate;
                    if (pts.length === 0) return null;
                    let closest = pts[0];
                    let minDiff = Math.abs(pts[0].expected_22k_1g - actualRate);
                    pts.forEach((pt) => {
                      const d = Math.abs(pt.expected_22k_1g - actualRate);
                      if (d < minDiff) {
                        minDiff = d;
                        closest = pt;
                      }
                    });
                    return (
                      <div className="mt-1.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-[11px] text-emerald-200">
                        Closest / Matched Published Rate:{" "}
                        <strong className="font-mono">
                          {formatINR(closest.expected_22k_1g)}
                        </strong>{" "}
                        at <strong>{formatIST(closest.timestamp)}</strong> (diff ₹
                        {minDiff.toFixed(2)})
                      </div>
                    );
                  })()}
                  <div className="mt-1.5 max-h-40 space-y-1 overflow-y-auto pr-1">
                    {sessionDetail.pre_publication_movement.map((pt) => {
                      const diffToActual = Math.abs(
                        pt.expected_22k_1g - sessionDetail.publication.actual_22k_rate
                      );
                      const isHit = diffToActual <= 5;
                      return (
                        <div
                          key={pt.id}
                          className={`flex items-center justify-between rounded-lg px-2.5 py-1 text-[11px] tabular-nums ${
                            isHit
                              ? "border border-emerald-500/40 bg-emerald-500/10"
                              : "bg-slate-950/50"
                          }`}
                        >
                          <span className="text-slate-400">{formatIST(pt.timestamp)}</span>
                          <span className="font-mono text-slate-200">
                            {formatINR(pt.expected_22k_1g)}
                            {isHit && (
                              <span className="ml-1.5 text-[10px] font-semibold text-emerald-300">
                                (Hit)
                              </span>
                            )}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
