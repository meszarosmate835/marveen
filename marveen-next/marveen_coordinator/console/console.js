"use strict";

const element = (id) => document.getElementById(id);
const errorStatuses = new Set(["timeout", "error", "interrupted", "too_large", "invalid_output"]);
let credential = "";
let passwordLogin = false;
let tools = [];

function status(message, kind = "error") {
  element("status").textContent = message;
  element("status").dataset.kind = kind;
}

async function request(path, token) {
  return fetch(path, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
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
  await Promise.all([loadIntegration("billingo", token), loadIntegration("drive", token)]);
  element("workspace").hidden = false;
  element("session").hidden = false;
  element("signin").hidden = true;
}

function disconnect() {
  credential = "";
  tools = [];
  element("search").value = "";
  element("token").value = "";
  element("password").value = "";
  element("tenant").textContent = "";
  element("catalog").replaceChildren();
  element("events").replaceChildren();
  element("billingo").hidden = true;
  element("billingo-key").value = "";
  element("billingo-message").textContent = "";
  element("drive").hidden = true;
  element("drive-key").value = "";
  element("drive-message").textContent = "";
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
async function submitPassword(event) {
  event.preventDefault();
  const button = element("password-connect");
  const password = element("password").value;
  element("password").value = "";
  button.disabled = true;
  try {
    const response = await fetch("/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: element("username").value, password }),
      redirect: "error",
    });
    if (!response.ok) throw new Error((await response.json()).error);
    await load("");
    status("");
  } catch (error) {
    status(error instanceof TypeError ? "The coordinator is unavailable." : error.message);
  } finally {
    button.disabled = false;
  }
}

async function endSession() {
  if (passwordLogin) {
    try {
      const response = await fetch("/admin/logout", { method: "POST", redirect: "error" });
      if (!response.ok) throw new Error("Could not sign out.");
    } catch {
      status("Could not sign out.");
      return;
    }
  }
  disconnect();
}

async function initialize() {
  try {
    const response = await fetch("/admin/login", { cache: "no-store" });
    if (!response.ok) throw new Error("Sign-in settings are unavailable.");
    passwordLogin = (await response.json()).password_login;
    element("login").hidden = passwordLogin;
    element("password-login").hidden = !passwordLogin;
    if (passwordLogin) {
      // A returning browser may already have an active session.
      const probe = await request("/admin/catalog", "");
      if (probe.ok) await load("");
    }
  } catch {
    status("Sign-in settings are unavailable.");
  }
}

const integrations = { billingo: "billingo", drive: "google_drive" };

function integrationPath(panel) {
  return `/admin/integrations/${integrations[panel]}`;
}

async function loadIntegration(panel, token) {
  const response = await request(integrationPath(panel), token);
  element(panel).hidden = !response.ok;
  if (!response.ok) return;
  const config = await response.json();
  element(`${panel}-state`).textContent = config.configured
    ? `Configured for ${config.principal}`
    : "No connection configured.";
  const select = element(`${panel}-principal`);
  select.replaceChildren();
  for (const agent of config.agents) select.add(new Option(agent, agent));
  if (config.principal) select.value = config.principal;
  element(`${panel}-form`).hidden = !config.can_edit;
  element(`${panel}-protected`).hidden = config.can_edit;
  element(`${panel}-save`).disabled = config.agents.length === 0;
  element(`${panel}-remove`).hidden = !config.configured;
}

async function changeIntegration(panel, method, payload) {
  const message = element(`${panel}-message`);
  const button = element(`${panel}-${method === "POST" ? "save" : "remove"}`);
  button.disabled = true;
  message.textContent = "";
  try {
    const headers = credential ? { Authorization: `Bearer ${credential}` } : {};
    if (payload) headers["Content-Type"] = "application/json";
    const response = await fetch(integrationPath(panel), {
      method, headers, body: payload ? JSON.stringify(payload) : undefined, redirect: "error",
    });
    if (!response.ok) throw new Error((await response.json()).error);
    await load(credential);
    message.textContent = method === "POST"
      ? "Connection saved. The tools are available on the agent’s MCP catalog."
      : "Connection removed.";
  } catch (error) {
    message.textContent = error instanceof TypeError ? "The coordinator is unavailable." : error.message;
  } finally {
    button.disabled = false;
  }
}

element("billingo-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const apiKey = element("billingo-key");
  const payload = { principal: element("billingo-principal").value, api_key: apiKey.value };
  apiKey.value = "";
  void changeIntegration("billingo", "POST", payload);
});

element("drive-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const key = element("drive-key");
  const file = key.files[0];
  key.value = "";
  if (!file || file.size > 12288) {
    element("drive-message").textContent = "Select a service account or Marveen OAuth JSON file up to 12 KB.";
    return;
  }
  let credentials;
  try {
    credentials = await file.text();
  } catch {
    element("drive-message").textContent = "The key file could not be read.";
    return;
  }
  await changeIntegration("drive", "POST", {
    principal: element("drive-principal").value,
    folder: element("drive-folder").value,
    credentials,
  });
});

for (const panel of Object.keys(integrations)) {
  element(`${panel}-remove`).addEventListener("click", () => void changeIntegration(panel, "DELETE"));
}

element("password-login").addEventListener("submit", submitPassword);
element("disconnect").addEventListener("click", () => void endSession());
void initialize();
element("search").addEventListener("input", renderCatalog);
