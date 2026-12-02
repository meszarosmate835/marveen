"use strict";

const element = (id) => document.getElementById(id);
const errorStatuses = new Set(["timeout", "error", "interrupted", "too_large", "invalid_output"]);
let credential = "";
let tools = [];

function status(message, kind = "error") {
  element("status").textContent = message;
  element("status").dataset.kind = kind;
}

async function request(path, token) {
  return fetch(path, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
    redirect: "error",
  });
}

function renderCatalog() {
  const filter = element("search").value.trim().toLowerCase();
  const catalog = element("catalog");
  catalog.replaceChildren();
  for (const tool of tools) {
    if (!`${tool.name} ${tool.integration} ${tool.description}`.toLowerCase().includes(filter)) continue;
    const node = element("tool-template").content.cloneNode(true);
    node.querySelector(".tool-name").textContent = tool.name;
    node.querySelector(".tool-meta").textContent = `${tool.integration} · ${tool.risk} · ${tool.enabled ? "Enabled" : "Disabled"}`;
    node.querySelector(".tool-description").textContent = tool.description;
    node.querySelector(".input-schema").textContent = JSON.stringify(tool.input_schema, null, 2);
    node.querySelector(".output-schema").textContent = JSON.stringify(tool.output_schema, null, 2);
    catalog.append(node);
  }
  element("catalog-empty").hidden = catalog.childElementCount > 0;
}

function renderAudit(events) {
  element("audit").hidden = events === null;
  element("errors").textContent = events ? events.filter((event) => errorStatuses.has(event.status)).length : "—";
  const list = element("events");
  list.replaceChildren();
  for (const event of events ?? []) {
    const row = list.insertRow();
    const columns = [
      new Date(event.recorded_at).toLocaleString(), event.tool, event.caller, event.status,
      `${event.duration_ms} ms`, event.correlation_id,
    ];
    for (const value of columns) row.insertCell().textContent = value;
  }
  element("audit-empty").hidden = list.childElementCount > 0;
  element("audit-table").hidden = list.childElementCount === 0;
}

async function load(token) {
  const catalogResponse = await request("/admin/catalog", token);
  if (catalogResponse.status === 401) throw new Error("The management token was rejected.");
  if (catalogResponse.status === 403) throw new Error("This token does not have management access.");
  if (!catalogResponse.ok) throw new Error("The catalog could not be loaded.");
  const catalog = await catalogResponse.json();
  const auditResponse = await request("/admin/audit", token);
  if (![200, 403].includes(auditResponse.status)) throw new Error("The audit request failed.");
  const events = auditResponse.ok ? (await auditResponse.json()).events : null;

  credential = token;
  tools = catalog.tools;
  element("tenant").textContent = catalog.tenant;
  element("integrations").textContent = catalog.integrations.length;
  element("tools").textContent = tools.filter((tool) => tool.enabled).length;
  renderCatalog();
  renderAudit(events);
  element("workspace").hidden = false;
  element("session").hidden = false;
  element("signin").hidden = true;
}

function disconnect() {
  credential = "";
  tools = [];
  element("search").value = "";
  element("token").value = "";
  element("tenant").textContent = "";
  element("catalog").replaceChildren();
  element("events").replaceChildren();
  element("workspace").hidden = true;
  element("session").hidden = true;
  element("signin").hidden = false;
  status("");
}

async function connect(token, button, success) {
  button.disabled = true;
  element("disconnect").disabled = true;
  status("");
  try {
    await load(token);
    status(success, "success");
  } catch (error) {
    disconnect();
    status(error instanceof TypeError ? "The coordinator is unavailable." : error.message);
  } finally {
    button.disabled = false;
    element("disconnect").disabled = false;
  }
}

element("login").addEventListener("submit", (event) => {
  event.preventDefault();
  const token = element("token").value.trim();
  element("token").value = "";
  void connect(token, element("connect"), "");
});
element("refresh").addEventListener("click", () => void connect(credential, element("refresh"), "Coordinator data refreshed."));
element("disconnect").addEventListener("click", disconnect);
element("search").addEventListener("input", renderCatalog);
