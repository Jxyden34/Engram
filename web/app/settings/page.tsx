"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { defaults, useDisplay } from "@/components/DisplayPreferences";
import Icon from "@/components/Icon";
import Topbar from "@/components/Topbar";
import { api, dateText } from "@/lib/api";

const CAPTURE_SCOPES = ["capture:write"];
const OAUTH_SCOPES = ["mcp:use", "memory:read", "document:read", "memory:write", "memory:delete_request"];
const KEY_SCOPES = [
  ["memory:read", "Read and search memories"],
  ["document:read", "Read documents"],
  ["memory:write", "Create and edit memories"],
  ["capture:write", "Submit browser captures"],
  ["mcp:use", "Connect through MCP"],
  ["memory:delete_request", "Request memory deletion"],
  ["metrics:read", "Scrape project metrics"],
] as const;

const sections = [
  ["display", "Display", "settings"],
  ["keys", "API keys", "key"],
  ["clients", "MCP & OAuth", "clients"],
  ["access", "Authorizations", "access"],
] as const;

function DisplaySettings() {
  const prefs = useDisplay();
  const switches = [
    ["showGraph", "Graph preview", "Explore connections on the overview."],
    ["hideRecent", "Hide recent memories", "Keep memory titles off the overview when sharing your screen."],
    ["labels", "Always show graph labels", "Show all names when you open the knowledge graph."],
  ] as const;
  return (
    <div className="displayGrid">
      <div>
        <section className="panel">
          <div className="panelHead">
            <h2>Layout density</h2>
          </div>
          <div className="densityOptions">
            {[false, true].map((compact) => (
              <button
                key={String(compact)}
                type="button"
                disabled={!prefs.loaded}
                aria-pressed={prefs.compact === compact}
                onClick={() => prefs.update({ compact })}
              >
                <span className="densityDemo" aria-hidden="true">
                  {Array.from({ length: compact ? 5 : 3 }, (_, i) => (
                    <i key={i} />
                  ))}
                </span>
                <span>
                  {compact ? "Compact" : "Comfortable"}
                  {prefs.compact === compact && <Icon name="check" />}
                </span>
              </button>
            ))}
          </div>
        </section>
        <section className="panel">
          <div className="panelHead">
            <h2>Overview & graph</h2>
          </div>
          {switches.map(([key, label, hint]) => (
            <label className="choiceRow" key={key}>
              <span>
                <strong>{label}</strong>
                <small>{hint}</small>
              </span>
              <input
                role="switch"
                type="checkbox"
                aria-label={label}
                checked={prefs[key]}
                disabled={!prefs.loaded}
                onChange={(event) => prefs.update({ [key]: event.target.checked })}
              />
            </label>
          ))}
        </section>
        <div className="saveHint">
          <span role="status">
            {prefs.temporary
              ? "Storage unavailable. Changes last until reload."
              : "Saved automatically in this browser."}
          </span>
          <button type="button" onClick={() => prefs.update(defaults)}>
            Reset display
          </button>
        </div>
      </div>
      <section className="panel relatedSettings">
        <div className="panelHead">
          <h2>Workspace</h2>
        </div>
        {(
          [
            ["/projects", "Projects", "Workspace"],
            ["/connectors", "Connectors", "graph"],
            ["/notifications", "Notifications", "bell"],
            ["/system", "Server health", "activity"],
          ] as const
        ).map(([url, name, icon]) => (
          <Link key={url} href={url}>
            <Icon name={icon} />
            {name}
            <Icon name="next" size={15} />
          </Link>
        ))}
      </section>
    </div>
  );
}

export default function SettingsPage() {
  const [section, setSection] = useState<string>("display");
  const [keys, setKeys] = useState<any[]>([]);
  const [oauthClients, setOauthClients] = useState<any[]>([]);
  const [grants, setGrants] = useState<any[]>([]);
  const [oauthSummary, setOauthSummary] = useState<any>(null);
  const [newToken, setNewToken] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [license, setLicense] = useState<any>(null);

  async function load(signal?: AbortSignal) {
    try {
      if (section === "keys") setKeys(await api<any[]>("/api/v1/keys", { signal }));
      if (section === "clients") {
        await Promise.all([
          api<any[]>("/api/v1/oauth/clients", { signal }).then(setOauthClients),
          api("/api/v1/oauth/summary", { signal }).then(setOauthSummary),
        ]);
      }
      if (section === "access") {
        await Promise.all([
          api<any[]>("/api/v1/oauth/grants", { signal }).then(setGrants),
          api("/api/v1/license", { signal }).then(setLicense),
        ]);
      }
    } catch (e: any) {
      if (!signal?.aborted) setError(e.message);
    }
  }

  useEffect(() => {
    const select = () => {
      const hash = window.location.hash.slice(1);
      setSection(sections.find(([id]) => id === hash)?.[0] || (hash.startsWith("gateway-") ? "keys" : "display"));
      setNewToken("");
      setNotice("");
    };
    select();
    window.addEventListener("hashchange", select);
    return () => window.removeEventListener("hashchange", select);
  }, []);

  useEffect(() => {
    setError("");
    const controller = new AbortController();
    if (section !== "display") void load(controller.signal);
    return () => controller.abort();
  }, [section]);

  useEffect(() => {
    if (newToken) document.getElementById("gateway-new-key")?.focus();
  }, [newToken]);

  useEffect(() => {
    if (notice || error) document.getElementById("settings-feedback")?.scrollIntoView({ block: "nearest" });
  }, [notice, error]);

  async function createKey(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const scopes = KEY_SCOPES.map(([scope]) => scope).filter((scope) => form.has(scope));
    setError("");
    setNotice("");
    if (!scopes.length) {
      setError("Select at least one permission for this key.");
      return;
    }
    try {
      const result: any = await api("/api/v1/keys", {
        method: "POST",
        body: JSON.stringify({ name: form.get("name"), scopes }),
      });
      setNewToken(result.token);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function createCaptureKey() {
    try {
      const result: any = await api("/api/v1/keys", {
        method: "POST",
        body: JSON.stringify({ name: "browser-capture", scopes: CAPTURE_SCOPES }),
      });
      setNewToken(result.token);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function revoke(id: string) {
    if (!confirm("Revoke this key? Any connected client using it will immediately lose access.")) return;
    try {
      await api(`/api/v1/keys/${id}`, { method: "DELETE" });
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function rotate(id: string) {
    if (!confirm("Rotate this key? Update its connected clients with the replacement immediately.")) return;
    setError("");
    setNewToken("");
    try {
      const replacement = await api<{ token: string }>(`/api/v1/keys/${id}/rotate`, { method: "POST" });
      setNewToken(replacement.token);
      setNotice("Key rotated. Copy the replacement below.");
      await load();
    } catch (error: any) {
      setError(error.message);
    }
  }

  async function createOAuthClient(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    setNotice("");
    const element = e.currentTarget;
    const form = new FormData(element);
    const redirectUris = String(form.get("redirect_uris") || "")
      .split("\n")
      .map((value) => value.trim())
      .filter(Boolean);
    const allowedScopes = OAUTH_SCOPES.filter((scope) => form.get(`scope:${scope}`));

    try {
      const row: any = await api("/api/v1/oauth/clients", {
        method: "POST",
        body: JSON.stringify({
          client_name: form.get("client_name"),
          redirect_uris: redirectUris,
          allowed_scopes: allowedScopes,
        }),
      });
      setNotice(`OAuth client created: ${row.client_id}`);
      element.reset();
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function revokeOAuthClient(clientId: string) {
    if (!confirm("Disable this OAuth client and revoke all of its access and refresh tokens?")) return;
    try {
      await api(`/api/v1/oauth/clients/${encodeURIComponent(clientId)}`, { method: "DELETE" });
      setNotice("OAuth client revoked.");
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function revokeGrant(id: string) {
    if (!confirm("Revoke this authorization grant and all tokens issued under it?")) return;
    try {
      await api(`/api/v1/oauth/grants/${id}`, { method: "DELETE" });
      setNotice("OAuth grant revoked.");
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div className="settingsPage">
      <Topbar eyebrow="System" title="Settings" />
      <nav className="settingsNav" aria-label="Settings sections">
        {sections.map(([id, name, icon]) => (
          <a href={"#" + id} key={id} aria-current={section === id ? "page" : undefined}>
            <Icon name={icon} />
            {name}
          </a>
        ))}
      </nav>
      {section === "display" ? (
        <DisplaySettings />
      ) : (
        <>
          <div id="settings-feedback">
            {error && (
              <div className="errorBox" role="alert">
                {error}
              </div>
            )}
            {notice && (
              <div className="successBox" role="status">
                {notice}
              </div>
            )}
          </div>
          {section === "keys" && newToken && (
            <div id="gateway-new-key" tabIndex={-1} className="successBox">
              <strong>Save this key now. It appears only once.</strong>
              <code>{newToken}</code>
              <button className="ghostButton" onClick={() => setNewToken("")}>
                Hide key
              </button>
            </div>
          )}
          {section === "keys" && (
            <>
              <section className="panel">
                <div className="panelHead">
                  <h2>Project API credentials</h2>
                  <span className="meta">{keys.filter((k) => !k.revoked_at).length} active</span>
                </div>
                <div className="tableWrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Prefix</th>
                        <th>Scopes</th>
                        <th>Last used</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {keys.map((k) => (
                        <tr key={k.id}>
                          <td>
                            <strong>{k.name}</strong>
                            {k.revoked_at && <div className="meta">revoked {dateText(k.revoked_at)}</div>}
                          </td>
                          <td>
                            <span className="kbd">{k.key_prefix}…</span>
                          </td>
                          <td data-field="Scopes" className="meta">
                            {k.scopes.join(", ")}
                          </td>
                          <td data-field="Last used" className="meta">
                            {dateText(k.last_used_at)}
                          </td>
                          <td>
                            {!k.revoked_at && (
                              <div className="row">
                                <button className="ghostButton" onClick={() => rotate(k.id)}>
                                  Rotate
                                </button>
                                <button className="dangerButton" onClick={() => revoke(k.id)}>
                                  Revoke
                                </button>
                              </div>
                            )}
                          </td>
                        </tr>
                      ))}
                      {!keys.length && (
                        <tr>
                          <td colSpan={5} className="meta">
                            No API keys yet.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
              <div className="displayGrid">
                <section className="panel">
                  <div className="panelHead">
                    <h2>Project API key</h2>
                  </div>
                  <p className="meta">
                    Give a script, dashboard, or home automation client the permissions it needs in the selected
                    project.
                  </p>
                  <form className="formGrid" onSubmit={createKey} style={{ marginTop: 18 }}>
                    <div className="field full">
                      <label htmlFor="gateway-key-name">Key name</label>
                      <input
                        className="input"
                        id="gateway-key-name"
                        name="name"
                        placeholder="e.g. automation-script"
                        maxLength={120}
                        required
                      />
                    </div>
                    <fieldset className="field full">
                      <legend>Permissions</legend>
                      {KEY_SCOPES.map(([scope, label]) => (
                        <label className="check" key={scope}>
                          <input type="checkbox" name={scope} defaultChecked={scope === "memory:read"} /> {label}
                        </label>
                      ))}
                    </fieldset>
                    <div className="field full">
                      <button className="button primary">Generate key</button>
                    </div>
                  </form>
                </section>
                <section className="panel">
                  <div className="panelHead">
                    <h2>Browser Capture</h2>
                    <span className="badge">write-only</span>
                  </div>
                  <p className="meta">Generate a key that can only send captures into Engram.</p>
                  <button className="button primary" onClick={createCaptureKey}>
                    Generate capture key
                  </button>
                  <div className="meta" style={{ marginTop: 12 }}>
                    Scope
                  </div>
                  <div className="codeBlock">capture:write</div>
                </section>
              </div>
            </>
          )}
          {section === "clients" && (
            <>
              <section className="panel">
                <div className="panelHead">
                  <div>
                    <h2>MCP OAuth</h2>
                    <div className="meta">Recommended for interactive AI clients.</div>
                  </div>
                  <span className="badge ready">PKCE</span>
                </div>

                <div className="meta">MCP resource</div>
                <div className="codeBlock">{oauthSummary?.resource || "Loading…"}</div>

                <div className="meta" style={{ marginTop: 12 }}>
                  Protected Resource Metadata
                </div>
                <div className="codeBlock">{oauthSummary?.resource_metadata || "Loading…"}</div>

                <div className="meta" style={{ marginTop: 12 }}>
                  Authorization Server Metadata
                </div>
                <div className="codeBlock">{oauthSummary?.oauth_metadata || "Loading…"}</div>

                <div className="row" style={{ marginTop: 14, flexWrap: "wrap" }}>
                  <span className="badge">{oauthSummary?.access_token_minutes ?? "?"}m access tokens</span>
                  <span className="badge">{oauthSummary?.refresh_token_days ?? "?"}d refresh tokens</span>
                  <span className="badge">{oauthSummary?.cimd_supported ? "CIMD" : "no CIMD"}</span>
                  <span className="badge">{oauthSummary?.dcr_enabled ? "DCR fallback" : "DCR off"}</span>
                </div>
              </section>
              <section className="panel">
                <div className="panelHead">
                  <div>
                    <h2>Pre-register OAuth client</h2>
                    <div className="meta">
                      Useful when an MCP client does not publish a Client ID Metadata Document.
                    </div>
                  </div>
                </div>

                <form className="formGrid" onSubmit={createOAuthClient}>
                  <div className="field">
                    <label htmlFor="client-name">Client name</label>
                    <input
                      className="input"
                      id="client-name"
                      name="client_name"
                      placeholder="Claude Desktop / ChatGPT / local client"
                      required
                    />
                  </div>

                  <div className="field">
                    <label htmlFor="redirect-uris">Redirect URIs</label>
                    <textarea
                      className="input"
                      id="redirect-uris"
                      name="redirect_uris"
                      rows={4}
                      placeholder={"http://127.0.0.1:3000/callback\nhttps://client.example.com/oauth/callback"}
                      required
                    />
                  </div>

                  <fieldset className="field full">
                    <legend>Allowed scopes</legend>
                    <div className="row" style={{ flexWrap: "wrap" }}>
                      {OAUTH_SCOPES.map((scope) => (
                        <label className="check" key={scope}>
                          <input
                            type="checkbox"
                            name={`scope:${scope}`}
                            defaultChecked={["mcp:use", "memory:read", "document:read"].includes(scope)}
                          />
                          {scope}
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  <div className="field full">
                    <button className="button primary">Create OAuth client</button>
                  </div>
                </form>
              </section>

              <section className="panel">
                <div className="panelHead">
                  <h2>OAuth clients</h2>
                  <span className="meta">{oauthClients.filter((c) => c.is_active).length} active</span>
                </div>

                <div className="tableWrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Client</th>
                        <th>Type</th>
                        <th>Scopes</th>
                        <th>Tokens</th>
                        <th>Last used</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {oauthClients.map((client) => (
                        <tr key={client.client_id}>
                          <td>
                            <strong>{client.client_name}</strong>
                            <div className="meta" style={{ maxWidth: 330, overflowWrap: "anywhere" }}>
                              {client.client_id}
                            </div>
                            {!client.is_active && <div className="meta">revoked</div>}
                          </td>
                          <td>
                            <span className="badge">{client.registration_type}</span>
                          </td>
                          <td data-field="Scopes" className="meta">
                            {client.allowed_scopes.join(", ")}
                          </td>
                          <td data-field="Tokens" className="meta">
                            {client.active_access_tokens} access / {client.active_refresh_tokens} refresh
                          </td>
                          <td data-field="Last used" className="meta">
                            {dateText(client.token_last_used_at || client.last_used_at)}
                          </td>
                          <td>
                            {client.is_active && (
                              <button className="dangerButton" onClick={() => revokeOAuthClient(client.client_id)}>
                                Revoke
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {!oauthClients.length && (
                        <tr>
                          <td colSpan={6} className="meta">
                            No OAuth clients have connected yet.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
              <section className="panel">
                <div className="panelHead">
                  <h2>Remote MCP</h2>
                  <span className="badge ready">OAuth preferred</span>
                </div>
                <div className="meta">Endpoint</div>
                <div className="codeBlock">{oauthSummary?.resource || "https://YOUR-HOST/mcp"}</div>
                <p className="meta" style={{ marginTop: 12 }}>
                  Modern MCP clients can discover OAuth automatically from the protected resource metadata. Legacy
                  Bearer API keys still work.
                </p>
              </section>
            </>
          )}
          {section === "access" && (
            <>
              <section className="panel">
                <div className="panelHead">
                  <h2>Authorized clients</h2>
                  <span className="meta">{grants.filter((g) => !g.revoked_at).length} active grants</span>
                </div>
                <div className="tableWrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Client</th>
                        <th>User</th>
                        <th>Scopes</th>
                        <th>Authorized</th>
                        <th>Tokens</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {grants.map((grant) => (
                        <tr key={grant.id}>
                          <td>
                            <strong>{grant.client_name}</strong>
                            <div className="meta">{grant.registration_type}</div>
                          </td>
                          <td data-field="User">{grant.username}</td>
                          <td data-field="Scopes" className="meta">
                            {grant.scopes.join(", ")}
                          </td>
                          <td data-field="Authorized" className="meta">
                            {dateText(grant.authorized_at)}
                          </td>
                          <td data-field="Tokens" className="meta">
                            {grant.active_access_tokens} access / {grant.active_refresh_tokens} refresh
                          </td>
                          <td>
                            {!grant.revoked_at && (
                              <button className="dangerButton" onClick={() => revokeGrant(grant.id)}>
                                Revoke grant
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {!grants.length && (
                        <tr>
                          <td colSpan={6} className="meta">
                            No clients have been authorized yet.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
              {license && (
                <section className="panel">
                  <div className="panelHead">
                    <h2>Licence</h2>
                    <span className="badge">
                      {license.edition} / {license.state}
                    </span>
                  </div>
                  <p>Manage your edition and activation key.</p>
                  <a className="button" href="/licence">
                    Open Licence
                  </a>
                </section>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
