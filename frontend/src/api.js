const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json();
}

export function fetchDashboard(force = false) {
  const qs = force ? "?force=true" : "";
  return request(`/api/dashboard${qs}`);
}

export function updateSettings(payload) {
  return request("/api/settings", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function triggerTestAlert() {
  return request("/api/test-alert", {
    method: "POST",
  });
}

export function clearAlertLogs() {
  return request("/api/alerts", {
    method: "DELETE",
  });
}

export function deleteAlertTarget() {
  return request("/api/alert-target", {
    method: "DELETE",
  });
}

export function upsertAlertTarget(targetPrice, alertMode) {
  return request("/api/alert-targets", {
    method: "POST",
    body: JSON.stringify({
      target_price: targetPrice,
      alert_mode: alertMode,
    }),
  });
}

export function updateAlertTarget(id, payload) {
  return request(`/api/alert-targets/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteAlertTargetById(id) {
  return request(`/api/alert-targets/${id}`, {
    method: "DELETE",
  });
}

export function fetchPredictionChart(range = "24h", start = null, end = null) {
  const params = new URLSearchParams({ range });
  if (range === "custom" && start && end) {
    params.set("start", start);
    params.set("end", end);
  }
  return request(`/api/predictions/chart?${params.toString()}`);
}

export function fetchAccuracyDashboard() {
  return request("/api/accuracy");
}

export function fetchAccuracySessionDetail(publicationId) {
  return request(`/api/accuracy/session/${publicationId}`);
}
