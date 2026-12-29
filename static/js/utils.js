/* Utility helpers: escaping, Indian currency formatting, number-to-words, modals, toasts, icons */

window.Utils = (function () {
  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtINR(val, withSymbol = true) {
    const n = Number(val || 0);
    const neg = n < 0;
    const abs = Math.abs(n);
    const fixed = abs % 1 === 0 ? abs.toFixed(0) : abs.toFixed(2);
    const [whole, frac] = fixed.split(".");
    let formatted = whole;
    if (whole.length > 3) {
      const last3 = whole.slice(-3);
      let rest = whole.slice(0, -3);
      const chunks = [];
      while (rest.length > 2) {
        chunks.unshift(rest.slice(-2));
        rest = rest.slice(0, -2);
      }
      if (rest) chunks.unshift(rest);
      formatted = chunks.join(",") + "," + last3;
    }
    const out = frac ? `${formatted}.${frac}` : formatted;
    if (!withSymbol) return neg ? `-${out}` : out;
    return neg ? `-₹${out}` : `₹${out}`;
  }

  function fmtRs(val) {
    const n = Number(val || 0);
    const neg = n < 0;
    const num = fmtINR(Math.abs(n), false);
    return neg ? `-Rs. ${num}` : `Rs. ${num}`;
  }

  function fmtDate(dateStr) {
    if (!dateStr) return "";
    const parts = String(dateStr).split("-");
    if (parts.length !== 3) return dateStr;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const m = parseInt(parts[1], 10) - 1;
    return `${parseInt(parts[2], 10)} ${months[m] || parts[1]} ${parts[0]}`;
  }

  function fmtDateTime(isoStr) {
    if (!isoStr) return "Never";
    const [d, t] = String(isoStr).split(" ");
    if (!t) return fmtDate(d);
    const [hh, mm] = t.split(":");
    let h = parseInt(hh, 10);
    const ampm = h >= 12 ? "PM" : "AM";
    h = h % 12 || 12;
    return `${fmtDate(d)}, ${h}:${mm} ${ampm}`;
  }

  function todayISO() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function amountInWords(amount) {
    let n = Math.round(Math.max(0, Number(amount || 0)));
    if (n === 0) return "Zero Rupees Only";
    const ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
      "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"];
    const tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];
    const two = (num) => (num < 20 ? ones[num] : tens[Math.floor(num / 10)] + (num % 10 ? " " + ones[num % 10] : ""));
    const three = (num) => {
      const p = [];
      if (num >= 100) { p.push(ones[Math.floor(num / 100)] + " Hundred"); num %= 100; }
      if (num > 0) p.push(two(num));
      return p.join(" ");
    };
    const parts = [];
    if (n >= 10000000) { parts.push(three(Math.floor(n / 10000000)) + " Crore"); n %= 10000000; }
    if (n >= 100000) { parts.push(two(Math.floor(n / 100000)) + " Lakh"); n %= 100000; }
    if (n >= 1000) { parts.push(two(Math.floor(n / 1000)) + " Thousand"); n %= 1000; }
    if (n > 0) parts.push(three(n));
    return parts.join(" ") + " Rupees Only";
  }

  function statusBadge(status) {
    const s = String(status || "").toLowerCase();
    if (s === "paid" || s === "active") return `<span class="badge badge-green">${esc(status)}</span>`;
    if (s === "pending" || s === "voided" || s === "removed" || s === "dropout") return `<span class="badge badge-red">${esc(status)}</span>`;
    if (s === "partial" || s === "recovered" || s === "long absent") return `<span class="badge badge-amber">${esc(status)}</span>`;
    if (s === "graduated") return `<span class="badge badge-blue">${esc(status)}</span>`;
    return `<span class="badge badge-slate">${esc(status)}</span>`;
  }

  function toast(message, type = "info", duration = 3500) {
    const root = document.getElementById("toast-root");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    root.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s";
      setTimeout(() => el.remove(), 260);
    }, duration);
  }

  function showModal({ title, bodyHtml, footerHtml = "", wide = false, onOpen = null }) {
    const root = document.getElementById("modal-root");
    root.innerHTML = `
      <div class="modal-box ${wide ? "wide" : ""}">
        <div class="modal-header">
          <h3>${esc(title)}</h3>
          <button class="modal-close" type="button" id="modal-x" aria-label="Close">&times;</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
        ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ""}
      </div>
    `;
    root.classList.remove("hidden");
    const close = () => closeModal();
    document.getElementById("modal-x").addEventListener("click", close);
    root.onclick = (e) => { if (e.target === root) close(); };
    if (onOpen) onOpen(root, close);
  }

  function closeModal() {
    const root = document.getElementById("modal-root");
    root.classList.add("hidden");
    root.innerHTML = "";
    root.onclick = null;
  }

  function confirmDialog({ title, messageHtml, confirmText = "Confirm", confirmClass = "btn-danger", onConfirm }) {
    showModal({
      title,
      bodyHtml: `<div style="font-size:14px;line-height:1.6;">${messageHtml}</div>`,
      footerHtml: `
        <button type="button" class="btn btn-outline" id="cf-cancel">Cancel</button>
        <button type="button" class="btn ${confirmClass}" id="cf-ok">${esc(confirmText)}</button>
      `,
      onOpen: (root, close) => {
        root.querySelector("#cf-cancel").onclick = close;
        root.querySelector("#cf-ok").onclick = async () => {
          const btn = root.querySelector("#cf-ok");
          btn.disabled = true;
          try {
            await onConfirm();
            close();
          } catch (err) {
            btn.disabled = false;
            toast(err.message || "Action failed", "error");
          }
        };
      },
    });
  }

  // Inline SVG icons (zero external dependencies)
  const icons = {
    home: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 10.5L12 3l9 7.5V20a1 1 0 01-1 1h-5.5v-6.5h-5V21H4a1 1 0 01-1-1v-9.5z"/></svg>`,
    money: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/></svg>`,
    bus: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M3 11h18M7 17v3M17 17v3M7 14h.01M17 14h.01"/></svg>`,
    users: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75"/></svg>`,
    userPlus: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2"/><circle cx="8.5" cy="7" r="4"/><path d="M20 8v6M23 11h-6"/></svg>`,
    arrowUp: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 19V5M5 12l7-7 7 7"/></svg>`,
    receipt: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 2v20l3-2 3 2 2-2 2 2 3-2 3 2V2l-3 2-3-2-2 2-2-2-3 2-3-2z"/><path d="M8 9h8M8 13h8M8 17h5"/></svg>`,
    calendar: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`,
    phone: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 16.92v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.5 19.5 0 01-6-6 19.79 19.79 0 01-3.07-8.67A2 2 0 014.11 2h3a2 2 0 012 1.72 12.84 12.84 0 00.7 2.81 2 2 0 01-.45 2.11L8.09 9.91a16 16 0 006 6l1.27-1.27a2 2 0 012.11-.45 12.84 12.84 0 002.81.7A2 2 0 0122 16.92z"/></svg>`,
    download: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>`,
    printer: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 9V2h12v7M6 18H4a2 2 0 01-2-2v-5a2 2 0 012-2h16a2 2 0 012 2v5a2 2 0 01-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>`,
    logout: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/></svg>`,
    search: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="M21 21l-4.35-4.35"/></svg>`,
    settings: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83 0 2 2 0 010-2.83l.06-.06a1.65 1.65 0 00.33-1.82 1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 112.83-2.83l.06.06a1.65 1.65 0 001.82.33H9a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 112.83 2.83l-.06.06a1.65 1.65 0 00-.33 1.82V9c.26.604.852.997 1.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z"/></svg>`,
    history: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12a9 9 0 109-9 9.75 9.75 0 00-6.74 2.74L3 8"/><path d="M3 3v5h5M12 7v5l4 2"/></svg>`,
    sheet: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8M10 9H8"/></svg>`,
  };

  function syncMiniBadge(status) {
    const isSynced = String(status || "").toUpperCase() === "SYNCED";
    return isSynced
      ? `<span class="sync-mini synced" title="Synced to Cloud">● Synced</span>`
      : `<span class="sync-mini pending" title="Saved locally — waiting to sync to Cloud">◐ Pending</span>`;
  }

  return { esc, fmtINR, fmtRs, fmtDate, fmtDateTime, todayISO, amountInWords, statusBadge, syncMiniBadge, toast, showModal, closeModal, confirmDialog, icons };
})();
