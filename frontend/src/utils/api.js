export const API_BASE = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, status = 0, data = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

function extractDetail(data, fallback) {
  if (!data) return fallback;
  if (typeof data === "string") return data || fallback;
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((item) => item?.msg || item?.message || String(item))
      .filter(Boolean)
      .join(". ") || fallback;
  }
  if (typeof data.message === "string") return data.message;
  return fallback;
}

export async function apiRequest(path, { method = "GET", token, body, formData, signal } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  const requestBody =
    formData !== undefined ? formData : body === undefined ? undefined : JSON.stringify(body);

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: requestBody,
      signal,
    });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new ApiError(
      "Cannot reach the Bouncer API. Check your connection and that the service is awake.",
      0
    );
  }

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      extractDetail(data, `Request failed (${response.status})`),
      response.status,
      data
    );
  }

  return data;
}

export async function apiFetchBlob(path, { token, signal } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { headers, signal });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new ApiError(
      "Cannot reach the Bouncer API. Check your connection and that the service is awake.",
      0
    );
  }

  if (!response.ok) {
    let data = null;
    const text = await response.text();
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
    }
    throw new ApiError(
      extractDetail(data, `Request failed (${response.status})`),
      response.status,
      data
    );
  }

  return {
    blob: await response.blob(),
    contentType: response.headers.get("content-type") || "application/octet-stream",
  };
}
