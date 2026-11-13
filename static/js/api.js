export class ApiError extends Error {
  constructor(message, code, status) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export async function api(path, { method = "GET", body } = {}) {
  let resp;
  try {
    resp = await fetch(`/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Mangaseerr ne répond pas. Vérifiez que le conteneur tourne.", "NETWORK", 0);
  }
  if (resp.status === 204) return null;
  let data = null;
  try { data = await resp.json(); } catch { /* corps vide */ }
  if (!resp.ok) {
    const err = data?.error;
    if (resp.status === 401 && err?.code === "AUTH_REQUIRED") {
      document.dispatchEvent(new CustomEvent("auth:required"));
    }
    throw new ApiError(err?.message || `Erreur ${resp.status}`, err?.code || "HTTP", resp.status);
  }
  return data;
}
