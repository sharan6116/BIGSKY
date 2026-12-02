/**
 * Shared REST API client and formatting helpers for BIGSKY AI DATA CONTAINER.
 */
(() => {
  const TOKEN_KEY = "bigsky_access_token";
  const USER_KEY = "bigsky_user";

  // When served through NGINX on port 3000/80, /api proxies directly to backend:8000.
  const API_BASE = window.BIGSKY_API_BASE || "/api";

  function getToken() {
    return localStorage.getItem(TOKEN_KEY);
  }

  function getUser() {
    const raw = localStorage.getItem(USER_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw);
    } catch {
      return null;
    }
  }

  function setSession(token, user) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  }

  function clearSession() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });

    if (response.status === 401 && !options.skipAuthRedirect) {
      clearSession();
      if (!window.location.pathname.endsWith("login.html") && !window.location.pathname.endsWith("signup.html")) {
        window.location.href = "login.html";
      }
    }

    let data = null;
    const contentType = response.headers.get("Content-Type") || "";
    if (contentType.includes("application/json")) {
      data = await response.json();
    } else if (!response.ok) {
      const text = await response.text();
      data = { detail: text || `Request failed with status ${response.status}` };
    }

    if (!response.ok) {
      let message = "An unexpected error occurred.";
      if (data && typeof data.detail === "string") {
        message = data.detail;
      } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
        message = data.detail.map((err) => err.msg || String(err)).join(" ");
      }
      const error = new Error(message);
      error.status = response.status;
      error.payload = data;
      throw error;
    }

    return data;
  }

  function uploadFileWithProgress(file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const formData = new FormData();
      formData.append("files", file);

      xhr.open("POST", `${API_BASE}/files/upload`, true);
      const token = getToken();
      if (token) {
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      }

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && typeof onProgress === "function") {
          const percent = Math.round((event.loaded / event.total) * 100);
          onProgress(percent);
        }
      };

      xhr.onload = () => {
        let payload = null;
        try {
          payload = JSON.parse(xhr.responseText || "{}");
        } catch {
          payload = { detail: xhr.responseText || "Upload failed." };
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(payload);
        } else {
          if (xhr.status === 401) {
            clearSession();
            window.location.href = "login.html";
          }
          reject(new Error(payload.detail || `Upload failed (${xhr.status})`));
        }
      };

      xhr.onerror = () => reject(new Error("Network error while uploading file."));
      xhr.send(formData);
    });
  }

  async function fetchFileBlob(fileId, inline = false) {
    const token = getToken();
    const response = await fetch(`${API_BASE}/files/${encodeURIComponent(fileId)}/download?inline=${inline}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (response.status === 401) {
      clearSession();
      window.location.href = "login.html";
      throw new Error("Session expired.");
    }
    if (!response.ok) {
      let detail = `Failed to retrieve file (${response.status})`;
      try {
        const errJson = await response.json();
        detail = errJson.detail || detail;
      } catch {
        // Ignore parse errors
      }
      throw new Error(detail);
    }
    const blob = await response.blob();
    return {
      blob,
      contentType: response.headers.get("Content-Type") || blob.type || "application/octet-stream",
    };
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
    const val = bytes / Math.pow(1024, idx);
    return `${val >= 10 || idx === 0 ? val.toFixed(idx === 0 ? 0 : 1) : val.toFixed(2)} ${units[idx]}`;
  }

  function formatDate(isoString) {
    if (!isoString) return "—";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return isoString;
    return date.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  window.BigSkyAPI = {
    API_BASE,
    getToken,
    getUser,
    setSession,
    clearSession,
    request,
    uploadFileWithProgress,
    fetchFileBlob,
    formatBytes,
    formatDate,
    escapeHtml,
  };
})();
