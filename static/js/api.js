/* API fetch client with automatic token & error handling */

window.API = (function () {
  const TOKEN_KEY = "sk_auth_token";

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  function setToken(token) {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  }

  async function request(method, url, body = null) {
    const headers = { Accept: "application/json" };
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const opts = { method, headers, credentials: "same-origin" };
    if (body !== null && method !== "GET") {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(url, opts);
    let data = {};
    try { data = await resp.json(); } catch (_) {}
    if (resp.status === 401 && !url.includes("/api/auth/login")) {
      setToken("");
      if (window.App && window.App.onUnauthorized) window.App.onUnauthorized();
      throw new Error(data.error || "Session expired. Please login again.");
    }
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  return {
    getToken,
    setToken,
    get: (u) => request("GET", u),
    post: (u, b) => request("POST", u, b || {}),
    put: (u, b) => request("PUT", u, b || {}),
    del: (u) => request("DELETE", u),
  };
})();
