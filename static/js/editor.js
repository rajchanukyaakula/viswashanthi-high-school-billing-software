/* =========================================================================
   Editor Dashboard — Students (Aadhar, Admission No., Concession Requests),
   Class-Wise Subjects & Exams, Hall Ticket Generation (75% Term Fee Gate)
   ========================================================================= */

window.EditorModule = (function () {
  const { esc, fmtINR, fmtDate, statusBadge, toast, showModal, confirmDialog, icons } = window.Utils;

  const TABS = [
    { id: "add", label: "Add New Student", icon: icons.userPlus },
    { id: "manage", label: "Manage Students", icon: icons.users },
    { id: "subjects", label: "Subjects & Exams", icon: icons.sheet },
    { id: "halltickets", label: "Hall Tickets", icon: icons.receipt },
  ];

  let state = {
    tab: "add",
    classes: [],
    routes: [],
    statusFilter: "Active",
    classFilter: "",
    query: "",
    subClassId: "",
    selectedExamId: "",
    htClassId: "",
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

  async function render(container, tabId) {
    if (tabId) state.tab = tabId;
    try {
      const [classes, routes] = await Promise.all([
        API.get("/api/classes"),
        API.get("/api/routes"),
      ]);
      state.classes = classes;
      state.routes = routes;
      if (!state.subClassId && classes.length) state.subClassId = String(classes[0].id);

      switch (state.tab) {
        case "manage": return await renderManageStudents(container);
        case "subjects": return await renderSubjectsExams(container);
        case "halltickets": return await renderHallTickets(container);
        default: return await renderAddStudent(container);
      }
    } catch (err) {
      container.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  // -----------------------------------------------------------------------
  // ADD NEW STUDENT (Aadhar + Admission No. + Concession Request Box!)
  // -----------------------------------------------------------------------
  async function renderAddStudent(container) {
    const classOptions = state.classes
      .map((c) => `<option value="${c.id}" data-t1="${c.term1_fee}" data-t2="${c.term2_fee}" data-t3="${c.term3_fee}" data-fee="${c.tuition_fee}">${esc(c.name)} (${esc(fmtINR(c.tuition_fee))}/yr)</option>`)
      .join("");
    const routeOptions = state.routes
      .map((r) => `<option value="${r.id}" data-fee="${r.annual_fee}">${esc(r.route_name)} (${esc(fmtINR(r.annual_fee))}/yr)</option>`)
      .join("");

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Add New Student</h2>
            <p>Enter student details including Admission No., Aadhar No., bus route &amp; optional Free Education concession request.</p>
          </div>
        </div>
        <div class="dash-actions">
          <button class="btn btn-outline" id="btn-ed-list">${icons.users} View All Students</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h3>Student Registration Form</h3></div>
        <div class="card-body">
          <form id="form-add-student">
            <div class="form-grid">
              <div class="form-group">
                <label>Unique Student Code <span class="req">*</span></label>
                <input type="text" id="st-code" class="form-control" placeholder="e.g. VS-115" style="text-transform:uppercase;font-weight:700;" required autocomplete="off" />
                <div id="st-code-hint" class="form-hint">Must be unique for each student.</div>
              </div>
              <div class="form-group">
                <label>Admission Number</label>
                <input type="text" id="st-adm" class="form-control" placeholder="e.g. ADM-2615" />
              </div>
              <div class="form-group">
                <label>Aadhar Number</label>
                <input type="text" id="st-aadhar" class="form-control" placeholder="e.g. 2345 6789 0123" maxlength="16" />
              </div>
              <div class="form-group">
                <label>Student Name <span class="req">*</span></label>
                <input type="text" id="st-name" class="form-control" placeholder="Full Name of Student" required />
              </div>
              <div class="form-group">
                <label>Parent / Guardian Name <span class="req">*</span></label>
                <input type="text" id="st-parent" class="form-control" placeholder="Father / Mother / Guardian" required />
              </div>
              <div class="form-group">
                <label>Class (Nursery to 10th) <span class="req">*</span></label>
                <select id="st-class" class="form-control" required>
                  <option value="">-- Select Class --</option>
                  ${classOptions}
                </select>
              </div>
              <div class="form-group">
                <label>Mobile / Phone Number <span class="req">*</span></label>
                <input type="tel" id="st-phone" class="form-control" placeholder="e.g. 9848012345" required />
              </div>
              <div class="form-group">
                <label>Transport / Bus Route (Optional)</label>
                <select id="st-route" class="form-control">
                  <option value="" data-fee="0">None (Not using school bus)</option>
                  ${routeOptions}
                </select>
              </div>
            </div>

            <div class="alert alert-info mt-3" id="fee-preview-box">
              Annual Fee Preview: Term 1 <strong>₹0</strong> + Term 2 <strong>₹0</strong> + Term 3 <strong>₹0</strong> | Transport <strong>₹0</strong> = Total <strong>₹0</strong>
            </div>

            <div class="concession-box">
              <h4>Free Education / Concession Request (Sent to Principal for Approval)</h4>
              <div class="form-hint" style="color:#78350f;">Tick the box(es) below if this student is referred by the government, local MLA, relative, or management for free tuition and/or free transport. The concession is applied <strong>only after the Principal approves it</strong>.</div>
              <div class="chk-row">
                <label class="chk-label">
                  <input type="checkbox" id="chk-conc-tuition" />
                  Free Tuition Fee Concession (100% Free Education)
                </label>
                <label class="chk-label">
                  <input type="checkbox" id="chk-conc-transport" />
                  Free Transport / Bus Fee Concession
                </label>
              </div>
              <div id="conc-reason-wrap" class="hidden mt-2">
                <div class="form-group">
                  <label>Concession Reason / Reference Note <span class="req">*</span></label>
                  <textarea id="st-conc-reason" class="form-control" rows="3" placeholder="Example: Student was suggested by the local MLA for free education / RTE government referral / staff relative child..."></textarea>
                </div>
              </div>
            </div>

            <div class="flex-gap mt-3">
              <button type="submit" id="btn-st-submit" class="btn btn-primary btn-lg">+ Save Student Record</button>
              <button type="reset" class="btn btn-outline btn-lg">Clear Form</button>
            </div>
          </form>
        </div>
      </div>
    `;

    container.querySelector("#btn-ed-list").onclick = () => App.switchTab("manage");
    const codeInput = container.querySelector("#st-code");
    const codeHint = container.querySelector("#st-code-hint");
    const clsSel = container.querySelector("#st-class");
    const rtSel = container.querySelector("#st-route");
    const preview = container.querySelector("#fee-preview-box");
    const chkT = container.querySelector("#chk-conc-tuition");
    const chkB = container.querySelector("#chk-conc-transport");
    const reasonWrap = container.querySelector("#conc-reason-wrap");
    const reasonInput = container.querySelector("#st-conc-reason");
    const submitBtn = container.querySelector("#btn-st-submit");

    function syncConcBox() {
      const show = chkT.checked || chkB.checked;
      reasonWrap.classList.toggle("hidden", !show);
      reasonInput.required = show;
      submitBtn.textContent = show ? "+ Save & Submit Concession to Principal" : "+ Save Student Record";
    }
    chkT.onchange = syncConcBox;
    chkB.onchange = syncConcBox;

    function updatePreview() {
      const cOpt = clsSel.options[clsSel.selectedIndex];
      const rOpt = rtSel.options[rtSel.selectedIndex];
      const t1 = Number(cOpt && cOpt.dataset.t1 ? cOpt.dataset.t1 : 0);
      const t2 = Number(cOpt && cOpt.dataset.t2 ? cOpt.dataset.t2 : 0);
      const t3 = Number(cOpt && cOpt.dataset.t3 ? cOpt.dataset.t3 : 0);
      const rf = Number(rOpt && rOpt.dataset.fee ? rOpt.dataset.fee : 0);
      preview.innerHTML = `Annual Fee Preview: Term 1 <strong>${esc(fmtINR(t1))}</strong> + Term 2 <strong>${esc(fmtINR(t2))}</strong> + Term 3 <strong>${esc(fmtINR(t3))}</strong> | Transport <strong>${esc(fmtINR(rf))}</strong> = Total <strong>${esc(fmtINR(t1 + t2 + t3 + rf))}</strong>`;
    }
    clsSel.onchange = updatePreview;
    rtSel.onchange = updatePreview;

    let dupTimer = null;
    let isDuplicate = false;
    codeInput.oninput = () => {
      clearTimeout(dupTimer);
      const code = codeInput.value.trim().toUpperCase();
      if (!code) { codeHint.className = "form-hint"; codeHint.textContent = "Must be unique."; isDuplicate = false; return; }
      dupTimer = setTimeout(async () => {
        const res = await API.get(`/api/students/check-code?code=${encodeURIComponent(code)}`);
        if (res.exists) {
          isDuplicate = true;
          codeHint.className = "form-hint warn";
          codeHint.textContent = `⚠ Duplicate! '${code}' belongs to ${res.student_name} (${res.status}).`;
        } else {
          isDuplicate = false;
          codeHint.className = "form-hint ok";
          codeHint.textContent = `✓ Code '${code}' is available.`;
        }
      }, 220);
    };

    const form = container.querySelector("#form-add-student");
    form.onreset = () => setTimeout(() => { syncConcBox(); updatePreview(); }, 0);
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (isDuplicate) {
        toast("Duplicate Unique Student Code — please change it.", "warning");
        return;
      }
      submitBtn.disabled = true;
      try {
        const res = await API.post("/api/students", {
          unique_code: codeInput.value.trim().toUpperCase(),
          admission_number: container.querySelector("#st-adm").value.trim(),
          aadhar_number: container.querySelector("#st-aadhar").value.trim(),
          student_name: container.querySelector("#st-name").value.trim(),
          parent_name: container.querySelector("#st-parent").value.trim(),
          class_id: Number(clsSel.value),
          phone: container.querySelector("#st-phone").value.trim(),
          bus_route_id: rtSel.value ? Number(rtSel.value) : null,
          request_concession_tuition: chkT.checked,
          request_concession_transport: chkB.checked,
          concession_reason: reasonInput.value.trim(),
        });
        const msg = res.concession_status === "Pending"
          ? `Student ${res.unique_code} saved & concession request sent to Principal for approval!`
          : `Student ${res.unique_code} saved & backed up to Excel!`;
        toast(msg, "success", 4500);
        form.reset();
        codeInput.focus();
      } catch (err) {
        toast(err.message, "error");
      } finally {
        submitBtn.disabled = false;
      }
    };
  }

  // -----------------------------------------------------------------------
  // MANAGE / REMOVE STUDENTS (with Admission No., Aadhar & Concession Req)
  // -----------------------------------------------------------------------
  async function renderManageStudents(container) {
    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Manage Students</h2>
            <p>Edit details, request concession, mark <strong>Dropout</strong> (took TC/all certificates), or mark <strong>Long Absent</strong> (not attending, certificates not taken).</p>
          </div>
        </div>
        <div class="dash-actions">
          <button class="btn btn-primary" id="btn-ed-add">${icons.userPlus} Add New Student</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div class="filter-bar" style="width:100%;">
            <select id="ed-status" class="form-control">
              <option value="Active">Active Students</option>
              <option value="Dropout">Dropout (TC / Certificates Issued)</option>
              <option value="Long Absent">Long Absent (Certificates Not Taken)</option>
              <option value="Removed">All Left / Absent (Dropout + Long Absent)</option>
              <option value="Graduated">Graduated</option>
              <option value="All">All Records</option>
            </select>
            <select id="ed-class" class="form-control">
              <option value="">All Classes</option>
              ${state.classes.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}
            </select>
            <input type="text" id="ed-q" class="form-control" style="flex:1;min-width:200px;" placeholder="Search code, admission no., aadhar, name, phone..." value="${esc(state.query)}" />
          </div>
        </div>
        <div class="table-wrap" id="ed-table-wrap"></div>
      </div>
    `;

    container.querySelector("#btn-ed-add").onclick = () => App.switchTab("add");
    container.querySelector("#ed-status").value = state.statusFilter;
    container.querySelector("#ed-class").value = state.classFilter;

    let students = [];

    async function loadTable() {
      const qs = new URLSearchParams({ status: state.statusFilter });
      if (state.classFilter) qs.set("class_id", state.classFilter);
      if (state.query) qs.set("q", state.query);
      students = await API.get(`/api/students?${qs.toString()}`);

      container.querySelector("#ed-table-wrap").innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Code</th><th>Adm. No. / Aadhar</th><th>Student Name</th><th>Parent &amp; Phone</th>
              <th>Class</th><th>Bus Route</th><th class="center">Concession</th><th class="center">Status</th><th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${students.map((s) => {
              let concHtml = `<span class="form-hint">None</span>`;
              if (s.concession_tuition || s.concession_transport) {
                const tags = [];
                if (s.concession_tuition) tags.push(`<span class="badge badge-blue">Free Tuition</span>`);
                if (s.concession_transport) tags.push(`<span class="badge badge-amber">Free Bus</span>`);
                concHtml = tags.join(" ");
              } else if (s.concession_status === "Pending") {
                concHtml = `<span class="badge badge-amber">Pending Approval</span>`;
              } else if (s.concession_status === "Rejected") {
                concHtml = `<span class="badge badge-red">Rejected</span>`;
              }
              return `
                <tr>
                  <td><span class="code-chip">${esc(s.unique_code)}</span></td>
                  <td style="font-size:12px;">
                    <div><strong>${esc(s.admission_number || "—")}</strong></div>
                    <div class="form-hint">${esc(s.aadhar_number || "—")}</div>
                  </td>
                  <td><strong>${esc(s.student_name)}</strong></td>
                  <td>${esc(s.parent_name)}<div class="form-hint">${esc(s.phone)}</div></td>
                  <td class="no-wrap">${esc(s.class_name)}</td>
                  <td>${esc(s.bus_route_name)}</td>
                  <td class="center">${concHtml}</td>
                  <td class="center">${statusBadge(s.display_status || s.status)}</td>
                  <td class="no-wrap">
                    <button class="btn btn-sm btn-outline btn-edit-st" data-id="${s.id}">Edit</button>
                    ${s.status === "Active" ? `<button class="btn btn-sm btn-soft-primary btn-conc-st" data-id="${s.id}" data-name="${esc(s.student_name)}">Concession</button>` : ""}
                    ${s.status === "Active"
                      ? `<button class="btn btn-sm btn-soft-danger btn-dropout-st" data-id="${s.id}" data-name="${esc(s.student_name)}" data-code="${esc(s.unique_code)}" title="Student took TC & all certificates">Dropout</button>
                         <button class="btn btn-sm btn-warning btn-absent-st" style="background:var(--amber-bg);color:var(--amber-text);border:1px solid #fde68a;" data-id="${s.id}" data-name="${esc(s.student_name)}" data-code="${esc(s.unique_code)}" title="Student not attending school; certificates NOT taken">Long Absent</button>`
                      : `<button class="btn btn-sm btn-soft-primary btn-res-st" data-id="${s.id}" data-name="${esc(s.student_name)}">Restore</button>`
                    }
                  </td>
                </tr>
              `;
            }).join("") || `<tr><td colspan="9" class="center text-muted" style="padding:26px;">No students found.</td></tr>`}
          </tbody>
        </table>
      `;

      container.querySelectorAll(".btn-edit-st").forEach((btn) => {
        btn.onclick = () => openEditModal(students.find((x) => String(x.id) === btn.dataset.id), loadTable);
      });

      container.querySelectorAll(".btn-conc-st").forEach((btn) => {
        btn.onclick = () => {
          showModal({
            title: `Request Concession — ${btn.dataset.name}`,
            bodyHtml: `
              <div class="alert alert-info">Concession is sent to the <strong>Principal (Admin)</strong> and applied only after approval.</div>
              <div class="chk-row">
                <label class="chk-label"><input type="checkbox" id="mc-t" /> Free Tuition Fee</label>
                <label class="chk-label"><input type="checkbox" id="mc-b" /> Free Transport / Bus Fee</label>
              </div>
              <div class="form-group mt-2">
                <label>Reason / Reference Note <span class="req">*</span></label>
                <textarea id="mc-reason" class="form-control" rows="3" placeholder="e.g. Suggested by local MLA / RTE government referral..."></textarea>
              </div>
            `,
            footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-primary" id="mc-send">Send to Principal</button>`,
            onOpen: (root, close) => {
              root.querySelector("#mc-send").onclick = async () => {
                try {
                  await API.post(`/api/students/${btn.dataset.id}/concession-request`, {
                    request_tuition: root.querySelector("#mc-t").checked,
                    request_transport: root.querySelector("#mc-b").checked,
                    reason: root.querySelector("#mc-reason").value.trim(),
                  });
                  toast("Concession request sent to Principal!", "success");
                  close();
                  loadTable();
                } catch (err) {
                  toast(err.message, "error");
                }
              };
            },
          });
        };
      });

      container.querySelectorAll(".btn-dropout-st").forEach((btn) => {
        btn.onclick = () => {
          confirmDialog({
            title: "Mark as Dropout (TC / Certificates Issued)?",
            messageHtml: `Mark <strong>${esc(btn.dataset.name)}</strong> (${esc(btn.dataset.code)}) as <strong>Dropout</strong>?<br/><br/>Use this only when the student has <strong>taken all certificates / TC</strong> and left the school. Past payment records stay safely archived.`,
            confirmText: "Yes, Mark Dropout",
            confirmClass: "btn-danger",
            onConfirm: async () => {
              await API.post(`/api/students/${btn.dataset.id}/remove`, {
                exit_type: "Dropout",
                reason: "Student took all certificates (TC issued)",
              });
              toast(`${btn.dataset.name} marked as Dropout.`, "success");
              loadTable();
            },
          });
        };
      });

      container.querySelectorAll(".btn-absent-st").forEach((btn) => {
        btn.onclick = () => {
          confirmDialog({
            title: "Mark as Long Absent (Certificates Pending)?",
            messageHtml: `Mark <strong>${esc(btn.dataset.name)}</strong> (${esc(btn.dataset.code)}) as <strong>Long Absent</strong>?<br/><br/>Use this when the student is <strong>not coming to school</strong>, but has <strong>NOT yet taken certificates / TC</strong>. Past payment records stay safely archived.`,
            confirmText: "Yes, Mark Long Absent",
            confirmClass: "btn-warning",
            onConfirm: async () => {
              await API.post(`/api/students/${btn.dataset.id}/remove`, {
                exit_type: "Long Absent",
                reason: "Not attending school (certificates not collected)",
              });
              toast(`${btn.dataset.name} marked as Long Absent.`, "success");
              loadTable();
            },
          });
        };
      });

      container.querySelectorAll(".btn-res-st").forEach((btn) => {
        btn.onclick = () => {
          confirmDialog({
            title: "Restore Student?",
            messageHtml: `Restore <strong>${esc(btn.dataset.name)}</strong> to Active?`,
            confirmText: "Restore",
            confirmClass: "btn-primary",
            onConfirm: async () => {
              await API.post(`/api/students/${btn.dataset.id}/restore`, {});
              toast("Student restored!", "success");
              loadTable();
            },
          });
        };
      });
    }

    container.querySelector("#ed-status").onchange = (e) => { state.statusFilter = e.target.value; loadTable(); };
    container.querySelector("#ed-class").onchange = (e) => { state.classFilter = e.target.value; loadTable(); };
    container.querySelector("#ed-q").oninput = (e) => { state.query = e.target.value.trim(); loadTable(); };
    await loadTable();
  }

  function openEditModal(student, onSaved) {
    showModal({
      title: `Edit Student — ${student.unique_code}`,
      bodyHtml: `
        <div class="form-grid">
          <div class="form-group"><label>Unique Code</label><input id="es-code" class="form-control" value="${esc(student.unique_code)}" /></div>
          <div class="form-group"><label>Admission Number</label><input id="es-adm" class="form-control" value="${esc(student.admission_number || "")}" /></div>
          <div class="form-group"><label>Aadhar Number</label><input id="es-aadhar" class="form-control" value="${esc(student.aadhar_number || "")}" /></div>
          <div class="form-group"><label>Student Name</label><input id="es-name" class="form-control" value="${esc(student.student_name)}" /></div>
          <div class="form-group"><label>Parent Name</label><input id="es-parent" class="form-control" value="${esc(student.parent_name)}" /></div>
          <div class="form-group"><label>Class</label><select id="es-class" class="form-control">${state.classes.map((c) => `<option value="${c.id}" ${c.id === student.class_id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
          <div class="form-group"><label>Mobile / Phone</label><input id="es-phone" class="form-control" value="${esc(student.phone)}" /></div>
          <div class="form-group"><label>Bus Route</label><select id="es-route" class="form-control"><option value="">None</option>${state.routes.map((r) => `<option value="${r.id}" ${r.id === student.bus_route_id ? "selected" : ""}>${esc(r.route_name)}</option>`).join("")}</select></div>
        </div>
      `,
      footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-primary" id="es-save">Save Changes</button>`,
      onOpen: (root, close) => {
        root.querySelector("#es-save").onclick = async () => {
          try {
            await API.put(`/api/students/${student.id}`, {
              unique_code: root.querySelector("#es-code").value.trim().toUpperCase(),
              admission_number: root.querySelector("#es-adm").value.trim(),
              aadhar_number: root.querySelector("#es-aadhar").value.trim(),
              student_name: root.querySelector("#es-name").value.trim(),
              parent_name: root.querySelector("#es-parent").value.trim(),
              class_id: Number(root.querySelector("#es-class").value),
              phone: root.querySelector("#es-phone").value.trim(),
              bus_route_id: root.querySelector("#es-route").value ? Number(root.querySelector("#es-route").value) : null,
            });
            toast("Student updated!", "success");
            close();
            if (onSaved) onSaved();
          } catch (err) {
            toast(err.message, "error");
          }
        };
      },
    });
  }

  // -----------------------------------------------------------------------
  // SUBJECTS & EXAMS (Class-Wise Subjects, Exams, Timetables)
  // -----------------------------------------------------------------------
  async function renderSubjectsExams(container) {
    const [subjects, exams] = await Promise.all([
      API.get(`/api/subjects?class_id=${encodeURIComponent(state.subClassId)}`),
      API.get("/api/exams"),
    ]);
    if (!state.selectedExamId && exams.length) state.selectedExamId = String(exams[0].id);

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Class-Wise Subjects &amp; Exams Setup</h2>
            <p>Add subjects for every class and create exams (e.g., Formative Assessment 1) with dates &amp; timings for Hall Tickets.</p>
          </div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h3>Class-Wise Subjects</h3>
            <select id="sub-class-sel" class="form-control" style="height:36px;">
              ${state.classes.map((c) => `<option value="${c.id}" ${String(c.id) === String(state.subClassId) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
            </select>
          </div>
          <div class="card-body">
            <form id="form-add-sub" class="flex-gap mb-3">
              <input id="new-sub-name" class="form-control" style="flex:1;" placeholder="Subject name (e.g. Mathematics)" required />
              <button type="submit" class="btn btn-primary">+ Add Subject</button>
            </form>
            <table class="data-table">
              <thead><tr><th>#</th><th>Subject Name</th><th>Action</th></tr></thead>
              <tbody>
                ${subjects.map((sub, i) => `
                  <tr>
                    <td>${i + 1}</td>
                    <td><strong>${esc(sub.subject_name)}</strong></td>
                    <td><button class="btn btn-sm btn-soft-danger btn-del-sub" data-id="${sub.id}">Delete</button></td>
                  </tr>
                `).join("") || `<tr><td colspan="3" class="center text-muted">No subjects added yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><h3>Exams List</h3></div>
          <div class="card-body">
            <form id="form-add-exam" class="mb-3">
              <div class="form-grid">
                <div class="form-group">
                  <label>Exam Name <span class="req">*</span></label>
                  <input id="new-exam-name" class="form-control" placeholder="e.g. Formative Assessment 1" required />
                </div>
                <div class="form-group">
                  <label>Term</label>
                  <select id="new-exam-term" class="form-control">
                    <option value="1">Term 1</option>
                    <option value="2">Term 2</option>
                    <option value="3">Term 3</option>
                  </select>
                </div>
                <div class="form-group">
                  <label>Start Date</label>
                  <input id="new-exam-date" type="date" class="form-control" />
                </div>
              </div>
              <button type="submit" class="btn btn-primary mt-2">+ Create Exam</button>
            </form>

            <table class="data-table">
              <thead><tr><th>Exam Name</th><th class="center">Term</th><th>Start Date</th><th>Actions</th></tr></thead>
              <tbody>
                ${exams.map((ex) => `
                  <tr>
                    <td><strong>${esc(ex.name)}</strong></td>
                    <td class="center"><span class="badge badge-blue">Term ${ex.term}</span></td>
                    <td>${esc(ex.start_date ? fmtDate(ex.start_date) : "—")}</td>
                    <td class="no-wrap">
                      <button class="btn btn-sm btn-soft-primary btn-sched-exam" data-id="${ex.id}" data-name="${esc(ex.name)}">Timetable</button>
                      <button class="btn btn-sm btn-soft-danger btn-del-exam" data-id="${ex.id}" data-name="${esc(ex.name)}">Delete</button>
                    </td>
                  </tr>
                `).join("") || `<tr><td colspan="4" class="center text-muted">No exams created yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div id="timetable-editor"></div>
    `;

    container.querySelector("#sub-class-sel").onchange = (e) => {
      state.subClassId = e.target.value;
      renderSubjectsExams(container);
    };

    container.querySelector("#form-add-sub").onsubmit = async (e) => {
      e.preventDefault();
      await API.post("/api/subjects", { class_id: Number(state.subClassId), subject_name: container.querySelector("#new-sub-name").value.trim() });
      toast("Subject added!", "success");
      renderSubjectsExams(container);
    };

    container.querySelectorAll(".btn-del-sub").forEach((b) => {
      b.onclick = async () => {
        await API.del(`/api/subjects/${b.dataset.id}`);
        toast("Subject removed.", "success");
        renderSubjectsExams(container);
      };
    });

    container.querySelector("#form-add-exam").onsubmit = async (e) => {
      e.preventDefault();
      await API.post("/api/exams", {
        name: container.querySelector("#new-exam-name").value.trim(),
        term: Number(container.querySelector("#new-exam-term").value),
        start_date: container.querySelector("#new-exam-date").value,
      });
      toast("Exam created!", "success");
      renderSubjectsExams(container);
    };

    container.querySelectorAll(".btn-del-exam").forEach((b) => {
      b.onclick = () => confirmDialog({
        title: "Delete Exam?",
        messageHtml: `Delete exam <strong>${esc(b.dataset.name)}</strong>?`,
        confirmText: "Delete",
        onConfirm: async () => {
          await API.del(`/api/exams/${b.dataset.id}`);
          toast("Exam deleted.", "success");
          renderSubjectsExams(container);
        },
      });
    });

    container.querySelectorAll(".btn-sched-exam").forEach((b) => {
      b.onclick = async () => {
        const eid = b.dataset.id;
        const ename = b.dataset.name;
        const cid = state.subClassId;
        const clsName = (state.classes.find((c) => String(c.id) === String(cid)) || {}).name || "";
        const rows = await API.get(`/api/exams/${eid}/schedule?class_id=${cid}`);
        showModal({
          title: `Timetable: ${ename} (${clsName})`,
          wide: true,
          bodyHtml: `
            <p class="form-hint mb-2">Set exam dates and timings for each subject (shown on printed Hall Tickets).</p>
            <table class="data-table">
              <thead><tr><th>Subject</th><th>Exam Date</th><th>Time</th></tr></thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td><strong>${esc(r.subject_name)}</strong></td>
                    <td><input type="date" class="form-control tt-date" data-sub="${r.subject_id}" value="${esc(r.exam_date)}" style="height:36px;" /></td>
                    <td><input type="text" class="form-control tt-time" data-sub="${r.subject_id}" value="${esc(r.exam_time)}" style="height:36px;" /></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          `,
          footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-primary" id="tt-save">Save Timetable</button>`,
          onOpen: (root, close) => {
            root.querySelector("#tt-save").onclick = async () => {
              const items = rows.map((r) => ({
                subject_id: r.subject_id,
                exam_date: root.querySelector(`.tt-date[data-sub="${r.subject_id}"]`).value,
                exam_time: root.querySelector(`.tt-time[data-sub="${r.subject_id}"]`).value.trim(),
              }));
              await API.put(`/api/exams/${eid}/schedule`, { class_id: Number(cid), items });
              toast("Exam timetable saved!", "success");
              close();
            };
          },
        });
      };
    });
  }

  // -----------------------------------------------------------------------
  // HALL TICKET GENERATOR (75% Term Fee Gate + Principal Exception Request)
  // -----------------------------------------------------------------------
  async function renderHallTickets(container) {
    const exams = await API.get("/api/exams");
    if (!exams.length) {
      container.innerHTML = `<div class="alert alert-warning">Please create an Exam first in the <strong>Subjects &amp; Exams</strong> tab.</div>`;
      return;
    }
    if (!state.selectedExamId || !exams.some((e) => String(e.id) === String(state.selectedExamId))) {
      state.selectedExamId = String(exams[0].id);
    }

    const qs = new URLSearchParams({ exam_id: state.selectedExamId });
    if (state.htClassId) qs.set("class_id", state.htClassId);
    const [data, storage] = await Promise.all([
      API.get(`/api/hall-tickets?${qs.toString()}`),
      API.get("/api/storage/info"),
    ]);

    const eligibleCount = data.students.filter((s) => s.can_print).length;
    const blockedCount = data.students.length - eligibleCount;

    container.innerHTML = `
      <div class="dash-header">
        <div class="dash-header-left">
          <div>
            <h2>Exam Hall Tickets Generator</h2>
            <p>Admin Active Term: <strong>Term ${data.active_term}</strong> &bull; Students must pay <strong>75%+ of Term ${data.exam.term}</strong> tuition fee (or have Principal approval). <strong>4 Hall Tickets per A4 page.</strong></p>
          </div>
        </div>
        <div class="dash-actions">
          <button class="btn btn-success" id="btn-save-class-pdfs">${icons.download} Save Class PDFs to Folder (${eligibleCount})</button>
          <button class="btn btn-primary" id="btn-print-all-ht">${icons.printer} Print All Eligible (${eligibleCount})</button>
        </div>
      </div>

      <div class="alert alert-info">
        <strong>Hall Tickets Save Folder:</strong> <code>${esc(storage.halltickets_dir)}</code> &bull;
        Saves separate PDF files per class, e.g. <code>10th Class - ${esc(data.exam.name)}.pdf</code> (Admin can change this folder in <em>Settings &amp; Audit</em>).
      </div>

      <div class="card">
        <div class="card-header">
          <div class="filter-bar" style="width:100%;">
            <select id="ht-exam-sel" class="form-control">
              ${exams.map((ex) => `<option value="${ex.id}" ${String(ex.id) === String(state.selectedExamId) ? "selected" : ""}>${esc(ex.name)} (Term ${ex.term})</option>`).join("")}
            </select>
            <select id="ht-class-sel" class="form-control">
              <option value="">All Classes</option>
              ${state.classes.map((c) => `<option value="${c.id}" ${String(c.id) === String(state.htClassId) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
            </select>
            <span class="badge badge-green">Eligible: ${eligibleCount}</span>
            <span class="badge badge-red">Blocked (&lt;75%): ${blockedCount}</span>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Code</th><th>Adm. No.</th><th>Student Name</th><th>Class</th>
                <th class="num">Term ${data.exam.term} Fee</th>
                <th class="num">Term Paid</th>
                <th class="num">Term Pending</th>
                <th class="center">Term Paid %</th>
                <th class="center">Hall Ticket Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              ${data.students.map((s) => {
                let badge = `<span class="badge badge-red">${esc(s.eligibility)}</span>`;
                if (s.eligibility.startsWith("Eligible")) badge = `<span class="badge badge-green">${esc(s.eligibility)}</span>`;
                else if (s.eligibility === "Approved Exception") badge = `<span class="badge badge-blue">Approved Exception</span>`;
                else if (s.eligibility === "Request Pending") badge = `<span class="badge badge-amber">Request Pending</span>`;

                return `
                  <tr>
                    <td><span class="code-chip">${esc(s.unique_code)}</span></td>
                    <td>${esc(s.admission_number || "—")}</td>
                    <td><strong>${esc(s.student_name)}</strong><div class="form-hint">${esc(s.parent_name)} &bull; ${esc(s.phone)}</div></td>
                    <td class="no-wrap">${esc(s.class_name)}</td>
                    <td class="num">${esc(fmtINR(s.term_due))}</td>
                    <td class="num text-green">${esc(fmtINR(s.term_paid + s.term_discount))}</td>
                    <td class="num ${s.term_remaining > 0 ? "text-red" : "text-green"}">${esc(fmtINR(s.term_remaining))}</td>
                    <td class="center"><span class="pct-pill-mini ${pctBadgeClass(s.term_pct)}">${s.term_pct}%</span></td>
                    <td class="center">${badge}</td>
                    <td class="no-wrap">
                      ${s.can_print
                        ? `<button class="btn btn-sm btn-primary btn-print-one-ht" data-sid="${s.student_id}">${icons.printer} Print Hall Ticket</button>`
                        : s.eligibility === "Request Pending"
                          ? `<span class="form-hint">Waiting for Principal</span>`
                          : `<button class="btn btn-sm btn-warning btn-req-ht" data-sid="${s.student_id}" data-name="${esc(s.student_name)}" data-pct="${s.term_pct}" data-rem="${esc(fmtINR(s.term_remaining))}">Request Exception</button>`
                      }
                    </td>
                  </tr>
                `;
              }).join("") || `<tr><td colspan="10" class="center text-muted" style="padding:26px;">No students found.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelector("#ht-exam-sel").onchange = (e) => { state.selectedExamId = e.target.value; renderHallTickets(container); };
    container.querySelector("#ht-class-sel").onchange = (e) => { state.htClassId = e.target.value; renderHallTickets(container); };

    container.querySelector("#btn-save-class-pdfs").onclick = async () => {
      const btn = container.querySelector("#btn-save-class-pdfs");
      btn.disabled = true;
      try {
        const res = await API.post("/api/hall-tickets/save-pdf", {
          exam_id: Number(state.selectedExamId),
          class_id: state.htClassId ? Number(state.htClassId) : null,
        });
        toast(`Saved ${res.files.length} class PDF file(s) (${res.total_tickets} Hall Tickets)!`, "success", 5000);
        showModal({
          title: `Saved ${res.files.length} Hall Ticket PDF File(s)`,
          bodyHtml: `
            <div class="alert alert-success">Saved directly to your local folder:<br/><code>${esc(res.folder)}</code></div>
            <table class="data-table">
              <thead><tr><th>Class</th><th>File Name</th><th class="center">Tickets</th></tr></thead>
              <tbody>
                ${res.files.map((f) => `<tr><td><strong>${esc(f.class_name)}</strong></td><td><code>${esc(f.filename)}</code></td><td class="center">${f.count}</td></tr>`).join("")}
              </tbody>
            </table>
          `,
          footerHtml: `<button class="btn btn-primary" onclick="Utils.closeModal()">Done</button>`,
        });
      } catch (err) {
        toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    };

    container.querySelector("#btn-print-all-ht").onclick = async () => {
      const pqs = new URLSearchParams({ exam_id: state.selectedExamId });
      if (state.htClassId) pqs.set("class_id", state.htClassId);
      const printData = await API.get(`/api/hall-tickets/print-data?${pqs.toString()}`);
      PrintTemplates.printHallTickets(printData);
    };

    container.querySelectorAll(".btn-print-one-ht").forEach((b) => {
      b.onclick = async () => {
        const printData = await API.get(`/api/hall-tickets/print-data?exam_id=${state.selectedExamId}&student_id=${b.dataset.sid}`);
        PrintTemplates.printHallTickets(printData);
      };
    });

    container.querySelectorAll(".btn-req-ht").forEach((b) => {
      b.onclick = () => {
        showModal({
          title: `Request Hall Ticket Exception — ${b.dataset.name}`,
          bodyHtml: `
            <div class="alert alert-warning">
              This student has paid only <strong>${b.dataset.pct}%</strong> of Term ${data.exam.term} fees (Pending: <strong>${b.dataset.rem}</strong>). Send a request for the Principal to allow writing the exam.
            </div>
            <div class="form-group">
              <label>Parent's Request / Promise Reason <span class="req">*</span></label>
              <textarea id="ht-req-reason" class="form-control" rows="3" placeholder="e.g. Parent spoke to Principal — promised to pay remaining fees after 10 days."></textarea>
            </div>
          `,
          footerHtml: `<button class="btn btn-outline" onclick="Utils.closeModal()">Cancel</button><button class="btn btn-warning" id="ht-req-send">Send Request to Principal</button>`,
          onOpen: (root, close) => {
            root.querySelector("#ht-req-send").onclick = async () => {
              try {
                await API.post("/api/hall-tickets/request", {
                  student_id: Number(b.dataset.sid),
                  exam_id: Number(state.selectedExamId),
                  reason: root.querySelector("#ht-req-reason").value.trim(),
                });
                toast("Hall ticket exception request sent to Principal!", "success");
                close();
                renderHallTickets(container);
              } catch (err) {
                toast(err.message, "error");
              }
            };
          },
        });
      };
    });
  }

  return { getTabs, render };
})();
