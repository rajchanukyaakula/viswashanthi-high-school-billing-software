/* =========================================================================
   Admin Dashboard — Principal / Owner (Full System Control)
   Includes 3-Term Breakdown, % Bracket Analytics, Active Term Switcher,
   Concession & Hall Ticket Approvals, Fee Setup, Bus Routes, Recovery.
   ========================================================================= */

window.AdminModule = (function () {
  const { esc, fmtINR, fmtDate, fmtDateTime, todayISO, statusBadge, syncMiniBadge, toast, showModal, confirmDialog, icons } = window.Utils;

  const TABS = [
    { id: "overview", label: "Overview", icon: icons.home },
    { id: "approvals", label: "Approvals", icon: icons.receipt },
    { id: "students", label: "Paid / Unpaid List", icon: icons.users },
    { id: "fees", label: "Tuition Fees (3 Terms)", icon: icons.money },
    { id: "routes", label: "Bus Routes", icon: icons.bus },
    { id: "recovery", label: "Receipt Recovery", icon: icons.history },
    { id: "daily", label: "Daily Summary", icon: icons.calendar },
    { id: "settings", label: "Settings & Audit", icon: icons.settings },
  ];

  let state = {
    tab: "overview",
    classes: [],
    routes: [],
    dailyDate: todayISO(),
    dailyAcc: "",
    reportFilter: "all",
    reportBracket: "",
    reportClass: "",
    reportRoute: "",
    reportQuery: "",
    recoveryQuery: "",
    recoveryData: null,
    pendingApprovals: 0,
  };

  function getTabs() {
    return TABS;
  }

  function pctBadgeClass(p) {
    if (p < 25) return "red";
    if (p < 50) return "amber";
    if (p < 75) return "blue";
    return "green";
  }

  function updateApprovalsTabBadge(count) {
    state.pendingApprovals = count;
    const btn = document.querySelector('#subnav-tabs .nav-tab[data-tab="approvals"]');
    if (!btn) return;
    const existing = btn.querySelector(".nav-count-badge");
    if (existing) existing.remove();
    if (count > 0) {
      const sp = document.createElement("span");
      sp.className = "nav-count-badge";
      sp.textContent = String(count);
      btn.appendChild(sp);
    }
  }

  async function render(container, tabId) {
    if (tabId) state.tab = tabId;
    container.innerHTML = `<div class="empty-state"><p>Loading...</p></div>`;
    try {
      const [classes, routes] = await Promise.all([
        API.get("/api/classes"),
        API.get("/api/routes"),
      ]);
      state.classes = classes;
      state.routes = routes;

      switch (state.tab) {
        case "overview": return await renderOverview(container);
        case "approvals": return await renderApprovals(container);
        case "students": return await renderStudentsReport(container);
        case "fees": return await renderFeeSetup(container);
        case "routes": return await renderRoutesSetup(container);
        case "recovery": return await renderRecovery(container);
        case "daily": return await renderDailySummary(container);
        case "settings": return await renderSettingsAudit(container);
        default: return await renderOverview(container);
      }
    } catch (err) {
      container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  // -----------------------------------------------------------------------
  // OVERVIEW (with 3-Term Breakdown, Active Term Switcher & % Brackets)
  // -----------------------------------------------------------------------
  async function renderOverview(container) {
    const ov = await API.get("/api/admin/overview");
    const pct = ov.gross_total_due > 0 ? Math.min(100, Math.round(((ov.total_collected + ov.total_discount) / ov.gross_total_due) * 100)) : 0;
    const totalPendingApprovals = (ov.pending_concessions || 0) + (ov.pending_hall_tickets || 0);
    updateApprovalsTabBadge(totalPendingApprovals);

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Principal / Admin Financial Overview</h2>
            <p>${esc(App.getSettings().school_name)} &bull; Academic Year <strong>${esc(ov.academic_year)}</strong> &bull; ${ov.total_active_students} Active Students</p>
          </div>
        </div>
        <div class="dash-actions">
          <div class="active-term-switcher" title="Select which term is currently active for exams & billing">
            <span style="font-size:11.5px;font-weight:700;color:var(--text-muted);padding:0 6px;">Active Term:</span>
            ${[1, 2, 3].map((t) => `<button type="button" class="active-term-btn ${ov.active_term === t ? "active" : ""}" data-term="${t}">Term ${t}</button>`).join("")}
          </div>
          <button class="btn btn-outline" id="btn-ov-refresh">Refresh</button>
          <button class="btn btn-success" id="btn-ov-backup">${icons.download} Excel Backup</button>
        </div>
      </div>

      ${totalPendingApprovals > 0 ? `
        <div class="alert alert-warning" style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
          <div>
            <strong>Pending Principal Approvals:</strong>
            ${ov.pending_concessions || 0} Concession Request(s) &bull;
            ${ov.pending_hall_tickets || 0} Hall Ticket Exception Request(s) waiting for your review.
          </div>
          <button class="btn btn-sm btn-warning" id="btn-ov-approvals">Review &amp; Approve Now</button>
        </div>
      ` : ""}

      <div class="kpi-grid">
        <div class="kpi-card navy">
          <div class="kpi-label">Total Annual Fees (Combined)</div>
          <div class="kpi-value">${esc(fmtINR(ov.gross_total_due))}</div>
          <div class="kpi-sub">Tuition: ${esc(fmtINR(ov.total_tuition_due))} &bull; Bus: ${esc(fmtINR(ov.total_transport_due))}</div>
        </div>
        <div class="kpi-card green">
          <div class="kpi-label">Total Collected This Year</div>
          <div class="kpi-value" style="color:var(--green-text);">${esc(fmtINR(ov.total_collected))}</div>
          <div class="kpi-sub">Tuition: ${esc(fmtINR(ov.tuition_collected))} &bull; Bus: ${esc(fmtINR(ov.transport_collected))}</div>
        </div>
        <div class="kpi-card red">
          <div class="kpi-label">Total Pending / Remaining</div>
          <div class="kpi-value" style="color:var(--red-text);">${esc(fmtINR(ov.total_pending))}</div>
          <div class="kpi-sub">Total Discounts Given: ${esc(fmtINR(ov.total_discount))}</div>
        </div>
        <div class="kpi-card amber">
          <div class="kpi-label">Overall Settlement</div>
          <div class="kpi-value">${pct}% Settled</div>
          <div class="kpi-sub">${ov.paid_count} Full Paid &bull; ${ov.partial_count} Partial &bull; ${ov.pending_count} Zero Paid</div>
        </div>
      </div>

      <h3 style="margin:6px 0 10px;font-size:15.5px;color:var(--navy);">Term-Wise Tuition Breakdown (1st, 2nd &amp; 3rd Term)</h3>
      <div class="term-grid">
        ${(ov.term_summary || []).map((t) => `
          <div class="term-card t${t.term} ${ov.active_term === t.term ? "active-term" : ""}">
            <div class="term-card-head">
              <h4>${esc(t.label)} ${ov.active_term === t.term ? `<span class="badge badge-blue">Active</span>` : ""}</h4>
              <span class="pct-pill-mini ${pctBadgeClass(t.settled_pct)}">${t.settled_pct}% Settled</span>
            </div>
            <div class="term-row"><span class="k">Expected to Collect</span><span class="v">${esc(fmtINR(t.expected))}</span></div>
            <div class="term-row"><span class="k">Collected (${t.collected_pct}%)</span><span class="v text-green">${esc(fmtINR(t.collected))}</span></div>
            <div class="term-row"><span class="k">Discount Given</span><span class="v text-amber">${esc(fmtINR(t.discount))}</span></div>
            <div class="term-row"><span class="k">Remaining / Pending</span><span class="v ${t.remaining > 0 ? "text-red" : "text-green"}">${esc(fmtINR(t.remaining))}</span></div>
            <div class="progress-track mt-2"><div class="progress-fill" style="width:${t.settled_pct}%"></div></div>
          </div>
        `).join("")}
      </div>

      <h3 style="margin:6px 0 10px;font-size:15.5px;color:var(--navy);">Students by Fee Paid Percentage Bracket (Click to View List)</h3>
      <div class="bracket-grid">
        <button type="button" class="bracket-card b-red btn-jump-bracket" data-b="below_25">
          <div class="bc-label">Below 25% Paid</div>
          <div class="bc-val">${ov.brackets.below_25}</div>
          <div class="bc-sub">0% – 24.9% of total fee</div>
        </button>
        <button type="button" class="bracket-card b-amber btn-jump-bracket" data-b="25_50">
          <div class="bc-label">25% – 50% Paid</div>
          <div class="bc-val">${ov.brackets["25_50"]}</div>
          <div class="bc-sub">25% – 49.9% of total fee</div>
        </button>
        <button type="button" class="bracket-card b-blue btn-jump-bracket" data-b="50_75">
          <div class="bc-label">50% – 75% Paid</div>
          <div class="bc-val">${ov.brackets["50_75"]}</div>
          <div class="bc-sub">50% – 74.9% of total fee</div>
        </button>
        <button type="button" class="bracket-card b-green btn-jump-bracket" data-b="75_100">
          <div class="bc-label">75% – 100% Paid</div>
          <div class="bc-val">${ov.brackets["75_100"]}</div>
          <div class="bc-sub">Includes ${ov.brackets.full_paid} fully paid (100%)</div>
        </button>
      </div>

      <div class="promotion-banner">
        <div>
          <h3>Annual Class Upgrade (Promote All Students)</h3>
          <p>Current Year: <strong>${esc(ov.academic_year)}</strong> &rarr; Next Year: <strong>${esc(ov.next_suggested_year)}</strong>. Promotes Nursery &rarr; LKG &rarr; UKG &rarr; 1st &rarr; ... &rarr; 10th, marks 10th Class as Graduated, preserves payment history &amp; recalculates tuition fees.</p>
        </div>
        <button class="btn btn-warning btn-lg" id="btn-promote-all">${icons.arrowUp} Upgrade / Promote All Students</button>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h3>${icons.calendar} Today's Collection (${esc(fmtDate(ov.today_date))})</h3>
            <button class="btn btn-sm btn-soft-primary" id="btn-go-daily">Full Daily Report</button>
          </div>
          <div class="card-body">
            <div class="fee-summary-strip">
              <div class="fee-box paid">
                <div class="lbl">Combined Today</div>
                <div class="val">${esc(fmtINR(ov.today_total))}</div>
                <div class="form-hint">${ov.today_count} receipts</div>
              </div>
              ${ov.today_by_accountant.map((a) => `
                <div class="fee-box">
                  <div class="lbl">${esc(a.display_name)}</div>
                  <div class="val">${esc(fmtINR(a.today_total))}</div>
                  <div class="form-hint">${a.today_count} receipts (${esc(a.username)})</div>
                </div>
              `).join("")}
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3>${icons.history} Recent Promotions &amp; Backup</h3>
          </div>
          <div class="card-body">
            <div class="alert alert-success">
              <strong>Automatic Excel Crash Protection Active</strong><br/>
              Last updated: <strong>${esc(fmtDateTime(ov.last_backup_at))}</strong>
            </div>
            <div class="flex-gap mb-2">
              <span class="badge badge-green">Active: ${ov.total_active_students}</span>
              <span class="badge badge-blue">Graduated: ${ov.graduated_count}</span>
              <span class="badge badge-red">Dropout: ${ov.dropout_count || 0}</span>
              <span class="badge badge-amber">Long Absent: ${ov.long_absent_count || 0}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3>Class-Wise Fee Collection Summary (Nursery to 10th Class)</h3>
          <button class="btn btn-sm btn-outline" id="btn-go-fees">Edit 3-Term Fees</button>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Class</th><th class="num">Term 1</th><th class="num">Term 2</th><th class="num">Term 3</th>
                <th class="num">Annual Tuition</th><th class="center">Students</th>
                <th class="num">Total Due</th><th class="num">Collected</th><th class="num">Pending</th>
              </tr>
            </thead>
            <tbody>
              ${ov.class_summary.map((c) => `
                <tr>
                  <td><strong>${esc(c.class_name)}</strong></td>
                  <td class="num">${esc(fmtINR(c.term1_fee))}</td>
                  <td class="num">${esc(fmtINR(c.term2_fee))}</td>
                  <td class="num">${esc(fmtINR(c.term3_fee))}</td>
                  <td class="num"><strong>${esc(fmtINR(c.tuition_fee))}</strong></td>
                  <td class="center">${c.students}</td>
                  <td class="num">${esc(fmtINR(c.total_due))}</td>
                  <td class="num text-green">${esc(fmtINR(c.collected))}</td>
                  <td class="num ${c.pending > 0 ? "text-red" : "text-green"}">${esc(fmtINR(c.pending))}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll(".active-term-btn").forEach((b) => {
      b.onclick = async () => {
        const term = Number(b.dataset.term);
        try {
          await API.put("/api/admin/active-term", { active_term: term });
          toast(`Active exam/billing term switched to Term ${term}!`, "success");
          renderOverview(container);
        } catch (err) {
          toast(err.message, "error");
        }
      };
    });

    container.querySelectorAll(".btn-jump-bracket").forEach((b) => {
      b.onclick = () => {
        state.reportBracket = b.dataset.b;
        state.reportFilter = "all";
        App.switchTab("students");
      };
    });

    const appBtn = container.querySelector("#btn-ov-approvals");
    if (appBtn) appBtn.onclick = () => App.switchTab("approvals");
    container.querySelector("#btn-ov-refresh").onclick = () => renderOverview(container);
    container.querySelector("#btn-ov-backup").onclick = () => App.downloadExcelBackup();
    container.querySelector("#btn-go-daily").onclick = () => App.switchTab("daily");
    container.querySelector("#btn-go-fees").onclick = () => App.switchTab("fees");
    container.querySelector("#btn-promote-all").onclick = () => openPromoteModal(ov);
  }

  // -----------------------------------------------------------------------
  // APPROVALS TAB (Concessions + Hall Ticket Exception Requests)
  // -----------------------------------------------------------------------
  async function renderApprovals(container) {
    const [concessions, htReqs] = await Promise.all([
      API.get("/api/concessions"),
      API.get("/api/hall-tickets/requests"),
    ]);
    const pConc = concessions.filter((c) => c.status === "Pending").length;
    const pHt = htReqs.filter((h) => h.status === "Pending").length;
    updateApprovalsTabBadge(pConc + pHt);

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Principal Approvals Center</h2>
            <p>Review free-education / transport concession requests and hall ticket exception requests submitted by the Editor.</p>
          </div>
        </div>
        <div class="dash-actions">
          <span class="badge badge-amber">Concessions Pending: ${pConc}</span>
          <span class="badge badge-red">Hall Tickets Pending: ${pHt}</span>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>${icons.money} Free Education / Transport Concession Requests (${concessions.length})</h3></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Student</th><th>Class</th><th>Requested Free</th>
                <th style="min-width:240px;">Editor's Reason / Reference Note</th>
                <th>Requested By</th><th class="center">Status</th><th>Principal Action</th>
              </tr>
            </thead>
            <tbody>
              ${concessions.map((c) => {
                const reqTags = [];
                if (c.request_tuition) reqTags.push(`<span class="badge badge-blue">Free Tuition</span>`);
                if (c.request_transport) reqTags.push(`<span class="badge badge-amber">Free Bus</span>`);
                return `
                  <tr>
                    <td><span class="code-chip">${esc(c.unique_code)}</span> <strong>${esc(c.student_name)}</strong><div class="form-hint">${esc(c.parent_name)} &bull; ${esc(c.phone)}</div></td>
                    <td class="no-wrap">${esc(c.class_name)}</td>
                    <td><div class="flex-gap">${reqTags.join("")}</div></td>
                    <td><strong>${esc(c.reason)}</strong>${c.admin_note ? `<div class="form-hint">Principal note: ${esc(c.admin_note)}</div>` : ""}</td>
                    <td>${esc(c.requested_by)}<div class="form-hint">${esc(fmtDateTime(c.requested_at))}</div></td>
                    <td class="center">${statusBadge(c.status)}</td>
                    <td class="no-wrap">
                      ${c.status === "Pending" ? `
                        <button class="btn btn-sm btn-success btn-decide-conc" data-id="${c.id}" data-action="approve" data-name="${esc(c.student_name)}">Approve</button>
                        <button class="btn btn-sm btn-soft-danger btn-decide-conc" data-id="${c.id}" data-action="reject" data-name="${esc(c.student_name)}">Reject</button>
                      ` : `<span class="form-hint">${esc(c.decided_by || "")}</span>`}
                    </td>
                  </tr>
                `;
              }).join("") || `<tr><td colspan="7" class="center text-muted" style="padding:24px;">No concession requests yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>${icons.receipt} Hall Ticket Exception Requests (&lt;75% Term Fee) (${htReqs.length})</h3></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Student</th><th>Class</th><th>Exam &amp; Term</th>
                <th class="center">Term Paid %</th><th class="num">Term Pending</th>
                <th style="min-width:240px;">Parent Request / Payment Promise Note</th>
                <th class="center">Status</th><th>Principal Action</th>
              </tr>
            </thead>
            <tbody>
              ${htReqs.map((h) => `
                <tr>
                  <td><span class="code-chip">${esc(h.unique_code)}</span> <strong>${esc(h.student_name)}</strong><div class="form-hint">${esc(h.parent_name)} &bull; ${esc(h.phone)}</div></td>
                  <td class="no-wrap">${esc(h.class_name)}</td>
                  <td><strong>${esc(h.exam_name)}</strong><div class="form-hint">Term ${h.term}</div></td>
                  <td class="center"><span class="pct-pill-mini ${pctBadgeClass(h.term_paid_pct)}">${h.term_paid_pct}%</span></td>
                  <td class="num text-red">${esc(fmtINR(h.term_pending_amount))}</td>
                  <td><strong>${esc(h.reason)}</strong>${h.admin_note ? `<div class="form-hint">Principal note: ${esc(h.admin_note)}</div>` : ""}</td>
                  <td class="center">${statusBadge(h.status)}</td>
                  <td class="no-wrap">
                    ${h.status === "Pending" ? `
                      <button class="btn btn-sm btn-success btn-decide-ht" data-id="${h.id}" data-action="approve" data-name="${esc(h.student_name)}">Allow Hall Ticket</button>
                      <button class="btn btn-sm btn-soft-danger btn-decide-ht" data-id="${h.id}" data-action="reject" data-name="${esc(h.student_name)}">Reject</button>
                    ` : `<span class="form-hint">${esc(h.decided_by || "")}</span>`}
                  </td>
                </tr>
              `).join("") || `<tr><td colspan="8" class="center text-muted" style="padding:24px;">No hall ticket exception requests yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll(".btn-decide-conc").forEach((btn) => {
      btn.onclick = () => {
        const approve = btn.dataset.action === "approve";
        showModal({
          title: `${approve ? "Approve" : "Reject"} Concession — ${btn.dataset.name}`,
          bodyHtml: `
            <p>${approve ? "Approving immediately applies the free concession (sets fee to ₹0 for selected items) and updates Excel backup." : "Rejecting leaves full fees payable."}</p>
            <div class="form-group"><label>Principal Remark (Optional)</label><input id="dec-note" class="form-control" placeholder="e.g. Verified RTE letter / Approved by Principal" /></div>
          `,
          footerHtml: `
            <button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button>
            <button class="btn ${approve ? "btn-success" : "btn-danger"}" id="dec-ok">${approve ? "Confirm Approve" : "Confirm Reject"}</button>
          `,
          onOpen: (root, close) => {
            root.querySelector("#dec-ok").onclick = async () => {
              await API.post(`/api/concessions/${btn.dataset.id}/decide`, {
                action: btn.dataset.action,
                admin_note: root.querySelector("#dec-note").value.trim(),
              });
              toast(`Concession ${approve ? "approved and applied" : "rejected"}!`, "success");
              close();
              App.refreshBackupChip();
              renderApprovals(container);
            };
          },
        });
      };
    });

    container.querySelectorAll(".btn-decide-ht").forEach((btn) => {
      btn.onclick = () => {
        const approve = btn.dataset.action === "approve";
        showModal({
          title: `${approve ? "Allow" : "Reject"} Hall Ticket — ${btn.dataset.name}`,
          bodyHtml: `
            <p>${approve ? "The Editor will immediately be able to print this student's Hall Ticket." : "This student's Hall Ticket will remain blocked until fees reach 75%."}</p>
            <div class="form-group"><label>Principal Remark (Optional)</label><input id="dec-ht-note" class="form-control" placeholder="e.g. Pay remaining within 10 days" /></div>
          `,
          footerHtml: `
            <button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button>
            <button class="btn ${approve ? "btn-success" : "btn-danger"}" id="dec-ht-ok">${approve ? "Approve Hall Ticket" : "Reject Request"}</button>
          `,
          onOpen: (root, close) => {
            root.querySelector("#dec-ht-ok").onclick = async () => {
              await API.post(`/api/hall-tickets/requests/${btn.dataset.id}/decide`, {
                action: btn.dataset.action,
                admin_note: root.querySelector("#dec-ht-note").value.trim(),
              });
              toast(`Hall ticket request ${approve ? "approved" : "rejected"}!`, "success");
              close();
              renderApprovals(container);
            };
          },
        });
      };
    });
  }

  function openPromoteModal(ov) {
    showModal({
      title: "Confirm Annual Class Upgrade (Promote All Students)",
      bodyHtml: `
        <div class="alert alert-warning">
          <strong>Warning:</strong> This promotes ALL <strong>${ov.total_active_students}</strong> active students to the next class and marks <strong>10th Class</strong> students as <strong>Graduated / Passed Out</strong>.
        </div>
        <div class="form-group mt-3"><label>New Academic Year <span class="req">*</span></label><input type="text" class="form-control" id="promo-new-year" value="${esc(ov.next_suggested_year)}" /></div>
        <div class="form-group mt-3"><label>Type <strong>PROMOTE</strong> to confirm <span class="req">*</span></label><input type="text" class="form-control" id="promo-confirm-text" placeholder="PROMOTE" autocomplete="off" /></div>
      `,
      footerHtml: `<button class="btn btn-outline" id="promo-cancel">Cancel</button><button class="btn btn-danger" id="promo-submit">Yes, Promote All Students</button>`,
      onOpen: (root, close) => {
        root.querySelector("#promo-cancel").onclick = close;
        root.querySelector("#promo-submit").onclick = async () => {
          if (root.querySelector("#promo-confirm-text").value.trim().toUpperCase() !== "PROMOTE") {
            toast("Please type PROMOTE in the confirmation box.", "warning");
            return;
          }
          const newYear = root.querySelector("#promo-new-year").value.trim();
          const res = await API.post("/api/admin/promote", { confirm: true, new_academic_year: newYear });
          App.updateAcademicYear(res.to_year);
          toast(`Promoted ${res.promoted_count} students; ${res.graduated_count} graduated!`, "success", 5000);
          close();
          renderOverview(document.getElementById("tab-content"));
        };
      },
    });
  }

  // -----------------------------------------------------------------------
  // PAID / UNPAID STUDENT REPORT (with 4 Percentage Brackets + Term %!)
  // -----------------------------------------------------------------------
  async function renderStudentsReport(container) {
    const allActive = await API.get("/api/students?status=Active");
    const counts = {
      below_25: allActive.filter((s) => s.paid_bracket === "below_25").length,
      "25_50": allActive.filter((s) => s.paid_bracket === "25_50").length,
      "50_75": allActive.filter((s) => s.paid_bracket === "50_75").length,
      "75_100": allActive.filter((s) => s.paid_bracket === "75_100").length,
      full: allActive.filter((s) => s.fee_status === "Paid").length,
    };

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Paid &amp; Unpaid Students Report (% Brackets)</h2>
            <p>Click any percentage bracket card to filter students immediately</p>
          </div>
        </div>
        <div class="dash-actions">
          <button class="btn btn-outline" id="btn-rep-print">${icons.printer} Print Follow-Up Call Sheet</button>
          <button class="btn btn-success" id="btn-rep-excel">${icons.download} Export Excel</button>
        </div>
      </div>

      <div class="bracket-grid">
        <button type="button" class="bracket-card b-red rep-b-card ${state.reportBracket === "below_25" ? "active" : ""}" data-b="below_25">
          <div class="bc-label">Below 25% Paid</div>
          <div class="bc-val">${counts.below_25}</div>
          <div class="bc-sub">Click to filter</div>
        </button>
        <button type="button" class="bracket-card b-amber rep-b-card ${state.reportBracket === "25_50" ? "active" : ""}" data-b="25_50">
          <div class="bc-label">25% – 50% Paid</div>
          <div class="bc-val">${counts["25_50"]}</div>
          <div class="bc-sub">Click to filter</div>
        </button>
        <button type="button" class="bracket-card b-blue rep-b-card ${state.reportBracket === "50_75" ? "active" : ""}" data-b="50_75">
          <div class="bc-label">50% – 75% Paid</div>
          <div class="bc-val">${counts["50_75"]}</div>
          <div class="bc-sub">Click to filter</div>
        </button>
        <button type="button" class="bracket-card b-green rep-b-card ${state.reportBracket === "75_100" ? "active" : ""}" data-b="75_100">
          <div class="bc-label">75% – 100% Paid</div>
          <div class="bc-val">${counts["75_100"]}</div>
          <div class="bc-sub">${counts.full} fully paid (100%)</div>
        </button>
      </div>

      <div class="card">
        <div class="card-header">
          <div class="filter-bar" style="width:100%;">
            <select id="rep-bracket" class="form-control">
              <option value="">All % Brackets</option>
              <option value="below_25">Below 25% Paid</option>
              <option value="25_50">25% – 50% Paid</option>
              <option value="50_75">50% – 75% Paid</option>
              <option value="75_100">75% – 100% Paid</option>
            </select>
            <select id="rep-status" class="form-control">
              <option value="all">All Statuses</option>
              <option value="Paid">Fully Paid Only</option>
              <option value="unpaid_all">All Unpaid (Partial + Zero)</option>
              <option value="Partial">Partial Paid Only</option>
              <option value="Pending">Zero Paid Only</option>
            </select>
            <select id="rep-class" class="form-control">
              <option value="">All Classes</option>
              ${state.classes.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}
            </select>
            <select id="rep-route" class="form-control">
              <option value="">All Bus Routes</option>
              <option value="none">No Bus</option>
              ${state.routes.map((r) => `<option value="${r.id}">${esc(r.route_name)}</option>`).join("")}
            </select>
            <input type="text" id="rep-q" class="form-control" style="flex:1;min-width:170px;" placeholder="Search code, name, parent, phone..." value="${esc(state.reportQuery)}" />
          </div>
        </div>
        <div class="table-wrap" id="rep-table-wrap"></div>
      </div>
    `;

    container.querySelector("#rep-bracket").value = state.reportBracket;
    container.querySelector("#rep-status").value = state.reportFilter;
    container.querySelector("#rep-class").value = state.reportClass;
    container.querySelector("#rep-route").value = state.reportRoute;

    let currentList = [];

    async function loadTable() {
      const qs = new URLSearchParams({ status: "Active" });
      if (state.reportFilter !== "all") qs.set("fee_status", state.reportFilter);
      if (state.reportBracket) qs.set("bracket", state.reportBracket);
      if (state.reportClass) qs.set("class_id", state.reportClass);
      if (state.reportRoute) qs.set("route_id", state.reportRoute);
      if (state.reportQuery) qs.set("q", state.reportQuery);
      currentList = await API.get(`/api/students?${qs.toString()}`);

      const sumDue = currentList.reduce((a, s) => a + s.gross_total_fee, 0);
      const sumDisc = currentList.reduce((a, s) => a + s.discount_given, 0);
      const sumPaid = currentList.reduce((a, s) => a + s.total_paid, 0);
      const sumRem = currentList.reduce((a, s) => a + s.remaining_balance, 0);

      container.querySelector("#rep-table-wrap").innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Code</th><th>Student Name</th><th>Class</th><th>Parent &amp; Phone</th>
              <th class="num">Total Year Fee</th><th class="num">Paid</th><th class="num">Discount</th>
              <th class="num">Remaining</th><th style="min-width:110px;">Paid %</th>
              <th style="min-width:195px;">Term-Wise Paid / Fee</th><th class="center">Status</th>
            </tr>
          </thead>
          <tbody>
            ${currentList.map((s) => `
              <tr>
                <td><span class="code-chip">${esc(s.unique_code)}</span></td>
                <td>
                  <strong>${esc(s.student_name)}</strong>
                  ${s.concession_tuition ? `<div class="form-hint" style="color:var(--primary);font-weight:700;">Free Tuition</div>` : ""}
                  ${s.concession_transport ? `<div class="form-hint" style="color:var(--amber-text);font-weight:700;">Free Bus</div>` : ""}
                </td>
                <td class="no-wrap">${esc(s.class_name)}</td>
                <td>${esc(s.parent_name)}<div class="form-hint">${esc(s.phone)}</div></td>
                <td class="num"><strong>${esc(fmtINR(s.gross_total_fee))}</strong>${s.transport_fee_annual > 0 ? `<div class="form-hint">Tuit ${esc(fmtINR(s.tuition_fee_annual))} + Bus ${esc(fmtINR(s.transport_fee_annual))}</div>` : ""}</td>
                <td class="num text-green">${esc(fmtINR(s.total_paid))}</td>
                <td class="num text-amber">${esc(fmtINR(s.discount_given))}</td>
                <td class="num ${s.remaining_balance > 0 ? "text-red" : "text-green"}">${esc(fmtINR(s.remaining_balance))}</td>
                <td>
                  <div style="display:flex;align-items:center;justify-content:space-between;font-size:11.5px;font-weight:800;margin-bottom:3px;">
                    <span class="pct-pill-mini ${pctBadgeClass(s.paid_pct)}">${s.paid_pct}%</span>
                  </div>
                  <div class="progress-track"><div class="progress-fill" style="width:${s.paid_pct}%"></div></div>
                </td>
                <td style="font-size:11.5px;line-height:1.45;white-space:nowrap;">
                  <div><span class="pct-pill-mini ${pctBadgeClass(s.term1_pct)}">T1</span> <strong>${esc(fmtINR(s.term1_paid + s.term1_discount))}</strong> / ${esc(fmtINR(s.term1_due))} <span class="form-hint">(${s.term1_pct}%)</span></div>
                  <div style="margin-top:2px;"><span class="pct-pill-mini ${pctBadgeClass(s.term2_pct)}">T2</span> <strong>${esc(fmtINR(s.term2_paid + s.term2_discount))}</strong> / ${esc(fmtINR(s.term2_due))} <span class="form-hint">(${s.term2_pct}%)</span></div>
                  <div style="margin-top:2px;"><span class="pct-pill-mini ${pctBadgeClass(s.term3_pct)}">T3</span> <strong>${esc(fmtINR(s.term3_paid + s.term3_discount))}</strong> / ${esc(fmtINR(s.term3_due))} <span class="form-hint">(${s.term3_pct}%)</span></div>
                </td>
                <td class="center">${statusBadge(s.fee_status)}</td>
              </tr>
            `).join("") || `<tr><td colspan="11" class="center text-muted" style="padding:28px;">No students match the selected filters.</td></tr>`}
          </tbody>
          <tfoot>
            <tr>
              <td colspan="4">Total (${currentList.length} students)</td>
              <td class="num">${esc(fmtINR(sumDue))}</td>
              <td class="num text-green">${esc(fmtINR(sumPaid))}</td>
              <td class="num text-amber">${esc(fmtINR(sumDisc))}</td>
              <td class="num text-red">${esc(fmtINR(sumRem))}</td>
              <td colspan="3"></td>
            </tr>
          </tfoot>
        </table>
      `;
    }

    container.querySelectorAll(".rep-b-card").forEach((card) => {
      card.onclick = () => {
        const b = card.dataset.b;
        state.reportBracket = state.reportBracket === b ? "" : b;
        container.querySelector("#rep-bracket").value = state.reportBracket;
        container.querySelectorAll(".rep-b-card").forEach((c) => c.classList.toggle("active", c.dataset.b === state.reportBracket));
        loadTable();
      };
    });

    container.querySelector("#rep-bracket").onchange = (e) => {
      state.reportBracket = e.target.value;
      container.querySelectorAll(".rep-b-card").forEach((c) => c.classList.toggle("active", c.dataset.b === state.reportBracket));
      loadTable();
    };
    container.querySelector("#rep-status").onchange = (e) => { state.reportFilter = e.target.value; loadTable(); };
    container.querySelector("#rep-class").onchange = (e) => { state.reportClass = e.target.value; loadTable(); };
    container.querySelector("#rep-route").onchange = (e) => { state.reportRoute = e.target.value; loadTable(); };
    container.querySelector("#rep-q").oninput = (e) => { state.reportQuery = e.target.value.trim(); loadTable(); };
    container.querySelector("#btn-rep-excel").onclick = () => App.downloadExcelBackup();
    container.querySelector("#btn-rep-print").onclick = () => {
      const pending = currentList.filter((s) => s.remaining_balance > 0.009);
      PrintTemplates.printCallFollowUpSheet(pending, App.getSettings(), "Admin Pending Fee Report");
    };

    await loadTable();
  }

  // -----------------------------------------------------------------------
  // 3-TERM TUITION FEE SETUP
  // -----------------------------------------------------------------------
  async function renderFeeSetup(container) {
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>3-Term Tuition Fee Setup (Nursery to 10th Class)</h2>
            <p>Set Term 1, Term 2 &amp; Term 3 fees. Payments automatically complete Term 1 first, then Term 2, then Term 3!</p>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Order</th>
                <th>Class</th>
                <th class="center">Students</th>
                <th>Term 1 Fee (₹)</th>
                <th>Term 2 Fee (₹)</th>
                <th>Term 3 Fee (₹)</th>
                <th class="num">Annual Total</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              ${state.classes.map((c) => `
                <tr>
                  <td>${c.sort_order}</td>
                  <td><strong>${esc(c.name)}</strong></td>
                  <td class="center"><span class="badge badge-blue">${c.student_count}</span></td>
                  <td><input type="number" min="0" step="100" class="form-control cls-inp" data-id="${c.id}" style="max-width:130px;height:36px;" id="cls-t1-${c.id}" value="${c.term1_fee}" /></td>
                  <td><input type="number" min="0" step="100" class="form-control cls-inp" data-id="${c.id}" style="max-width:130px;height:36px;" id="cls-t2-${c.id}" value="${c.term2_fee}" /></td>
                  <td><input type="number" min="0" step="100" class="form-control cls-inp" data-id="${c.id}" style="max-width:130px;height:36px;" id="cls-t3-${c.id}" value="${c.term3_fee}" /></td>
                  <td class="num"><strong id="cls-tot-${c.id}">${esc(fmtINR(c.tuition_fee))}</strong></td>
                  <td><button class="btn btn-sm btn-primary btn-save-cls" data-id="${c.id}" data-name="${esc(c.name)}">Save Terms</button></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll(".cls-inp").forEach((inp) => {
      inp.oninput = () => {
        const cid = inp.dataset.id;
        const tot = Number(container.querySelector(`#cls-t1-${cid}`).value || 0)
          + Number(container.querySelector(`#cls-t2-${cid}`).value || 0)
          + Number(container.querySelector(`#cls-t3-${cid}`).value || 0);
        container.querySelector(`#cls-tot-${cid}`).textContent = fmtINR(tot);
      };
    });

    container.querySelectorAll(".btn-save-cls").forEach((btn) => {
      btn.onclick = async () => {
        const cid = btn.dataset.id;
        const cname = btn.dataset.name;
        const t1 = Number(container.querySelector(`#cls-t1-${cid}`).value);
        const t2 = Number(container.querySelector(`#cls-t2-${cid}`).value);
        const t3 = Number(container.querySelector(`#cls-t3-${cid}`).value);
        if ([t1, t2, t3].some((v) => isNaN(v) || v < 0)) {
          toast("Term fees must be non-negative numbers.", "warning");
          return;
        }
        btn.disabled = true;
        try {
          const res = await API.put(`/api/classes/${cid}`, { term1_fee: t1, term2_fee: t2, term3_fee: t3 });
          toast(`${cname} saved! Annual Total: ${fmtINR(res.tuition_fee)}`, "success");
          App.refreshBackupChip();
        } catch (err) {
          toast(err.message, "error");
        } finally {
          btn.disabled = false;
        }
      };
    });
  }

  // -----------------------------------------------------------------------
  // BUS ROUTES SETUP
  // -----------------------------------------------------------------------
  async function renderRoutesSetup(container) {
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Transport / Bus Route Fee Setup</h2>
            <p>Add, edit, or delete bus routes using only Route Name and Annual Route Fee.</p>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>Add New Bus Route</h3></div>
        <div class="card-body">
          <form id="form-add-route" class="form-grid" style="align-items:end;">
            <div class="form-group">
              <label>Route Name <span class="req">*</span></label>
              <input type="text" id="new-route-name" class="form-control" placeholder="e.g. Route 5 - Highway Road" required />
            </div>
            <div class="form-group">
              <label>Annual Route Fee (₹) <span class="req">*</span></label>
              <input type="number" id="new-route-fee" class="form-control" min="0" step="100" placeholder="e.g. 8500" required />
            </div>
            <div><button type="submit" class="btn btn-primary btn-lg" style="width:100%;">+ Add Bus Route</button></div>
          </form>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>Active Bus Routes (${state.routes.length})</h3></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Route Name</th><th class="num">Annual Fee</th><th class="center">Students Assigned</th><th>Actions</th></tr></thead>
            <tbody>
              ${state.routes.map((r) => `
                <tr>
                  <td><strong>${esc(r.route_name)}</strong></td>
                  <td class="num"><strong>${esc(fmtINR(r.annual_fee))}</strong></td>
                  <td class="center"><span class="badge badge-blue">${r.student_count}</span></td>
                  <td class="no-wrap">
                    <button class="btn btn-sm btn-outline btn-edit-route" data-id="${r.id}">Edit</button>
                    <button class="btn btn-sm btn-soft-danger btn-del-route" data-id="${r.id}" data-name="${esc(r.route_name)}" data-count="${r.student_count}">Delete</button>
                  </td>
                </tr>
              `).join("") || `<tr><td colspan="4" class="center text-muted" style="padding:24px;">No bus routes added yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelector("#form-add-route").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await API.post("/api/routes", {
          route_name: container.querySelector("#new-route-name").value.trim(),
          annual_fee: Number(container.querySelector("#new-route-fee").value),
        });
        toast("Bus route added!", "success");
        render(container, "routes");
      } catch (err) {
        toast(err.message, "error");
      }
    };

    container.querySelectorAll(".btn-edit-route").forEach((btn) => {
      btn.onclick = () => {
        const route = state.routes.find((r) => String(r.id) === btn.dataset.id);
        showModal({
          title: "Edit Bus Route",
          bodyHtml: `
            <div class="form-group mb-3"><label>Route Name</label><input id="edit-rname" class="form-control" value="${esc(route.route_name)}" /></div>
            <div class="form-group"><label>Annual Route Fee (₹)</label><input id="edit-rfee" type="number" min="0" class="form-control" value="${route.annual_fee}" /></div>
          `,
          footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-primary" id="er-save">Save Changes</button>`,
          onOpen: (root, close) => {
            root.querySelector("#er-save").onclick = async () => {
              await API.put(`/api/routes/${route.id}`, {
                route_name: root.querySelector("#edit-rname").value.trim(),
                annual_fee: Number(root.querySelector("#edit-rfee").value),
              });
              toast("Bus route updated!", "success");
              close();
              render(container, "routes");
            };
          },
        });
      };
    });

    container.querySelectorAll(".btn-del-route").forEach((btn) => {
      btn.onclick = () => {
        confirmDialog({
          title: "Delete Bus Route?",
          messageHtml: `Are you sure you want to delete <strong>${esc(btn.dataset.name)}</strong>?`,
          confirmText: "Delete Route",
          onConfirm: async () => {
            await API.del(`/api/routes/${btn.dataset.id}`);
            toast("Bus route deleted.", "success");
            render(container, "routes");
          },
        });
      };
    });
  }

  // -----------------------------------------------------------------------
  // RECEIPT RECOVERY
  // -----------------------------------------------------------------------
  async function renderRecovery(container) {
    const recent = await API.get("/api/payments?limit=20");
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Receipt Recovery / Mistake Correction</h2>
            <p>Search any Receipt Number to view, correct, or void/cancel. All edits are audit-logged &amp; synced to Excel.</p>
          </div>
        </div>
      </div>
      <div class="card"><div class="card-body">
        <form id="form-lookup-rcpt" class="lookup-bar">
          <input type="text" id="rcpt-search-input" class="lookup-input" placeholder="Enter Receipt No. (e.g. RCT-0001)" value="${esc(state.recoveryQuery)}" />
          <button type="submit" class="btn btn-primary btn-lg">${icons.search} Load Receipt</button>
        </form>
      </div></div>
      <div id="recovery-detail"></div>
      <div class="card">
        <div class="card-header"><h3>Recent Receipts</h3></div>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th>Receipt No.</th><th>Date</th><th>Student</th><th>Class</th><th class="num">Amount</th><th class="num">Discount</th><th>Mode</th><th>Collected By</th><th class="center">Status</th><th></th></tr></thead>
          <tbody>
            ${recent.map((p) => `<tr>
              <td><span class="code-chip">${esc(p.receipt_no)}</span></td>
              <td class="no-wrap">${esc(fmtDate(p.payment_date))}</td>
              <td><strong>${esc(p.student_name)}</strong> (${esc(p.student_code)})</td>
              <td class="no-wrap">${esc(p.class_name)}</td>
              <td class="num"><strong>${esc(fmtINR(p.amount_paid))}</strong></td>
              <td class="num text-amber">${esc(fmtINR(p.discount_amount))}</td>
              <td>${esc(p.payment_mode)}</td>
              <td>${esc(p.collected_by_name)}</td>
              <td class="center">${statusBadge(p.status)}</td>
              <td><button class="btn btn-sm btn-soft-primary btn-pick-rcpt" data-no="${esc(p.receipt_no)}">Open</button></td>
            </tr>`).join("")}
          </tbody>
        </table></div>
      </div>
    `;

    async function loadReceipt(rno) {
      const clean = rno.trim().toUpperCase();
      if (!clean) return;
      state.recoveryQuery = clean;
      const box = container.querySelector("#recovery-detail");
      try {
        const data = await API.get(`/api/payments/receipt/${encodeURIComponent(clean)}`);
        const p = data.payment;
        const l = data.ledger || {};
        box.innerHTML = `
          <div class="card">
            <div class="card-header">
              <h3>Receipt ${esc(p.receipt_no)} &mdash; ${statusBadge(p.status)}</h3>
              <div class="flex-gap">
                <a class="btn btn-sm btn-outline" href="/api/payments/receipt/${encodeURIComponent(p.receipt_no)}/pdf?download=1" target="_blank">${icons.download} PDF</a>
                <button class="btn btn-sm btn-outline" id="btn-rec-print">${icons.printer} Print Dual Copy</button>
                ${p.status !== "Voided" ? `<button class="btn btn-sm btn-danger" id="btn-rec-void">Void / Cancel</button>` : ""}
              </div>
            </div>
            <div class="card-body">
              <form id="form-edit-rcpt">
                <div class="form-grid">
                  <div class="form-group"><label>Fee Type</label><select id="ed-ftype" class="form-control"><option value="Tuition Fee" ${p.fee_type === "Tuition Fee" ? "selected" : ""}>Tuition Fee</option><option value="Transport Fee" ${p.fee_type === "Transport Fee" ? "selected" : ""}>Transport Fee</option><option value="Both" ${p.fee_type === "Both" ? "selected" : ""}>Both</option></select></div>
                  <div class="form-group"><label>Tuition Paid (₹)</label><input id="ed-tpaid" type="number" min="0" step="0.01" class="form-control" value="${p.tuition_paid}" /></div>
                  <div class="form-group"><label>Transport Paid (₹)</label><input id="ed-trpaid" type="number" min="0" step="0.01" class="form-control" value="${p.transport_paid}" /></div>
                  <div class="form-group"><label>Discount (₹)</label><input id="ed-disc" type="number" min="0" step="0.01" class="form-control" value="${p.discount_amount}" /></div>
                  <div class="form-group"><label>Payment Mode</label><select id="ed-mode" class="form-control">${["Cash","UPI","Bank Transfer","Cheque","Card"].map((m) => `<option value="${m}" ${p.payment_mode === m ? "selected" : ""}>${m}</option>`).join("")}</select></div>
                  <div class="form-group"><label>Ref / Cheque No.</label><input id="ed-ref" class="form-control" value="${esc(p.payment_reference)}" /></div>
                  <div class="form-group"><label>Discount Reason</label><input id="ed-dreason" class="form-control" value="${esc(p.discount_reason)}" /></div>
                  <div class="form-group"><label>Correction Reason <span class="req">*</span></label><input id="ed-note" class="form-control" placeholder="Why corrected?" required /></div>
                </div>
                <button type="submit" class="btn btn-primary mt-3">Save Correction &amp; Mark Recovered</button>
              </form>
            </div>
          </div>
        `;
        box.querySelector("#btn-rec-print").onclick = () => PrintTemplates.printDualReceipt(p, l, data.settings);
        const voidBtn = box.querySelector("#btn-rec-void");
        if (voidBtn) {
          voidBtn.onclick = () => {
            showModal({
              title: `Void Receipt ${p.receipt_no}?`,
              bodyHtml: `<div class="form-group"><label>Reason</label><input id="void-reason" class="form-control" placeholder="Duplicate / Cheque bounced" /></div>`,
              footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-danger" id="vd-ok">Void Receipt</button>`,
              onOpen: (root, close) => {
                root.querySelector("#vd-ok").onclick = async () => {
                  await API.post(`/api/payments/receipt/${encodeURIComponent(p.receipt_no)}/void`, { reason: root.querySelector("#void-reason").value.trim() });
                  toast("Receipt voided!", "success");
                  close();
                  loadReceipt(p.receipt_no);
                };
              },
            });
          };
        }
        box.querySelector("#form-edit-rcpt").onsubmit = async (e) => {
          e.preventDefault();
          await API.put(`/api/payments/receipt/${encodeURIComponent(p.receipt_no)}`, {
            fee_type: box.querySelector("#ed-ftype").value,
            tuition_paid: Number(box.querySelector("#ed-tpaid").value),
            transport_paid: Number(box.querySelector("#ed-trpaid").value),
            discount_amount: Number(box.querySelector("#ed-disc").value),
            discount_reason: box.querySelector("#ed-dreason").value.trim(),
            payment_mode: box.querySelector("#ed-mode").value,
            payment_reference: box.querySelector("#ed-ref").value.trim(),
            modify_note: box.querySelector("#ed-note").value.trim(),
          });
          toast("Receipt corrected & recalculated!", "success");
          loadReceipt(p.receipt_no);
        };
      } catch (err) {
        box.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
      }
    }

    container.querySelector("#form-lookup-rcpt").onsubmit = (e) => { e.preventDefault(); loadReceipt(container.querySelector("#rcpt-search-input").value); };
    container.querySelectorAll(".btn-pick-rcpt").forEach((b) => { b.onclick = () => { container.querySelector("#rcpt-search-input").value = b.dataset.no; loadReceipt(b.dataset.no); }; });
    if (state.recoveryQuery) loadReceipt(state.recoveryQuery);
  }

  // -----------------------------------------------------------------------
  // DAILY SUMMARY
  // -----------------------------------------------------------------------
  async function renderDailySummary(container) {
    const report = await API.get(`/api/payments/daily?date=${encodeURIComponent(state.dailyDate)}&accountant=${encodeURIComponent(state.dailyAcc)}`);
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div><h2>Daily Collection Summary</h2><p>${esc(fmtDate(report.date))}</p></div>
        </div>
        <div class="dash-actions">
          <input type="date" id="adm-daily-date" class="form-control" value="${esc(state.dailyDate)}" style="height:38px;" />
          <select id="adm-daily-acc" class="form-control" style="height:38px;">
            <option value="">All Accountants</option>
            <option value="accountant1" ${state.dailyAcc === "accountant1" ? "selected" : ""}>Accountant 1</option>
            <option value="accountant2" ${state.dailyAcc === "accountant2" ? "selected" : ""}>Accountant 2</option>
          </select>
          <button class="btn btn-primary" id="btn-adm-daily-print">${icons.printer} Print Report (A4)</button>
        </div>
      </div>
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Tuition Collected</div><div class="kpi-value">${esc(fmtINR(report.tuition_total))}</div></div>
        <div class="kpi-card navy"><div class="kpi-label">Transport Collected</div><div class="kpi-value">${esc(fmtINR(report.transport_total))}</div></div>
        <div class="kpi-card amber"><div class="kpi-label">Discounts</div><div class="kpi-value">${esc(fmtINR(report.discount_total))}</div></div>
        <div class="kpi-card green"><div class="kpi-label">Grand Total (${report.receipt_count})</div><div class="kpi-value" style="color:var(--green-text);">${esc(fmtINR(report.grand_total))}</div></div>
      </div>
      <div class="card"><div class="table-wrap"><table class="data-table">
        <thead><tr><th>Time</th><th>Receipt No.</th><th>Code</th><th>Student Name</th><th>Class</th><th>Fee Type</th><th class="num">Amount</th><th class="num">Discount</th><th>Mode</th><th>Collected By</th><th class="center">Status</th></tr></thead>
        <tbody>${report.payments.map((p) => `<tr><td>${esc((p.payment_time || "").slice(0, 5))}</td><td><span class="code-chip">${esc(p.receipt_no)}</span>${syncMiniBadge(p.sync_status)}</td><td>${esc(p.student_code)}</td><td><strong>${esc(p.student_name)}</strong></td><td>${esc(p.class_name)}</td><td>${esc(p.fee_type)}</td><td class="num"><strong>${esc(fmtINR(p.amount_paid))}</strong></td><td class="num text-amber">${esc(fmtINR(p.discount_amount))}</td><td>${esc(p.payment_mode)}</td><td>${esc(p.collected_by_name)}</td><td class="center">${statusBadge(p.status)}</td></tr>`).join("") || `<tr><td colspan="11" class="center text-muted" style="padding:24px;">No payments on this date.</td></tr>`}</tbody>
      </table></div></div>
    `;
    container.querySelector("#adm-daily-date").onchange = (e) => { state.dailyDate = e.target.value; renderDailySummary(container); };
    container.querySelector("#adm-daily-acc").onchange = (e) => { state.dailyAcc = e.target.value; renderDailySummary(container); };
    container.querySelector("#btn-adm-daily-print").onclick = () => PrintTemplates.printDailyReport(report, App.getSettings());
  }

  // -----------------------------------------------------------------------
  // SETTINGS & AUDIT
  // -----------------------------------------------------------------------
  async function renderSettingsAudit(container) {
    const [users, logs, storage, syncSt, syncQ] = await Promise.all([
      API.get("/api/admin/users"),
      API.get("/api/admin/audit-logs"),
      API.get("/api/storage/info"),
      API.get("/api/sync/status"),
      API.get("/api/sync/queue"),
    ]);
    const s = App.getSettings();
    container.innerHTML = `
      <div class="dash-header"><div class="dash-header-left"><div><h2>School Settings, Cloud Sync, PDF Folders, Staff Logins &amp; Audit Log</h2></div></div></div>

      <div class="card">
        <div class="card-header">
          <h3>${icons.history} Offline-First Cloud Sync (PostgreSQL / Neon / Supabase)</h3>
          <div class="flex-gap">
            <span class="badge ${syncSt.online ? "badge-green" : "badge-amber"}">${syncSt.online ? "Online" : (syncSt.cloud_configured ? "Offline" : "Local-Only Mode")}</span>
            <span class="badge badge-amber">Pending: ${syncSt.pending_count}</span>
            <span class="badge badge-red">Failed: ${syncSt.failed_count}</span>
            <span class="badge badge-green">Synced: ${syncSt.synced_count}</span>
          </div>
        </div>
        <div class="card-body">
          <div class="form-hint mb-2">
            Every student, payment, concession, remark, and receipt correction is saved to local <strong>SQLite</strong> first (works 100% offline!).
            When connected, queued items push to PostgreSQL every 30s using idempotent UUID upserts. Set <code>DATABASE_URL</code> env var or paste it below:
          </div>
          <form id="form-sync-cfg" class="flex-gap">
            <input id="sync-dsn" type="password" class="form-control" style="flex:1;min-width:260px;" value="${esc(s.cloud_database_url || "")}" placeholder="postgresql://user:pass@host/dbname?sslmode=require" />
            <button type="submit" class="btn btn-primary">Save &amp; Sync Now</button>
            <button type="button" class="btn btn-outline" id="btn-cfg-sync-now">Sync Now</button>
          </form>
          ${syncSt.last_error ? `<div class="alert alert-warning mt-2">Last sync error: <code>${esc(syncSt.last_error)}</code></div>` : ""}
          <div class="form-hint mt-2">Last Synced: <strong>${esc(fmtDateTime(syncSt.last_synced_at))}</strong> &bull; Cloud schema file: <code>cloud_schema.sql</code></div>
          ${syncQ.length ? `
            <div class="table-wrap mt-3">
              <table class="data-table">
                <thead><tr><th>Time</th><th>Table</th><th>Op</th><th>Record UUID</th><th class="center">Status</th><th class="center">Retries</th><th>Error</th></tr></thead>
                <tbody>
                  ${syncQ.slice(0, 12).map((q) => `<tr>
                    <td class="no-wrap">${esc(fmtDateTime(q.created_at))}</td>
                    <td><strong>${esc(q.table_name)}</strong></td>
                    <td>${esc(q.operation)}</td>
                    <td style="font-size:11px;"><code>${esc(String(q.record_id).slice(0, 13))}...</code></td>
                    <td class="center">${statusBadge(q.status)}</td>
                    <td class="center">${q.retry_count}</td>
                    <td style="font-size:11px;">${esc(q.last_error || "—")}</td>
                  </tr>`).join("")}
                </tbody>
              </table>
            </div>
          ` : `<div class="form-hint mt-2">Sync queue is currently empty. New payments/edits appear here automatically.</div>`}
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>${icons.download} Local Computer PDF Storage Folders (Hard Disk)</h3></div>
        <div class="card-body">
          <div class="alert alert-info">
            Configure where the software saves PDFs directly on this computer's hard disk so your app folder stays light:<br/>
            &bull; <strong>Fee Receipts</strong> save by Receipt Number (e.g. <code>RCT-0001.pdf</code>).<br/>
            &bull; <strong>Hall Tickets</strong> save separately by Class &amp; Exam Name (e.g. <code>10th Class - Summative Assessment 1 (SA-1).pdf</code>).
          </div>
          <form id="form-storage-folders">
            <div class="form-grid">
              <div class="form-group">
                <label>Fee Receipts Folder Path</label>
                <div style="display:flex;gap:8px;">
                  <input id="dir-receipts" class="form-control" style="flex:1;" value="${esc(s.receipts_save_dir || "")}" placeholder="e.g. D:\\Viswashanthi\\FeeReceipts  or  ~/Documents/Viswashanthi/FeeReceipts" />
                  <button type="button" class="btn btn-outline btn-test-dir" data-target="dir-receipts">Test</button>
                </div>
                <div class="form-hint">Currently saving to: <code>${esc(storage.receipts_dir)}</code> (${storage.receipts_pdf_count} PDFs)</div>
              </div>
              <div class="form-group">
                <label>Hall Tickets Folder Path</label>
                <div style="display:flex;gap:8px;">
                  <input id="dir-halltickets" class="form-control" style="flex:1;" value="${esc(s.halltickets_save_dir || "")}" placeholder="e.g. D:\\Viswashanthi\\HallTickets  or  ~/Documents/Viswashanthi/HallTickets" />
                  <button type="button" class="btn btn-outline btn-test-dir" data-target="dir-halltickets">Test</button>
                </div>
                <div class="form-hint">Currently saving to: <code>${esc(storage.halltickets_dir)}</code> (${storage.halltickets_pdf_count} PDFs)</div>
              </div>
            </div>
            <div class="mt-3 flex-gap">
              <button type="submit" class="btn btn-primary">Save Local Folder Paths</button>
              <span class="form-hint">Leave blank to use default folders inside the software directory. Folders are created automatically if missing.</span>
            </div>
          </form>
        </div>
      </div>

      <div class="grid-2">
        <div class="card"><div class="card-header"><h3>School Details</h3></div><div class="card-body">
          <form id="form-school-settings">
            <div class="form-group mb-2"><label>School Name</label><input id="set-name" class="form-control" value="${esc(s.school_name || "")}" /></div>
            <div class="form-group mb-2"><label>Subtitle</label><input id="set-sub" class="form-control" value="${esc(s.school_subtitle || "")}" /></div>
            <div class="form-group mb-2"><label>Address</label><input id="set-addr" class="form-control" value="${esc(s.school_address || "")}" /></div>
            <div class="form-group mb-2"><label>Phone</label><input id="set-phone" class="form-control" value="${esc(s.school_phone || "")}" /></div>
            <div class="form-group mb-3"><label>Academic Year</label><input id="set-year" class="form-control" value="${esc(s.academic_year || "")}" /></div>
            <button type="submit" class="btn btn-primary">Save School Details</button>
          </form>
        </div></div>
        <div class="card"><div class="card-header"><h3>4 Staff Login Accounts</h3></div><div class="table-wrap"><table class="data-table">
          <thead><tr><th>Username</th><th>Name</th><th>Role</th><th></th></tr></thead>
          <tbody>${users.map((u) => `<tr><td><span class="code-chip">${esc(u.username)}</span></td><td><strong>${esc(u.display_name)}</strong></td><td>${statusBadge(u.role.toUpperCase())}</td><td><button class="btn btn-sm btn-outline btn-edit-user" data-id="${u.id}" data-uname="${esc(u.username)}" data-dname="${esc(u.display_name)}">Reset PW</button></td></tr>`).join("")}</tbody>
        </table></div></div>
      </div>
      <div class="card"><div class="card-header"><h3>Audit Trail</h3></div><div class="table-wrap"><table class="data-table">
        <thead><tr><th>Time</th><th>Action</th><th>Ref</th><th>By</th><th>Old</th><th>New</th><th>Reason</th></tr></thead>
        <tbody>${logs.map((l) => `<tr><td class="no-wrap">${esc(fmtDateTime(l.performed_at))}</td><td><strong>${esc(l.action)}</strong></td><td>${esc(l.entity_ref || "-")}</td><td>${esc(l.performed_by)}</td><td style="font-size:11px;max-width:200px;word-break:break-word;"><code>${esc(l.old_value || "-")}</code></td><td style="font-size:11px;max-width:200px;word-break:break-word;"><code>${esc(l.new_value || "-")}</code></td><td>${esc(l.reason || "")}</td></tr>`).join("")}</tbody>
      </table></div></div>
    `;
    container.querySelector("#form-sync-cfg").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await API.put("/api/sync/config", { cloud_database_url: container.querySelector("#sync-dsn").value.trim() });
        toast(res.online ? "Connected to cloud PostgreSQL & synced!" : "Saved! Running safely in offline mode until reachable.", res.online ? "success" : "warning", 4500);
        App.refreshSyncBadge();
        renderSettingsAudit(container);
      } catch (err) {
        toast(err.message, "error");
      }
    };
    container.querySelector("#btn-cfg-sync-now").onclick = async () => {
      await App.syncNow(false);
      renderSettingsAudit(container);
    };
    container.querySelectorAll(".btn-test-dir").forEach((btn) => {
      btn.onclick = async () => {
        const val = container.querySelector(`#${btn.dataset.target}`).value.trim();
        if (!val) { toast("Enter a folder path first to test.", "warning"); return; }
        try {
          const res = await API.post("/api/admin/settings/test-folder", { path: val });
          toast(`Folder ready & writable: ${res.resolved_path}`, "success", 4500);
        } catch (err) {
          toast(err.message, "error", 5000);
        }
      };
    });
    container.querySelector("#form-storage-folders").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await API.put("/api/admin/settings", {
          receipts_save_dir: container.querySelector("#dir-receipts").value.trim(),
          halltickets_save_dir: container.querySelector("#dir-halltickets").value.trim(),
        });
        App.setSettings(res.settings);
        toast("Local PDF storage folders saved!", "success");
        renderSettingsAudit(container);
      } catch (err) {
        toast(err.message, "error", 5000);
      }
    };
    container.querySelector("#form-school-settings").onsubmit = async (e) => {
      e.preventDefault();
      const res = await API.put("/api/admin/settings", {
        school_name: container.querySelector("#set-name").value.trim(),
        school_subtitle: container.querySelector("#set-sub").value.trim(),
        school_address: container.querySelector("#set-addr").value.trim(),
        school_phone: container.querySelector("#set-phone").value.trim(),
        academic_year: container.querySelector("#set-year").value.trim(),
      });
      App.setSettings(res.settings);
      toast("Settings saved!", "success");
    };
    container.querySelectorAll(".btn-edit-user").forEach((btn) => {
      btn.onclick = () => {
        showModal({
          title: `Reset Password: ${btn.dataset.uname}`,
          bodyHtml: `<div class="form-group mb-2"><label>Display Name</label><input id="eu-name" class="form-control" value="${esc(btn.dataset.dname)}" /></div><div class="form-group"><label>New Password</label><input id="eu-pw" type="password" class="form-control" /></div>`,
          footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-primary" id="eu-save">Save</button>`,
          onOpen: (root, close) => {
            root.querySelector("#eu-save").onclick = async () => {
              await API.put(`/api/admin/users/${btn.dataset.id}`, { display_name: root.querySelector("#eu-name").value.trim(), password: root.querySelector("#eu-pw").value });
              toast("Account updated!", "success");
              close();
              renderSettingsAudit(container);
            };
          },
        });
      };
    });
  }

  return { getTabs, render };
})();
