// Zero-dependency Node.js HTTP server mounting the synthesized Inhabit module.
// Run: node examples/web_api/server.mjs

import http from "node:http";
import crypto from "node:crypto";
import { createModule } from "./support_api.mjs";

const tickets = new Map();
const auditLog = [];

const checkToken = (header) =>
  typeof header === "string" && header === "Bearer demo-admin-token";

const api = createModule({
  verifyCreateJwt: (header) =>
    checkToken(header)
      ? { tag: "Authenticated", value: { __linear: "CreateAuth" } }
      : { tag: "Error", value: "Missing or invalid Bearer token" },

  verifyResolveJwt: (header) =>
    checkToken(header)
      ? { tag: "Authenticated", value: { __linear: "ResolveAuth" } }
      : { tag: "Error", value: "Missing or invalid Bearer token" },

  insertDraft: (tenant, draft) => {
    const id = `tkt_${crypto.randomUUID().slice(0, 8)}`;
    const record = { id, tenant, summary: draft.summary, customerEmail: draft.customerEmail, status: "open" };
    tickets.set(id, record);
    return { tag: "Saved", value: { __linear: "TicketCreated", id } };
  },

  sendAck: (email, created) => {
    const record = tickets.get(created.id);
    return { id: record.id, tenant: record.tenant, summary: record.summary, status: record.status };
  },

  writeAudit: (ticketId, agent, note) => {
    const entry = { ticketId, agent, note, at: new Date().toISOString() };
    auditLog.push(entry);
    return { __linear: "AuditWritten", entry };
  },

  markClosed: (ticketId, agent, note) => {
    const existing = tickets.get(ticketId);
    if (existing) existing.status = "closed";
    return { id: ticketId, agent, note, status: "closed" };
  },
});

const readJson = (req) =>
  new Promise((resolve, reject) => {
    let body = "";
    req.on("data", (chunk) => (body += chunk));
    req.on("end", () => {
      try {
        resolve(body ? JSON.parse(body) : {});
      } catch (err) {
        reject(err);
      }
    });
  });

const send = (res, status, payload) => {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(JSON.stringify(payload, null, 2));
};

export function createServer() {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url || "/", "http://localhost");
    try {
      if (req.method === "GET" && url.pathname === "/health") {
        return send(res, 200, { status: "ok" });
      }
      if (req.method === "GET" && url.pathname === "/tickets") {
        return send(res, 200, {
          tickets: [...tickets.values()],
          auditLog,
        });
      }
      if (req.method === "POST" && url.pathname === "/tickets") {
        const body = await readJson(req);
        const out = api.createTicket(
          req.headers.authorization || "",
          body.tenant || "tenant_default",
          body.draft || { summary: "Untitled", customerEmail: "user@example.com" },
          { __linear: "CreateRequest" }
        );
        return send(res, out.tag === "Ok" ? 201 : 401, out);
      }
      const match = url.pathname.match(/^\/tickets\/([^/]+)\/resolve$/);
      if (req.method === "POST" && match) {
        const body = await readJson(req);
        const ticketId = match[1];
        const out = api.resolveTicket(
          req.headers.authorization || "",
          ticketId,
          body.agent || "agent_1",
          body.note || "Resolved",
          { __linear: "ResolveRequest" }
        );
        return send(res, out.tag === "Resolved" ? 200 : 401, out);
      }
      return send(res, 404, { error: "Not found" });
    } catch (err) {
      return send(res, 400, { error: String(err.message || err) });
    }
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 3000);
  createServer().listen(port, () => {
    console.log(`Inhabit Support API listening on http://localhost:${port}`);
  });
}
