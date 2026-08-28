const state = { config: null, workflow: null };

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? "")
  .replaceAll("&", "&amp;")
  .replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;")
  .replaceAll("'", "&#039;");

function uniqueLabel() {
  const now = new Date();
  const stamp = [now.getUTCMonth() + 1, now.getUTCDate(), now.getUTCHours(), now.getUTCMinutes()]
    .map((part) => String(part).padStart(2, "0")).join("");
  const suffix = Math.random().toString(36).slice(2, 6);
  return `assuredomain-${stamp}-${suffix}`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try { detail = (await response.json()).detail || detail; } catch (_) { /* no-op */ }
    throw new Error(detail.replaceAll("_", " "));
  }
  return response.json();
}

function toast(message, error = false) {
  const node = $("toast");
  node.textContent = message;
  node.className = `toast show${error ? " error" : ""}`;
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => { node.className = "toast"; }, 4200);
}

function setBusy(button, busy, label) {
  button.disabled = busy;
  button.classList.toggle("loading", busy);
  if (label) button.querySelector("span") ? button.querySelector("span").textContent = label : button.textContent = label;
}

function formatMoney(value) {
  return value === null || value === undefined ? "—" : `$${Number(value).toFixed(2)}`;
}

function compact(value) {
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "object" && value !== null) return JSON.stringify(value);
  return String(value);
}

function renderConfig() {
  const config = state.config;
  const live = config.mode === "sandbox";
  $("provider-badge").textContent = live ? "● name.com Sandbox live" : "● Fixture demo";
  $("write-badge").textContent = config.writes_enabled ? "Writes gated" : "Writes disabled";
  $("write-badge").style.color = config.writes_enabled ? "var(--orange)" : "var(--muted)";
}

function renderSteps(status) {
  const nodes = [...document.querySelectorAll(".workflow-step")];
  nodes.forEach((node) => node.classList.remove("complete", "active"));
  const index = status === "verified" ? 4 : status === "approved" ? 3 : 2;
  nodes.forEach((node, i) => {
    if (i < index) node.classList.add("complete");
    if (i === index && index < 4) node.classList.add("active");
  });
  nodes[0].querySelector("small").textContent = "Effective + sourced";
  nodes[1].querySelector("small").textContent = "Hash locked";
  nodes[2].querySelector("small").textContent = status === "awaiting_approval" ? "Decision required" : "Decision recorded";
  nodes[3].querySelector("small").textContent = status === "verified" ? "Read-back passed" : status === "approved" ? "Ready" : "Blocked";
}

function renderCandidates(workflow) {
  $("candidate-count").textContent = `${workflow.candidates.length} exact results`;
  $("candidate-grid").innerHTML = workflow.candidates.map((item) => {
    const selected = item.domain_name === workflow.plan.domain_name;
    const available = item.availability === "available";
    return `<article class="candidate ${selected ? "selected" : ""} ${available ? "" : "unavailable"}">
      <strong>${escapeHtml(item.domain_name)}</strong>
      <span class="availability">${available ? "● Available" : "○ Unavailable"}${item.premium ? " · Premium" : ""}</span>
      <div class="candidate-prices">
        <div><span>Registration</span><b>${formatMoney(item.purchase_price)}</b></div>
        <div><span>Renewal</span><b>${formatMoney(item.renewal_price)}</b></div>
      </div>
    </article>`;
  }).join("");
}

function renderFacts(workflow) {
  $("facts-grid").innerHTML = workflow.facts.map((fact) => `<article class="fact">
    <span>${escapeHtml(fact.fact_key)} · v${fact.version}</span>
    <strong>${escapeHtml(compact(fact.value))}</strong>
    <code title="${escapeHtml(fact.source_refs[0])}">${escapeHtml(fact.source_refs[0])}</code>
  </article>`).join("");
}

function renderPlan(workflow) {
  const plan = workflow.plan;
  const dns = plan.dns_records[0];
  $("plan-summary").innerHTML = `
    <div><span>Domain</span><strong>${escapeHtml(plan.domain_name)}</strong></div>
    <div><span>Owner</span><strong>${escapeHtml(plan.service_owner)}</strong></div>
    <div><span>Environment</span><strong>${escapeHtml(plan.environment)}</strong></div>
    <div><span>DNS action</span><strong>${escapeHtml(dns.type || dns.record_type)} ${escapeHtml(dns.host)} → ${escapeHtml(dns.answer)}</strong></div>`;
  $("plan-hash").textContent = plan.plan_hash;
  $("confirmation-phrase").textContent = workflow.execution.confirmation_phrase;
  $("execution-confirmation").placeholder = workflow.execution.confirmation_phrase;
}

function renderDecision(workflow) {
  const approved = Boolean(workflow.approval);
  const result = $("decision-result");
  result.classList.toggle("approved", approved);
  result.textContent = approved
    ? `Approved by ${workflow.approval.approved_by} · hash matched`
    : "No decision recorded";
  $("approve-button").disabled = approved || workflow.status === "verified";
  $("approved-by").disabled = approved;
  const writesEnabled = workflow.execution.writes_enabled;
  $("execute-button").disabled = !approved || !writesEnabled || workflow.status === "verified";
  $("execution-key-label").classList.toggle("hidden", !workflow.execution.requires_execution_key);
  $("execution-copy").textContent = workflow.status === "verified"
    ? "Execution completed and DNS state was read back successfully."
    : !writesEnabled
      ? "Live discovery is active; Sandbox writes are disabled by server policy."
      : approved
        ? "Approval matched. Type the exact phrase to execute and verify the plan."
        : "Execution remains blocked until the plan is approved.";
}

function renderReceipt(workflow) {
  const card = $("receipt-card");
  if (!workflow.receipt) { card.classList.add("hidden"); return; }
  card.classList.remove("hidden");
  const receipt = workflow.receipt;
  $("receipt-grid").innerHTML = `
    <div><span>Domain</span><strong>${escapeHtml(receipt.domain.domain_name)}</strong></div>
    <div><span>Provider receipt</span><strong>${escapeHtml(receipt.domain.external_id)}</strong></div>
    <div><span>DNS records</span><strong>${receipt.dns_records.length} verified</strong></div>
    <div><span>Completed</span><strong>${new Date(receipt.completed_at).toLocaleString()}</strong></div>`;
}

function renderLedger(workflow) {
  $("ledger-status").textContent = workflow.audit_chain_valid ? "✓ Valid chain" : "✕ Invalid chain";
  $("ledger-status").style.color = workflow.audit_chain_valid ? "var(--mint)" : "var(--danger)";
  $("ledger").innerHTML = workflow.audit_events.map((event) => `<div class="event">
    <span class="event-number">#${String(event.sequence).padStart(2, "0")}</span>
    <div><strong>${escapeHtml(event.event_type.replaceAll("_", " "))}</strong><small>${new Date(event.occurred_at).toLocaleString()}</small></div>
    <code>${escapeHtml(event.event_hash.slice(0, 12))}…</code>
  </div>`).join("");
}

function renderWorkflow() {
  const workflow = state.workflow;
  if (!workflow) return;
  $("empty-state").classList.add("hidden");
  $("workflow-content").classList.remove("hidden");
  $("workflow-title").textContent = workflow.plan.domain_name;
  const status = $("status-pill");
  status.textContent = workflow.status.replaceAll("_", " ");
  status.className = `status-pill ${workflow.status === "verified" ? "status-verified" : workflow.status === "approved" ? "status-approved" : "status-review"}`;
  renderSteps(workflow.status);
  renderCandidates(workflow);
  renderFacts(workflow);
  renderPlan(workflow);
  renderDecision(workflow);
  renderReceipt(workflow);
  renderLedger(workflow);
}

async function createWorkflow(event) {
  event.preventDefault();
  const button = $("create-button");
  setBusy(button, true, "Querying name.com…");
  try {
    const payload = {
      label: $("label").value,
      tlds: $("tlds").value.split(",").map((value) => value.trim()).filter(Boolean),
      service_owner: $("service-owner").value,
      environment: $("environment").value,
      endpoint_ipv4: $("endpoint-ip").value,
      dns_ttl: Number($("dns-ttl").value),
      service_catalog_ref: $("catalog-ref").value,
      deployment_ref: $("deployment-ref").value,
      facts_confirmed: $("facts-confirmed").checked,
    };
    state.workflow = await api("/api/workflows", { method: "POST", body: JSON.stringify(payload) });
    renderWorkflow();
    toast("Governed plan created. Writes remain blocked pending review.");
  } catch (error) {
    toast(error.message, true);
  } finally {
    setBusy(button, false, "Discover & build plan");
  }
}

async function approvePlan() {
  const button = $("approve-button");
  button.disabled = true;
  try {
    const workflow = state.workflow;
    state.workflow = await api(`/api/workflows/${workflow.workflow_id}/approve`, {
      method: "POST",
      body: JSON.stringify({ plan_hash: workflow.plan.plan_hash, approved_by: $("approved-by").value }),
    });
    renderWorkflow();
    toast("Approval recorded against the exact immutable plan hash.");
  } catch (error) {
    button.disabled = false;
    toast(error.message, true);
  }
}

async function executePlan() {
  const button = $("execute-button");
  button.disabled = true;
  button.textContent = "Executing through name.com…";
  try {
    const workflow = state.workflow;
    state.workflow = await api(`/api/workflows/${workflow.workflow_id}/execute`, {
      method: "POST",
      body: JSON.stringify({
        plan_hash: workflow.plan.plan_hash,
        confirmation: $("execution-confirmation").value,
        execution_key: $("execution-key").value,
      }),
    });
    renderWorkflow();
    toast("Provisioning verified. Audit chain extended successfully.");
  } catch (error) {
    button.disabled = false;
    toast(error.message, true);
  } finally {
    button.textContent = "Execute & verify";
  }
}

async function init() {
  $("label").value = uniqueLabel();
  $("launch-form").addEventListener("submit", createWorkflow);
  $("approve-button").addEventListener("click", approvePlan);
  $("execute-button").addEventListener("click", executePlan);
  try {
    state.config = await api("/api/config");
    renderConfig();
  } catch (error) {
    toast(`Runtime unavailable: ${error.message}`, true);
  }
}

init();
