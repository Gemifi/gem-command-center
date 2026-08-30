(function () {
  const state = {
    summary: null,
    prospects: [],
    sequences: [],
    drafts: [],
    integrations: {},
    view: "today",
    search: "",
  };

  const byId = (id) => document.getElementById(id);
  const escapeHtml = (value) =>
    String(value == null ? "" : value).replace(
      /[&<>"]/g,
      (character) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[character]
    );

  async function api(path, options) {
    const request = { ...(options || {}) };
    request.headers = {
      "Content-Type": "application/json",
      "X-Command-Center-CSRF": "1",
      ...(request.headers || {}),
    };
    const response = await fetch(path, request);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return payload;
  }

  function toast(message, error) {
    const previous = document.querySelector(".crm-toast");
    if (previous) previous.remove();
    const element = document.createElement("div");
    element.className = `crm-toast${error ? " error" : ""}`;
    element.textContent = message;
    document.body.appendChild(element);
    window.setTimeout(() => element.remove(), 4200);
  }

  function formatDate(value, includeTime) {
    if (!value) return "—";
    const normalized = /^\d{4}-\d{2}-\d{2}$/.test(value)
      ? `${value}T12:00:00`
      : value;
    const date = new Date(normalized);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      ...(date.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}),
      ...(includeTime ? { hour: "numeric", minute: "2-digit" } : {}),
    });
  }

  function datetimeInputValue(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value).slice(0, 16);
    const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 16);
  }

  function dateInputValue(value) {
    return value ? String(value).slice(0, 10) : "";
  }

  function priorityClass(priority) {
    if (String(priority).startsWith("P1")) return "p1";
    if (String(priority).startsWith("P2")) return "p2";
    if (String(priority).startsWith("P3")) return "p3";
    if (String(priority).startsWith("DQ")) return "dq";
    return "unqualified";
  }

  function priorityBadge(priority) {
    const label = priority || "Unqualified";
    return `<span class="crm-badge ${priorityClass(label)}">${escapeHtml(label)}</span>`;
  }

  function filteredProspects() {
    const query = state.search.trim().toLowerCase();
    if (!query) return state.prospects;
    return state.prospects.filter((prospect) =>
      [prospect.full_name, prospect.email, prospect.company, prospect.unique_hook]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(query))
    );
  }

  async function load() {
    try {
      const [summary, prospects, sequences, drafts, integrations] = await Promise.all([
        api("/api/crm/summary"),
        api("/api/crm/prospects"),
        api("/api/crm/sequences"),
        api("/api/crm/drafts"),
        api("/api/integrations/status"),
      ]);
      state.summary = summary;
      state.prospects = prospects.prospects || [];
      state.sequences = sequences.sequences || [];
      state.drafts = drafts.drafts || [];
      state.integrations = integrations || {};
      renderMetrics();
      render();
    } catch (error) {
      byId("crmView").innerHTML = `<div class="crm-empty">${escapeHtml(error.message)}</div>`;
      toast(error.message, true);
    }
  }

  function renderMetrics() {
    if (!state.summary) return;
    const metrics = [
      {
        label: "Upcoming demos",
        value: state.summary.upcoming_demos,
        meta: "Scheduled from today forward",
        tone: "info",
      },
      {
        label: "Follow-ups due",
        value: state.summary.followups_due,
        meta: "Qualified and not closed",
        tone: "attention",
      },
      {
        label: "Drafts to review",
        value: state.summary.pending_drafts,
        meta: "Nothing sends automatically",
        tone: "attention",
      },
      {
        label: "Active prospects",
        value:
          (state.summary.by_stage["Demo Scheduled"] || 0) +
          (state.summary.by_stage["Demo'd"] || 0) +
          (state.summary.by_stage["Following Up"] || 0) +
          (state.summary.by_stage["File requested"] || 0) +
          (state.summary.by_stage["Working session / Trial"] || 0) +
          (state.summary.by_stage["Firm review"] || 0),
        meta: "Open demo pipeline",
        tone: "good",
      },
      {
        label: "Total records",
        value: state.summary.total,
        meta: "Local shadow database",
        tone: "",
      },
    ];
    byId("crmMetrics").innerHTML = metrics
      .map(
        (metric) => `<div class="crm-metric ${metric.tone}">
          <div class="label">${escapeHtml(metric.label)}</div>
          <div class="value">${Number(metric.value || 0).toLocaleString()}</div>
          <div class="meta">${escapeHtml(metric.meta)}</div>
        </div>`
      )
      .join("");
  }

  function setView(view) {
    state.view = view;
    document.querySelectorAll("#crmViewTabs button").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === view);
    });
    render();
  }

  function render() {
    const renderers = {
      today: renderToday,
      pipeline: renderPipeline,
      prospects: renderProspects,
      drafts: renderDrafts,
      sequences: renderSequences,
      integrations: renderIntegrations,
    };
    (renderers[state.view] || renderToday)();
    bindViewActions();
  }

  function prospectRow(prospect, dateField) {
    const dateValue = prospect[dateField];
    return `<div class="crm-list-row" data-prospect="${escapeHtml(prospect.id)}">
      <div>
        <div class="name">${escapeHtml(prospect.full_name)}</div>
        <div class="sub">${escapeHtml(prospect.company || prospect.email || "No company or email")}</div>
      </div>
      <div>${priorityBadge(prospect.priority)}</div>
      <div class="date">${escapeHtml(formatDate(dateValue, dateField === "demo_scheduled_for"))}</div>
    </div>`;
  }

  function renderList(rows, dateField, empty) {
    return rows.length
      ? `<div class="crm-list">${rows.map((row) => prospectRow(row, dateField)).join("")}</div>`
      : `<div class="crm-empty">${escapeHtml(empty)}</div>`;
  }

  function renderToday() {
    const today = new Date().toISOString().slice(0, 10);
    const prospects = filteredProspects();
    const upcoming = prospects
      .filter(
        (prospect) =>
          prospect.stage === "Demo Scheduled" &&
          prospect.demo_scheduled_for &&
          prospect.demo_scheduled_for.slice(0, 10) >= today
      )
      .sort((a, b) => a.demo_scheduled_for.localeCompare(b.demo_scheduled_for));
    const due = prospects
      .filter(
        (prospect) =>
          prospect.next_follow_up_due &&
          prospect.next_follow_up_due.slice(0, 10) <= today &&
          !["Won", "Lost"].includes(prospect.stage) &&
          !["P3 - Nurture only", "DQ - Do not pursue"].includes(prospect.priority)
      )
      .sort((a, b) => a.next_follow_up_due.localeCompare(b.next_follow_up_due));
    const unqualified = prospects
      .filter(
        (prospect) =>
          ["Demo'd", "Following Up"].includes(prospect.stage) &&
          (!prospect.priority || prospect.priority === "Unqualified")
      )
      .slice(0, 12);
    const review = state.drafts
      .filter((draft) => draft.status === "pending_approval")
      .slice(0, 12);

    byId("crmView").innerHTML = `
      <div class="crm-today-grid">
        <div>
          <section class="crm-section">
            <div class="crm-section-head"><h3>Upcoming demos</h3><span>${upcoming.length}</span></div>
            ${renderList(upcoming, "demo_scheduled_for", "No upcoming demos are in the local CRM.")}
          </section>
          <section class="crm-section">
            <div class="crm-section-head"><h3>Follow-ups due</h3><span>${due.length}</span></div>
            ${renderList(due, "next_follow_up_due", "No qualified follow-ups are overdue.")}
          </section>
        </div>
        <div>
          <section class="crm-section">
            <div class="crm-section-head"><h3>Needs qualification</h3><span>${unqualified.length}</span></div>
            ${renderList(unqualified, "demo_completed_at", "Every completed demo has a priority.")}
          </section>
          <section class="crm-section">
            <div class="crm-section-head"><h3>Drafts awaiting review</h3><span>${review.length}</span></div>
            ${
              review.length
                ? `<div class="crm-list">${review
                    .map(
                      (draft) => `<div class="crm-list-row" data-draft="${escapeHtml(draft.id)}">
                        <div>
                          <div class="name">${escapeHtml(draft.full_name)}</div>
                          <div class="sub">${escapeHtml(draft.subject)}</div>
                        </div>
                        <div><span class="crm-badge p2">Step ${draft.step_position}</span></div>
                        <div class="date">${escapeHtml(formatDate(draft.scheduled_for, true))}</div>
                      </div>`
                    )
                    .join("")}</div>`
                : '<div class="crm-empty">No sequence drafts need review.</div>'
            }
          </section>
        </div>
      </div>`;
  }

  function renderPipeline() {
    const prospects = filteredProspects();
    const columns = (state.summary ? state.summary.stages : []).map((stage) => {
      const rows = prospects.filter((prospect) => prospect.stage === stage);
      return `<div class="crm-column">
        <div class="crm-column-head"><span>${escapeHtml(stage)}</span><b>${rows.length}</b></div>
        ${rows
          .map(
            (prospect) => `<div class="crm-prospect-card" data-prospect="${escapeHtml(prospect.id)}">
              <div class="name">${escapeHtml(prospect.full_name)}</div>
              <div class="company">${escapeHtml(prospect.company || prospect.email || "No company")}</div>
              <div class="card-meta">
                ${priorityBadge(prospect.priority)}
                <span class="due">${
                  prospect.next_follow_up_due
                    ? escapeHtml(formatDate(prospect.next_follow_up_due))
                    : prospect.demo_scheduled_for
                      ? escapeHtml(formatDate(prospect.demo_scheduled_for, true))
                      : ""
                }</span>
              </div>
            </div>`
          )
          .join("")}
      </div>`;
    });
    byId("crmView").innerHTML = `<div class="crm-board-wrap"><div class="crm-board">${columns.join(
      ""
    )}</div></div>`;
  }

  function renderProspects() {
    const prospects = filteredProspects();
    byId("crmView").innerHTML = prospects.length
      ? `<div class="crm-table-wrap"><table class="crm-table">
          <thead><tr>
            <th>Name</th><th>Company</th><th>Stage</th><th>Priority</th>
            <th>Firm type</th><th>Next follow-up</th><th>Agreed next step</th><th>Notes</th>
          </tr></thead>
          <tbody>${prospects
            .map(
              (prospect) => `<tr data-prospect="${escapeHtml(prospect.id)}">
                <td class="primary-cell">${escapeHtml(prospect.full_name)}</td>
                <td>${escapeHtml(prospect.company || "—")}</td>
                <td>${escapeHtml(prospect.stage)}</td>
                <td>${priorityBadge(prospect.priority)}</td>
                <td>${escapeHtml(prospect.firm_type || "Unknown")}</td>
                <td>${escapeHtml(formatDate(prospect.next_follow_up_due))}</td>
                <td>${escapeHtml(prospect.agreed_next_step || "—")}</td>
                <td>${Number(prospect.note_count || 0)}</td>
              </tr>`
            )
            .join("")}</tbody>
        </table></div>`
      : '<div class="crm-empty">No prospects match this search.</div>';
  }

  function renderDrafts() {
    const rows = state.drafts.filter((draft) =>
      [draft.full_name, draft.company, draft.subject, draft.to_email]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(state.search.toLowerCase()))
    );
    byId("crmView").innerHTML = `
      <div class="crm-warning">These are local working drafts. “Ready for Gmail” records your review; it does not create or send a Gmail message.</div>
      ${
        rows.length
          ? rows
              .map(
                (draft) => `<article class="crm-draft">
                  <div class="crm-draft-head">
                    <div>
                      <div class="subject">${escapeHtml(draft.subject)}</div>
                      <div class="recipient">${escapeHtml(draft.full_name)} · ${escapeHtml(
                        draft.to_email
                      )} · ${escapeHtml(formatDate(draft.scheduled_for, true))}</div>
                    </div>
                    <span class="crm-badge ${draft.status === "ready_for_gmail" ? "p3" : "p2"}">${escapeHtml(
                      draft.status.replaceAll("_", " ")
                    )}</span>
                  </div>
                  <div class="body">${escapeHtml(draft.body)}</div>
                  <button class="crm-button secondary" data-draft="${escapeHtml(
                    draft.id
                  )}">Review draft</button>
                </article>`
              )
              .join("")
          : '<div class="crm-empty">No drafts have been generated yet.</div>'
      }`;
  }

  function renderSequences() {
    byId("crmView").innerHTML = `
      <div class="crm-warning">Every step requires review in this version. The sequence engine schedules local drafts only.</div>
      <div class="crm-sequences">${state.sequences
        .map(
          (sequence) => `<section class="crm-sequence">
            <div class="crm-sequence-head">
              <h3>${escapeHtml(sequence.name)}</h3>
              <p>${escapeHtml(sequence.description || "")}</p>
            </div>
            ${sequence.steps
              .map(
                (step) => `<div class="crm-step">
                  <div class="day">${step.delay_days === 0 ? "Day 0" : `Day ${step.delay_days}`}</div>
                  <div>
                    <div class="subject">${escapeHtml(step.subject_template)}</div>
                    <div class="preview">${escapeHtml(
                      step.body_template.replace(/\s+/g, " ").slice(0, 150)
                    )}${step.body_template.length > 150 ? "…" : ""}</div>
                  </div>
                </div>`
              )
              .join("")}
          </section>`
        )
        .join("")}</div>`;
  }

  function integrationCopy(name, item) {
    const details = {
      attio: "Imports demo records and attributes. The connector has no write operation.",
      granola:
        "Imports notes, attendees, demo dates, and template sections when a Granola API key is available.",
      gmail:
        "Disabled. The CRM stores reviewed local drafts; Gmail draft creation comes in the next integration phase.",
      calendar:
        "Imports the existing Command Center calendar cache. Live Google Calendar OAuth comes next.",
    };
    return `<div class="crm-integration">
      <div>
        <h3>${escapeHtml(name[0].toUpperCase() + name.slice(1))}</h3>
        <p>${escapeHtml(details[name] || item.mode)}</p>
      </div>
      <span class="crm-connection ${item.configured ? "on" : "off"}">${
        item.configured ? "Configured" : "Not connected"
      }</span>
    </div>`;
  }

  function renderIntegrations() {
    const lastSyncs = new Map(
      ((state.summary && state.summary.last_syncs) || []).map((sync) => [sync.source, sync])
    );
    const importButtons = [
      ["attio", "Import from Attio", state.integrations.attio?.configured],
      ["granola", "Import from Granola", state.integrations.granola?.configured],
      ["calendar-cache", "Import calendar cache", true],
    ];
    byId("crmView").innerHTML = `
      <div class="crm-warning">Imports copy data into this local CRM. They do not modify Attio, Granola, Gmail, or Google Calendar.</div>
      <div class="crm-integration-grid">
        ${Object.entries(state.integrations)
          .map(([name, item]) => integrationCopy(name, item))
          .join("")}
      </div>
      <section class="crm-section">
        <div class="crm-section-head"><h3>Run an import</h3><span>Safe to repeat</span></div>
        <div class="crm-actions">
          ${importButtons
            .map(
              ([source, label, enabled]) =>
                `<button class="crm-button secondary" data-import="${source}" ${
                  enabled ? "" : "disabled"
                }>${escapeHtml(label)}</button>`
            )
            .join("")}
        </div>
      </section>
      <section class="crm-section">
        <div class="crm-section-head"><h3>Last import results</h3></div>
        ${
          lastSyncs.size
            ? `<div class="crm-table-wrap"><table class="crm-table" style="min-width:700px">
              <thead><tr><th>Source</th><th>Status</th><th>Imported</th><th>Skipped</th><th>Finished</th></tr></thead>
              <tbody>${[...lastSyncs.entries()]
                .map(
                  ([source, sync]) => `<tr>
                    <td class="primary-cell">${escapeHtml(source)}</td>
                    <td>${escapeHtml(sync.status)}</td>
                    <td>${Number(sync.imported_count || 0)}</td>
                    <td>${Number(sync.skipped_count || 0)}</td>
                    <td>${escapeHtml(formatDate(sync.finished_at, true))}</td>
                  </tr>`
                )
                .join("")}</tbody>
            </table></div>`
            : '<div class="crm-empty">No imports have run in this database.</div>'
        }
      </section>`;
  }

  function optionList(values, selected) {
    return values
      .map(
        (value) =>
          `<option value="${escapeHtml(value)}" ${value === selected ? "selected" : ""}>${escapeHtml(
            value
          )}</option>`
      )
      .join("");
  }

  function showDrawer(content) {
    closeDrawer();
    const backdrop = document.createElement("div");
    backdrop.className = "crm-drawer-backdrop";
    backdrop.addEventListener("click", closeDrawer);
    const drawer = document.createElement("aside");
    drawer.className = "crm-drawer";
    drawer.innerHTML = content;
    document.body.append(backdrop, drawer);
    const close = drawer.querySelector("[data-close-drawer]");
    if (close) close.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", escapeDrawer);
  }

  function closeDrawer() {
    document.querySelector(".crm-drawer-backdrop")?.remove();
    document.querySelector(".crm-drawer")?.remove();
    document.removeEventListener("keydown", escapeDrawer);
  }

  function escapeDrawer(event) {
    if (event.key === "Escape") closeDrawer();
  }

  async function openProspect(id) {
    let prospect;
    try {
      prospect = id
        ? await api(`/api/crm/prospects/${encodeURIComponent(id)}`)
        : {
            full_name: "",
            email: "",
            company: "",
            title: "",
            stage: "No Stage",
            priority: "Unqualified",
            firm_type: "Unknown",
            notes: [],
          };
    } catch (error) {
      return toast(error.message, true);
    }
    const isNew = !id;
    showDrawer(`
      <div class="crm-drawer-head">
        <div>
          <h2>${isNew ? "New prospect" : escapeHtml(prospect.full_name)}</h2>
          <p>${isNew ? "Create a local shadow record" : "Edit the local CRM record"}</p>
        </div>
        <button class="crm-icon-button" data-close-drawer aria-label="Close">×</button>
      </div>
      <div class="crm-drawer-body">
        <div class="crm-warning">Changes stay in the Command Center. Attio is not updated.</div>
        <form id="crmProspectForm" class="crm-form-grid">
          <div class="crm-field">
            <label for="crmFullName">Name</label>
            <input id="crmFullName" name="full_name" value="${escapeHtml(
              prospect.full_name
            )}" required />
          </div>
          <div class="crm-field">
            <label for="crmEmail">Email</label>
            <input id="crmEmail" name="email" type="email" value="${escapeHtml(
              prospect.email || ""
            )}" />
          </div>
          <div class="crm-field">
            <label for="crmCompany">Company</label>
            <input id="crmCompany" name="company" value="${escapeHtml(
              prospect.company || ""
            )}" />
          </div>
          <div class="crm-field">
            <label for="crmTitle">Title</label>
            <input id="crmTitle" name="title" value="${escapeHtml(prospect.title || "")}" />
          </div>
          <div class="crm-field">
            <label for="crmStage">Demo stage</label>
            <select id="crmStage" name="stage">${optionList(
              state.summary.stages,
              prospect.stage
            )}</select>
          </div>
          <div class="crm-field">
            <label for="crmPriority">Post-demo priority</label>
            <select id="crmPriority" name="priority">${optionList(
              state.summary.priorities,
              prospect.priority
            )}</select>
          </div>
          <div class="crm-field">
            <label for="crmFirmType">Firm type</label>
            <select id="crmFirmType" name="firm_type">${optionList(
              state.summary.firm_types,
              prospect.firm_type
            )}</select>
          </div>
          <div class="crm-field">
            <label for="crmNextStep">Agreed next step</label>
            <input id="crmNextStep" name="agreed_next_step" value="${escapeHtml(
              prospect.agreed_next_step || ""
            )}" />
          </div>
          <div class="crm-field">
            <label for="crmScheduled">Demo scheduled for</label>
            <input id="crmScheduled" name="demo_scheduled_for" type="datetime-local" value="${escapeHtml(
              datetimeInputValue(prospect.demo_scheduled_for)
            )}" />
          </div>
          <div class="crm-field">
            <label for="crmFollowup">Next follow-up due</label>
            <input id="crmFollowup" name="next_follow_up_due" type="date" value="${escapeHtml(
              dateInputValue(prospect.next_follow_up_due)
            )}" />
          </div>
          <div class="crm-field wide">
            <label for="crmQualification">Qualification reason</label>
            <textarea id="crmQualification" name="qualification_reason">${escapeHtml(
              prospect.qualification_reason || ""
            )}</textarea>
          </div>
          <div class="crm-field wide">
            <label for="crmHook">The one thing that landed</label>
            <textarea id="crmHook" name="unique_hook">${escapeHtml(
              prospect.unique_hook || ""
            )}</textarea>
          </div>
          <div class="crm-field wide">
            <label for="crmScenario">Client scenario</label>
            <textarea id="crmScenario" name="client_scenario">${escapeHtml(
              prospect.client_scenario || ""
            )}</textarea>
          </div>
          <div class="crm-field wide">
            <label for="crmObjections">Objections or blockers</label>
            <textarea id="crmObjections" name="objections">${escapeHtml(
              prospect.objections || ""
            )}</textarea>
          </div>
          <div class="crm-field wide crm-check-field">
            <label><input name="file_requested" type="checkbox" ${
              prospect.file_requested ? "checked" : ""
            } /> Client file requested</label>
          </div>
        </form>
        ${
          !isNew && (prospect.notes || []).length
            ? `<section class="crm-section">
              <div class="crm-section-head"><h3>Granola notes</h3><span>${
                prospect.notes.length
              }</span></div>
              ${prospect.notes
                .map(
                  (note) => `<article class="crm-note">
                    <div class="title">${escapeHtml(note.title)}</div>
                    <div class="date">${escapeHtml(
                      formatDate(note.meeting_started_at, true)
                    )}</div>
                    <div class="summary">${escapeHtml(note.summary || "No summary")}</div>
                  </article>`
                )
                .join("")}
            </section>`
            : ""
        }
      </div>
      <div class="crm-drawer-actions">
        <span class="status">${isNew ? "Local record" : `Source: ${escapeHtml(prospect.source)}`}</span>
        ${
          isNew
            ? ""
            : '<button class="crm-button secondary" id="crmCreateDrafts">Create follow-up drafts</button>'
        }
        <button class="crm-button primary" id="crmSaveProspect">Save</button>
      </div>`);

    byId("crmSaveProspect").addEventListener("click", () => saveProspect(id));
    if (!isNew) {
      byId("crmCreateDrafts").addEventListener("click", () => createDrafts(id));
    }
  }

  function formPayload() {
    const form = byId("crmProspectForm");
    const data = new FormData(form);
    const payload = {};
    for (const [key, value] of data.entries()) payload[key] = value;
    payload.file_requested = Boolean(form.querySelector('[name="file_requested"]').checked);
    return payload;
  }

  async function saveProspect(id) {
    const button = byId("crmSaveProspect");
    button.disabled = true;
    try {
      await api(id ? `/api/crm/prospects/${encodeURIComponent(id)}` : "/api/crm/prospects", {
        method: id ? "PATCH" : "POST",
        body: JSON.stringify(formPayload()),
      });
      closeDrawer();
      await load();
      toast(id ? "Prospect updated locally." : "Prospect added locally.");
    } catch (error) {
      toast(error.message, true);
      button.disabled = false;
    }
  }

  async function createDrafts(prospectId) {
    const button = byId("crmCreateDrafts");
    button.disabled = true;
    try {
      const result = await api("/api/crm/enroll", {
        method: "POST",
        body: JSON.stringify({ prospect_id: prospectId }),
      });
      closeDrawer();
      await load();
      setView("drafts");
      toast(`${result.drafts.length} local drafts created. Nothing was sent.`);
    } catch (error) {
      toast(error.message, true);
      button.disabled = false;
    }
  }

  function openDraft(id) {
    const draft = state.drafts.find((item) => item.id === id);
    if (!draft) return;
    showDrawer(`
      <div class="crm-drawer-head">
        <div>
          <h2>Review follow-up draft</h2>
          <p>${escapeHtml(draft.full_name)} · sequence step ${draft.step_position}</p>
        </div>
        <button class="crm-icon-button" data-close-drawer aria-label="Close">×</button>
      </div>
      <div class="crm-drawer-body">
        <div class="crm-warning">This is a local draft. Marking it ready does not create or send a Gmail message.</div>
        <form id="crmDraftForm" class="crm-form-grid">
          <div class="crm-field wide">
            <label>Recipient</label>
            <input value="${escapeHtml(draft.to_email)}" disabled />
          </div>
          <div class="crm-field wide">
            <label for="crmDraftSubject">Subject</label>
            <input id="crmDraftSubject" name="subject" value="${escapeHtml(draft.subject)}" />
          </div>
          <div class="crm-field wide">
            <label for="crmDraftBody">Message</label>
            <textarea id="crmDraftBody" name="body" style="min-height:360px">${escapeHtml(
              draft.body
            )}</textarea>
          </div>
          <div class="crm-field">
            <label for="crmDraftScheduled">Scheduled for</label>
            <input id="crmDraftScheduled" name="scheduled_for" type="datetime-local" value="${escapeHtml(
              datetimeInputValue(draft.scheduled_for)
            )}" />
          </div>
          <div class="crm-field">
            <label for="crmDraftStatus">Review status</label>
            <select id="crmDraftStatus" name="status">
              ${optionList(
                ["pending_approval", "ready_for_gmail", "skipped"],
                draft.status
              )}
            </select>
          </div>
        </form>
      </div>
      <div class="crm-drawer-actions">
        <span class="status">No delivery connection</span>
        <button class="crm-button primary" id="crmSaveDraft">Save review</button>
      </div>`);
    byId("crmSaveDraft").addEventListener("click", () => saveDraft(id));
  }

  async function saveDraft(id) {
    const form = byId("crmDraftForm");
    const payload = Object.fromEntries(new FormData(form).entries());
    const button = byId("crmSaveDraft");
    button.disabled = true;
    try {
      await api(`/api/crm/drafts/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      closeDrawer();
      await load();
      toast("Draft review saved locally. Nothing was sent.");
    } catch (error) {
      toast(error.message, true);
      button.disabled = false;
    }
  }

  async function runImport(source) {
    const button = document.querySelector(`[data-import="${source}"]`);
    if (button) {
      button.disabled = true;
      button.textContent = "Importing…";
    }
    try {
      const body =
        source === "granola"
          ? {
              created_after: new Date(Date.now() - 180 * 86400000).toISOString(),
            }
          : {};
      const result = await api(`/api/crm/import/${source}`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      await load();
      setView("integrations");
      toast(
        `${result.imported} records imported; ${result.skipped} skipped. External data was not changed.`
      );
    } catch (error) {
      toast(error.message, true);
      render();
    }
  }

  function bindViewActions() {
    document.querySelectorAll("#crmView [data-prospect]").forEach((element) => {
      element.addEventListener("click", () => openProspect(element.dataset.prospect));
    });
    document.querySelectorAll("#crmView [data-draft]").forEach((element) => {
      element.addEventListener("click", () => openDraft(element.dataset.draft));
    });
    document.querySelectorAll("#crmView [data-import]").forEach((element) => {
      element.addEventListener("click", () => runImport(element.dataset.import));
    });
  }

  byId("crmViewTabs").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.view));
  });
  byId("crmSync").addEventListener("click", () => setView("integrations"));
  byId("crmNew").addEventListener("click", () => openProspect(null));

  const search = byId("globalSearch");
  search.addEventListener("input", () => {
    state.search = search.value;
    const crmTab = document.querySelector('.tab[data-tab="crm"]');
    if (crmTab && !crmTab.classList.contains("active")) crmTab.click();
    if (state.view === "sequences" || state.view === "integrations") setView("prospects");
    else render();
  });

  load();
})();
