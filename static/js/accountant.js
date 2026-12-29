/* =========================================================================
   Accountant Dashboard (Accountant 1 & Accountant 2)
   Quick Lookup, Collect Fee & Discount, Dual Receipt Print/PDF,
   Today's Collection Report, Parent Call Follow-Up List
   ========================================================================= */

window.AccountantModule = (function () {
  const { esc, fmtINR, fmtDate, fmtDateTime, todayISO, statusBadge, syncMiniBadge, toast, showModal, icons } = window.Utils;

  const TABS = [
    { id: "collect", label: "Collect Fee & Billing", icon: icons.receipt },
    { id: "today", label: "Today's Collection", icon: icons.calendar },
    { id: "followup", label: "Call Follow-Up List", icon: icons.phone },
    { id: "receipts", label: "Receipt History", icon: icons.history },
  ];

  let state = {
    tab: "collect",
    lookupCode: "",
    lookupData: null,
    feeType: "Both",
    todayDate: todayISO(),
    todayAcc: "",
    followClass: "",
    followRoute: "",
    followQ: "",
    receiptQ: "",
    classes: [],
    routes: [],
  };

  function getTabs() {
    return TABS;
  }

  async function render(container, tabId) {
    if (tabId) state.tab = tabId;
    try {
      const [classes, routes] = await Promise.all([
        API.get("/api/classes"),
        API.get("/api/routes"),
      ]);
      state.classes = classes;
      state.routes = routes;

      switch (state.tab) {
        case "collect": return await renderCollect(container);
        case "today": return await renderTodayCollection(container);
        case "followup": return await renderFollowUp(container);
        case "receipts": return await renderReceiptHistory(container);
        default: return await renderCollect(container);
      }
    } catch (err) {
      container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  // -----------------------------------------------------------------------
  // COLLECT FEE & QUICK LOOKUP
  // -----------------------------------------------------------------------
  async function renderCollect(container) {
    const user = App.getUser();
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Fee Collection &amp; Billing Counter</h2>
            <p>Logged in as <strong>${esc(user.display_name)}</strong> (${esc(user.username)}) &bull; Every receipt shows your name</p>
          </div>
        </div>
        <div class="dash-actions">
          <button class="btn btn-outline" id="btn-acc-today">${icons.calendar} Today's Collection</button>
          <button class="btn btn-outline" id="btn-acc-follow">${icons.phone} Call Follow-Up List</button>
          <button class="btn btn-success" id="btn-acc-backup">${icons.download} Excel Backup</button>
        </div>
      </div>

      <div class="card">
        <div class="card-body">
          <form id="form-quick-lookup" class="lookup-bar">
            <input type="text" id="lookup-code-input" class="lookup-input" placeholder="Enter Student Unique Code (e.g. VS-102)" value="${esc(state.lookupCode)}" autofocus autocomplete="off" />
            <button type="submit" class="btn btn-primary btn-lg">${icons.search} Lookup Student</button>
          </form>
          <div class="form-hint mt-2">Tip: Press <strong>Enter</strong> after typing the student code for instant billing during busy school mornings. Quick test codes: <button type="button" class="btn btn-sm btn-soft-primary quick-pick" data-c="VS-102">VS-102</button> <button type="button" class="btn btn-sm btn-soft-primary quick-pick" data-c="VS-105">VS-105</button> <button type="button" class="btn btn-sm btn-soft-primary quick-pick" data-c="VS-106">VS-106</button> <button type="button" class="btn btn-sm btn-soft-primary quick-pick" data-c="VS-114">VS-114</button></div>
        </div>
      </div>

      <div id="lookup-result-area"></div>
    `;

    container.querySelector("#btn-acc-today").onclick = () => App.switchTab("today");
    container.querySelector("#btn-acc-follow").onclick = () => App.switchTab("followup");
    container.querySelector("#btn-acc-backup").onclick = () => App.downloadExcelBackup();

    container.querySelectorAll(".quick-pick").forEach((b) => {
      b.onclick = () => {
        container.querySelector("#lookup-code-input").value = b.dataset.c;
        doLookup(b.dataset.c);
      };
    });

    const input = container.querySelector("#lookup-code-input");
    container.querySelector("#form-quick-lookup").onsubmit = (e) => {
      e.preventDefault();
      doLookup(input.value);
    };

    async function doLookup(codeRaw) {
      const code = (codeRaw || "").trim().toUpperCase();
      if (!code) return;
      state.lookupCode = code;
      const area = container.querySelector("#lookup-result-area");
      area.innerHTML = `<div class="card"><div class="card-body text-muted">Looking up ${esc(code)}...</div></div>`;
      try {
        const data = await API.get(`/api/students/lookup?code=${encodeURIComponent(code)}`);
        state.lookupData = data;
        renderLookupResult(area, data, doLookup);
      } catch (err) {
        area.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
      }
    }

    if (state.lookupCode) doLookup(state.lookupCode);
  }

  function renderLookupResult(area, data, refreshFn) {
    const s = data.student;
    const remTuition = Math.max(0, s.tuition_fee_annual - s.tuition_paid);
    const remBus = Math.max(0, s.transport_fee_annual - s.transport_paid);

    area.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3>
            <span class="code-chip">${esc(s.unique_code)}</span>
            ${esc(s.student_name)} &mdash; ${statusBadge(s.fee_status)}
            ${s.status !== "Active" ? statusBadge(s.status) : ""}
          </h3>
          <span class="form-hint">Academic Year: <strong>${esc(data.academic_year)}</strong></span>
        </div>
        <div class="card-body">
          <div class="student-banner">
            <div class="student-banner-item"><div class="lbl">Class</div><div class="val">${esc(s.class_name)}</div></div>
            <div class="student-banner-item"><div class="lbl">Parent Name</div><div class="val">${esc(s.parent_name)}</div></div>
            <div class="student-banner-item"><div class="lbl">Mobile Number</div><div class="val">${esc(s.phone)}</div></div>
            <div class="student-banner-item"><div class="lbl">Bus Route</div><div class="val">${esc(s.bus_route_name)}</div></div>
            <div class="student-banner-item"><div class="lbl">Adm. No. / Aadhar</div><div class="val" style="font-size:13px;">${esc(s.admission_number || "—")}<div class="form-hint">${esc(s.aadhar_number || "—")}</div></div></div>
            <div class="student-banner-item">
              <div class="lbl">Fee Paid Percentage</div>
              <div class="val" style="color:${s.paid_pct >= 75 ? "var(--green-text)" : s.paid_pct >= 50 ? "var(--primary)" : s.paid_pct >= 25 ? "var(--amber-text)" : "var(--red-text)"};">${s.paid_pct}% Paid</div>
              <div class="form-hint">Tuition: ${s.tuition_pct}% ${s.concession_tuition ? "• Free Tuition" : ""} ${s.concession_transport ? "• Free Bus" : ""}</div>
            </div>
          </div>

          <div class="term-grid">
            ${[1, 2, 3].map((t) => {
              const due = Number(s[`term${t}_due`] || 0);
              const paid = Number(s[`term${t}_paid`] || 0);
              const disc = Number(s[`term${t}_discount`] || 0);
              const rem = Number(s[`term${t}_remaining`] || 0);
              const tp = Number(s[`term${t}_pct`] || 0);
              const cls = tp >= 75 ? "green" : tp >= 50 ? "blue" : tp >= 25 ? "amber" : "red";
              return `
                <div class="term-card t${t}">
                  <div class="term-card-head">
                    <h4>Term ${t} Tuition</h4>
                    <span class="pct-pill-mini ${cls}">${tp}% Paid</span>
                  </div>
                  <div class="term-row"><span class="k">Term ${t} Fee</span><span class="v">${esc(fmtINR(due))}</span></div>
                  <div class="term-row"><span class="k">Paid (Waterfall)</span><span class="v text-green">${esc(fmtINR(paid))}</span></div>
                  ${disc > 0 ? `<div class="term-row"><span class="k">Discount</span><span class="v text-amber">${esc(fmtINR(disc))}</span></div>` : ""}
                  <div class="term-row"><span class="k">Remaining</span><span class="v ${rem > 0 ? "text-red" : "text-green"}">${esc(fmtINR(rem))}</span></div>
                  <div class="progress-track mt-2"><div class="progress-fill" style="width:${tp}%"></div></div>
                </div>
              `;
            }).join("")}
          </div>

          <div class="fee-summary-strip">
            <div class="fee-box"><div class="lbl">Total Tuition Fee</div><div class="val">${esc(fmtINR(s.tuition_fee_annual))}</div><div class="form-hint">Paid: ${esc(fmtINR(s.tuition_paid))} (${s.tuition_pct}%)</div></div>
            <div class="fee-box"><div class="lbl">Total Transport Fee</div><div class="val">${esc(fmtINR(s.transport_fee_annual))}</div><div class="form-hint">Paid: ${esc(fmtINR(s.transport_paid))}</div></div>
            <div class="fee-box disc"><div class="lbl">Discounts Given</div><div class="val">${esc(fmtINR(s.discount_given))}</div></div>
            <div class="fee-box paid"><div class="lbl">Total Paid So Far</div><div class="val">${esc(fmtINR(s.total_paid))}</div><div class="form-hint">${s.paid_pct}% of Total</div></div>
            <div class="fee-box rem"><div class="lbl">Remaining Balance</div><div class="val">${esc(fmtINR(s.remaining_balance))}</div></div>
          </div>

          ${s.status !== "Active"
            ? `<div class="alert alert-warning">This student is currently <strong>${esc(s.status)}</strong>. New fee payments are disabled for inactive students.</div>`
            : `
            <form id="form-collect-fee" style="border-top:1px solid var(--border);padding-top:16px;margin-top:6px;">
              <h4 style="margin:0 0 12px;font-size:15px;">Record New Payment</h4>

              <div class="form-group mb-3">
                <label>Payment Type</label>
                <div class="seg-group" id="fee-type-seg">
                  <button type="button" class="seg-btn ${state.feeType === "Tuition Fee" ? "active" : ""}" data-type="Tuition Fee">Tuition Fee</button>
                  <button type="button" class="seg-btn ${state.feeType === "Transport Fee" ? "active" : ""}" data-type="Transport Fee">Transport Fee</button>
                  <button type="button" class="seg-btn ${state.feeType === "Both" ? "active" : ""}" data-type="Both">Both (Tuition + Transport)</button>
                </div>
              </div>

              <div class="form-grid">
                <div class="form-group" id="grp-tuition">
                  <label>Tuition Amount Paid (₹)</label>
                  <input type="number" id="pay-tuition" class="form-control" min="0" step="1" placeholder="0" value="${remTuition > 0 && state.feeType !== "Transport Fee" ? remTuition : 0}" />
                </div>
                <div class="form-group" id="grp-transport">
                  <label>Transport Amount Paid (₹)</label>
                  <input type="number" id="pay-transport" class="form-control" min="0" step="1" placeholder="0" value="${remBus > 0 && state.feeType !== "Tuition Fee" ? remBus : 0}" />
                </div>
                <div class="form-group">
                  <label>Optional Discount (₹)</label>
                  <input type="number" id="pay-disc" class="form-control" min="0" step="1" value="0" />
                </div>
                <div class="form-group">
                  <label>Discount Reason (Note)</label>
                  <input type="text" id="pay-dreason" class="form-control" placeholder="e.g. Sibling / Merit concession" />
                </div>
                <div class="form-group">
                  <label>Payment Mode <span class="req">*</span></label>
                  <select id="pay-mode" class="form-control">
                    <option value="Cash">Cash</option>
                    <option value="UPI">UPI</option>
                    <option value="Bank Transfer">Bank Transfer</option>
                    <option value="Cheque">Cheque</option>
                    <option value="Card">Card</option>
                  </select>
                </div>
                <div class="form-group">
                  <label>UPI Ref / Cheque No. (Optional)</label>
                  <input type="text" id="pay-ref" class="form-control" placeholder="Optional transaction reference" />
                </div>
                <div class="form-group">
                  <label>Term / Period Label</label>
                  <input type="text" id="pay-period" class="form-control" value="Academic Year ${esc(data.academic_year)}" />
                </div>
              </div>

              <div class="alert alert-info mt-3" id="pay-live-summary"></div>

              <div class="flex-gap mt-3">
                <button type="submit" id="btn-save-pay" class="btn btn-success btn-lg">${icons.printer} Save Payment &amp; Print Dual Receipt</button>
                <span class="form-hint">Automatically saves PDF receipt (Parent + Duplicate Office Copy) and updates Excel backup.</span>
              </div>
            </form>
          `}
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>Payment History for ${esc(s.student_name)} (${data.payments.length})</h3></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Receipt No.</th><th>Date</th><th>Year</th><th>Fee Type</th><th class="num">Amount Paid</th><th class="num">Discount</th><th>Mode</th><th>Collected By</th><th class="center">Status</th><th>Receipt</th></tr>
            </thead>
            <tbody>
              ${data.payments.map((p) => `
                <tr>
                  <td><span class="code-chip">${esc(p.receipt_no)}</span>${syncMiniBadge(p.sync_status)}</td>
                  <td class="no-wrap">${esc(fmtDate(p.payment_date))}</td>
                  <td>${esc(p.academic_year)}</td>
                  <td>${esc(p.fee_type)}</td>
                  <td class="num"><strong>${esc(fmtINR(p.amount_paid))}</strong></td>
                  <td class="num text-amber">${esc(fmtINR(p.discount_amount))}</td>
                  <td>${esc(p.payment_mode)}</td>
                  <td>${esc(p.collected_by_name)}</td>
                  <td class="center">${statusBadge(p.status)}</td>
                  <td class="no-wrap">
                    <button class="btn btn-sm btn-soft-primary btn-reprint-rcpt" data-no="${esc(p.receipt_no)}">${icons.printer} Print</button>
                    <a class="btn btn-sm btn-outline" href="/api/payments/receipt/${encodeURIComponent(p.receipt_no)}/pdf?download=1" target="_blank">PDF</a>
                  </td>
                </tr>
              `).join("") || `<tr><td colspan="10" class="center text-muted" style="padding:20px;">No payments recorded yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    area.querySelectorAll(".btn-reprint-rcpt").forEach((btn) => {
      btn.onclick = () => openReceiptPreviewModal(btn.dataset.no);
    });

    const form = area.querySelector("#form-collect-fee");
    if (!form) return;

    const grpT = area.querySelector("#grp-tuition");
    const grpB = area.querySelector("#grp-transport");
    const inpT = area.querySelector("#pay-tuition");
    const inpB = area.querySelector("#pay-transport");
    const inpD = area.querySelector("#pay-disc");
    const live = area.querySelector("#pay-live-summary");

    function syncSegVisibility() {
      if (state.feeType === "Tuition Fee") {
        grpT.classList.remove("hidden");
        grpB.classList.add("hidden");
        inpB.value = 0;
      } else if (state.feeType === "Transport Fee") {
        grpT.classList.add("hidden");
        grpB.classList.remove("hidden");
        inpT.value = 0;
      } else {
        grpT.classList.remove("hidden");
        grpB.classList.remove("hidden");
      }
      updateLive();
    }

    function updateLive() {
      const tVal = Math.max(0, Number(inpT.value || 0));
      const bVal = Math.max(0, Number(inpB.value || 0));
      const dVal = Math.max(0, Number(inpD.value || 0));
      const nowTotal = tVal + bVal;
      const newRem = Math.max(0, s.remaining_balance - nowTotal - dVal);
      live.innerHTML = `Collecting Now: <strong style="color:var(--green-text);font-size:15px;">${esc(fmtINR(nowTotal))}</strong> &bull; Discount: <strong>${esc(fmtINR(dVal))}</strong> &bull; Estimated New Balance: <strong style="color:${newRem > 0 ? "var(--red-text)" : "var(--green-text)"};">${esc(fmtINR(newRem))}</strong>`;
    }

    area.querySelectorAll("#fee-type-seg .seg-btn").forEach((b) => {
      b.onclick = () => {
        area.querySelectorAll("#fee-type-seg .seg-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        state.feeType = b.dataset.type;
        if (state.feeType === "Tuition Fee") inpT.value = remTuition;
        if (state.feeType === "Transport Fee") inpB.value = remBus;
        if (state.feeType === "Both") { inpT.value = remTuition; inpB.value = remBus; }
        syncSegVisibility();
      };
    });

    inpT.oninput = updateLive;
    inpB.oninput = updateLive;
    inpD.oninput = updateLive;
    syncSegVisibility();

    form.onsubmit = async (e) => {
      e.preventDefault();
      const tVal = Number(inpT.value || 0);
      const bVal = Number(inpB.value || 0);
      const dVal = Number(inpD.value || 0);
      if (tVal < 0 || bVal < 0 || dVal < 0) {
        toast("Negative amounts are not allowed.", "warning");
        return;
      }
      if (tVal + bVal <= 0 && dVal <= 0) {
        toast("Please enter a payment amount greater than ₹0.", "warning");
        return;
      }
      const btn = area.querySelector("#btn-save-pay");
      btn.disabled = true;
      try {
        const res = await API.post("/api/payments", {
          student_id: s.id,
          fee_type: state.feeType,
          tuition_paid: tVal,
          transport_paid: bVal,
          amount_paid: tVal + bVal,
          discount_amount: dVal,
          discount_reason: area.querySelector("#pay-dreason").value.trim(),
          payment_mode: area.querySelector("#pay-mode").value,
          payment_reference: area.querySelector("#pay-ref").value.trim(),
          period_label: area.querySelector("#pay-period").value.trim(),
        });
        toast(`Payment saved! Receipt ${res.receipt_no} generated & Excel backup updated.`, "success", 4500);
        App.refreshBackupChip();
        App.refreshSyncBadge();
        // Open dual receipt preview modal immediately with Print & PDF save buttons!
        showDualReceiptModal(res.payment, res.ledger, res.settings, res.pdf_url, res.pdf_saved_path);
        refreshFn(s.unique_code);
      } catch (err) {
        toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    };
  }

  async function openReceiptPreviewModal(receiptNo) {
    try {
      const data = await API.get(`/api/payments/receipt/${encodeURIComponent(receiptNo)}`);
      showDualReceiptModal(data.payment, data.ledger, data.settings, data.pdf_url, data.payment ? data.payment.pdf_path : "");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function showDualReceiptModal(payment, ledger, settings, pdfUrl, savedPath = "") {
    showModal({
      title: `Dual Fee Receipt — ${payment.receipt_no} (Saved to Local Folder)`,
      wide: true,
      bodyHtml: `
        <div class="alert alert-success">
          PDF Copy automatically saved on this computer: <strong><code>${esc(savedPath || (payment.receipt_no + ".pdf"))}</code></strong><br/>
          Excel crash-protection backup updated!
        </div>
        ${PrintTemplates.renderDualReceiptHtml(payment, ledger, settings)}
      `,
      footerHtml: `
        <a class="btn btn-outline" href="${esc(pdfUrl)}?download=1" target="_blank">${icons.download} Download Dual PDF</a>
        <a class="btn btn-soft-primary" href="${esc(pdfUrl)}" target="_blank">Open PDF in Tab</a>
        <button class="btn btn-primary" id="md-print-dual">${icons.printer} Print Receipt (A4)</button>
        <button class="btn btn-outline" id="md-close-rcpt">Done</button>
      `,
      onOpen: (root, close) => {
        root.querySelector("#md-close-rcpt").onclick = close;
        root.querySelector("#md-print-dual").onclick = () => PrintTemplates.printDualReceipt(payment, ledger, settings);
      },
    });
  }

  // -----------------------------------------------------------------------
  // TODAY'S COLLECTION REPORT (For Evening Principal Handover)
  // -----------------------------------------------------------------------
  async function renderTodayCollection(container) {
    const report = await API.get(`/api/payments/daily?date=${encodeURIComponent(state.todayDate)}&accountant=${encodeURIComponent(state.todayAcc)}`);

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Today's Collection Report</h2>
            <p>Evening handover summary for the Principal &bull; ${esc(fmtDate(report.date))}</p>
          </div>
        </div>
        <div class="dash-actions">
          <input type="date" id="td-date" class="form-control" value="${esc(state.todayDate)}" style="height:38px;" />
          <select id="td-acc" class="form-control" style="height:38px;">
            <option value="">All Accountants (Combined)</option>
            <option value="accountant1" ${state.todayAcc === "accountant1" ? "selected" : ""}>Accountant 1</option>
            <option value="accountant2" ${state.todayAcc === "accountant2" ? "selected" : ""}>Accountant 2</option>
          </select>
          <button class="btn btn-primary" id="btn-td-print">${icons.printer} Print Report (A4)</button>
          <button class="btn btn-success" id="btn-td-excel">${icons.download} Excel Backup</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Tuition Fees Today</div><div class="kpi-value">${esc(fmtINR(report.tuition_total))}</div></div>
        <div class="kpi-card navy"><div class="kpi-label">Transport Fees Today</div><div class="kpi-value">${esc(fmtINR(report.transport_total))}</div></div>
        <div class="kpi-card amber"><div class="kpi-label">Discounts Today</div><div class="kpi-value">${esc(fmtINR(report.discount_total))}</div></div>
        <div class="kpi-card green"><div class="kpi-label">Grand Total Collected Today</div><div class="kpi-value" style="color:var(--green-text);">${esc(fmtINR(report.grand_total))}</div><div class="kpi-sub">${report.receipt_count} valid receipts</div></div>
      </div>

      <div class="card">
        <div class="card-header"><h3>All Students Who Paid (${esc(fmtDate(report.date))})</h3></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Time</th><th>Receipt No.</th><th>Code</th><th>Student Name</th><th>Class</th>
                <th>Fee Type</th><th class="num">Amount</th><th class="num">Discount</th>
                <th>Mode</th><th>Collected By</th><th class="center">Status</th><th></th>
              </tr>
            </thead>
            <tbody>
              ${report.payments.map((p) => `
                <tr>
                  <td>${esc((p.payment_time || "").slice(0, 5))}</td>
                  <td><span class="code-chip">${esc(p.receipt_no)}</span>${syncMiniBadge(p.sync_status)}</td>
                  <td>${esc(p.student_code)}</td>
                  <td><strong>${esc(p.student_name)}</strong></td>
                  <td class="no-wrap">${esc(p.class_name)}</td>
                  <td>${esc(p.fee_type)}</td>
                  <td class="num"><strong>${esc(fmtINR(p.amount_paid))}</strong></td>
                  <td class="num text-amber">${esc(fmtINR(p.discount_amount))}</td>
                  <td>${esc(p.payment_mode)}</td>
                  <td>${esc(p.collected_by_name)}</td>
                  <td class="center">${statusBadge(p.status)}</td>
                  <td><button class="btn btn-sm btn-outline btn-td-rcpt" data-no="${esc(p.receipt_no)}">Receipt</button></td>
                </tr>
              `).join("") || `<tr><td colspan="12" class="center text-muted" style="padding:26px;">No payments recorded on this date.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelector("#td-date").onchange = (e) => { state.todayDate = e.target.value; renderTodayCollection(container); };
    container.querySelector("#td-acc").onchange = (e) => { state.todayAcc = e.target.value; renderTodayCollection(container); };
    container.querySelector("#btn-td-print").onclick = () => PrintTemplates.printDailyReport(report, App.getSettings());
    container.querySelector("#btn-td-excel").onclick = () => App.downloadExcelBackup();
    container.querySelectorAll(".btn-td-rcpt").forEach((b) => { b.onclick = () => openReceiptPreviewModal(b.dataset.no); });
  }

  // -----------------------------------------------------------------------
  // PARENT FOLLOW-UP CALL SHEET (Wide Remarks Column, Editable + Printable)
  // -----------------------------------------------------------------------
  async function renderFollowUp(container) {
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Parent Follow-Up Call Sheet</h2>
            <p>Students with remaining balance. Notes auto-sync to Excel Sheet 4 ("Follow-Up Remarks") and print roomy on A4.</p>
          </div>
        </div>
        <div class="dash-actions">
          <button class="btn btn-primary" id="btn-fu-print">${icons.printer} Print Call Sheet (A4)</button>
          <button class="btn btn-success" id="btn-fu-excel">${icons.download} Excel Backup</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div class="filter-bar" style="width:100%;">
            <select id="fu-class" class="form-control">
              <option value="">All Classes</option>
              ${state.classes.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}
            </select>
            <select id="fu-route" class="form-control">
              <option value="">All Bus Routes</option>
              <option value="none">No Bus</option>
              ${state.routes.map((r) => `<option value="${r.id}">${esc(r.route_name)}</option>`).join("")}
            </select>
            <input type="text" id="fu-q" class="form-control" style="flex:1;min-width:200px;" placeholder="Search code, student, parent, phone..." value="${esc(state.followQ)}" />
          </div>
        </div>
        <div class="table-wrap" id="fu-table-wrap"></div>
      </div>
    `;

    container.querySelector("#fu-class").value = state.followClass;
    container.querySelector("#fu-route").value = state.followRoute;

    let currentList = [];

    async function loadList() {
      const qs = new URLSearchParams({ status: "Active", fee_status: "unpaid_all" });
      if (state.followClass) qs.set("class_id", state.followClass);
      if (state.followRoute) qs.set("route_id", state.followRoute);
      if (state.followQ) qs.set("q", state.followQ);
      currentList = await API.get(`/api/students?${qs.toString()}`);

      const totRem = currentList.reduce((a, s) => a + s.remaining_balance, 0);

      container.querySelector("#fu-table-wrap").innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Code</th><th>Student Name</th><th>Class</th><th>Parent Name &amp; Mobile</th>
              <th class="num">Total Fee</th><th class="num">Paid</th><th class="num">Remaining</th>
              <th style="min-width:280px;width:30%;">Remarks / Promise Date / Call Notes</th>
            </tr>
          </thead>
          <tbody>
            ${currentList.map((s) => `
              <tr>
                <td><span class="code-chip">${esc(s.unique_code)}</span></td>
                <td><strong>${esc(s.student_name)}</strong></td>
                <td class="no-wrap">${esc(s.class_name)}</td>
                <td><strong>${esc(s.parent_name)}</strong><div class="form-hint">${esc(s.phone)}</div></td>
                <td class="num">${esc(fmtINR(s.gross_total_fee))}</td>
                <td class="num text-green">${esc(fmtINR(s.total_paid))}</td>
                <td class="num text-red">${esc(fmtINR(s.remaining_balance))}</td>
                <td>
                  <div style="display:flex;gap:6px;align-items:flex-start;">
                    <textarea class="remark-input" id="rem-${s.id}" rows="2" placeholder="Write call notes or promise date...">${esc(s.follow_up_remarks || "")}</textarea>
                    <button class="btn btn-sm btn-primary btn-save-rem" data-id="${s.id}" data-name="${esc(s.student_name)}">Save</button>
                  </div>
                </td>
              </tr>
            `).join("") || `<tr><td colspan="8" class="center text-muted" style="padding:26px;">🎉 All students are fully paid!</td></tr>`}
          </tbody>
          <tfoot>
            <tr>
              <td colspan="6">Total Remaining Balance (${currentList.length} pending students)</td>
              <td class="num text-red">${esc(fmtINR(totRem))}</td>
              <td></td>
            </tr>
          </tfoot>
        </table>
      `;

      container.querySelectorAll(".btn-save-rem").forEach((btn) => {
        btn.onclick = async () => {
          const sid = btn.dataset.id;
          const text = container.querySelector(`#rem-${sid}`).value.trim();
          btn.disabled = true;
          try {
            await API.put(`/api/students/${sid}/remarks`, { remarks: text });
            const st = currentList.find((x) => String(x.id) === sid);
            if (st) st.follow_up_remarks = text;
            toast(`Remarks saved for ${btn.dataset.name}!`, "success");
            App.refreshBackupChip();
            App.refreshSyncBadge();
          } catch (err) {
            toast(err.message, "error");
          } finally {
            btn.disabled = false;
          }
        };
      });
    }

    container.querySelector("#fu-class").onchange = (e) => { state.followClass = e.target.value; loadList(); };
    container.querySelector("#fu-route").onchange = (e) => { state.followRoute = e.target.value; loadList(); };
    container.querySelector("#fu-q").oninput = (e) => { state.followQ = e.target.value.trim(); loadList(); };
    container.querySelector("#btn-fu-excel").onclick = () => App.downloadExcelBackup();
    container.querySelector("#btn-fu-print").onclick = () => {
      const clsObj = state.classes.find((c) => String(c.id) === state.followClass);
      const label = clsObj ? `Class: ${clsObj.name}` : "All Pending Students";
      PrintTemplates.printCallFollowUpSheet(currentList, App.getSettings(), label);
    };

    await loadList();
  }

  // -----------------------------------------------------------------------
  // RECEIPT HISTORY (Search & Reprint)
  // -----------------------------------------------------------------------
  async function renderReceiptHistory(container) {
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>All Fee Receipts &amp; Reprints</h2>
            <p>Search any receipt number, student code, or name to view, print, or download the dual PDF copy.</p>
          </div>
        </div>
      </div>
      <div class="card">
        <div class="card-header">
          <input type="text" id="rh-q" class="form-control" style="max-width:420px;width:100%;" placeholder="Search receipt no., student code, or student name..." value="${esc(state.receiptQ)}" />
        </div>
        <div class="table-wrap" id="rh-wrap"></div>
      </div>
    `;

    async function loadReceipts() {
      const q = state.receiptQ ? `?q=${encodeURIComponent(state.receiptQ)}` : "";
      const list = await API.get(`/api/payments${q}`);
      container.querySelector("#rh-wrap").innerHTML = `
        <table class="data-table">
          <thead><tr><th>Receipt No.</th><th>Date &amp; Time</th><th>Student</th><th>Class</th><th>Fee Type</th><th class="num">Amount</th><th class="num">Discount</th><th>Mode</th><th>Collected By</th><th class="center">Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${list.map((p) => `
              <tr>
                <td><span class="code-chip">${esc(p.receipt_no)}</span></td>
                <td class="no-wrap">${esc(fmtDate(p.payment_date))} ${esc((p.payment_time || "").slice(0, 5))}</td>
                <td><strong>${esc(p.student_name)}</strong> <span class="form-hint">(${esc(p.student_code)})</span></td>
                <td class="no-wrap">${esc(p.class_name)}</td>
                <td>${esc(p.fee_type)}</td>
                <td class="num"><strong>${esc(fmtINR(p.amount_paid))}</strong></td>
                <td class="num text-amber">${esc(fmtINR(p.discount_amount))}</td>
                <td>${esc(p.payment_mode)}</td>
                <td>${esc(p.collected_by_name)}</td>
                <td class="center">${statusBadge(p.status)}</td>
                <td class="no-wrap">
                  <button class="btn btn-sm btn-soft-primary btn-rh-print" data-no="${esc(p.receipt_no)}">${icons.printer} Print</button>
                  <a class="btn btn-sm btn-outline" href="/api/payments/receipt/${encodeURIComponent(p.receipt_no)}/pdf?download=1" target="_blank">PDF</a>
                </td>
              </tr>
            `).join("") || `<tr><td colspan="11" class="center text-muted" style="padding:26px;">No receipts found.</td></tr>`}
          </tbody>
        </table>
      `;
      container.querySelectorAll(".btn-rh-print").forEach((b) => { b.onclick = () => openReceiptPreviewModal(b.dataset.no); });
    }

    container.querySelector("#rh-q").oninput = (e) => { state.receiptQ = e.target.value.trim(); loadReceipts(); };
    await loadReceipts();
  }

  return { getTabs, render };
})();
