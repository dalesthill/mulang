// Zero-dependency Node.js HTTP server for the Mulang Stripe-like Billing API.
// Run: node examples/billing_api/server.mjs

import http from "node:http";
import crypto from "node:crypto";
import { createModule } from "./billing.mjs";

const charges = new Map();
const refunds = new Map();
const subscriptions = new Map();
const ledger = [];
const seenIdempKeys = new Set();

const api = createModule({
  screenFraud: (req) => {
    if (req.amount > 1_000_000) {
      return { tag: "Failed", value: "Risk check declined: amount exceeds $10,000 limit" };
    }
    return { tag: "Cleared", value: { __linear: "RiskCleared" } };
  },

  authorizeCard: (req) => {
    if (req.card === "tok_declined") {
      return { tag: "Failed", value: "Card declined by issuer" };
    }
    return { tag: "Authorized", value: { __linear: "CardAuthorized", authCode: "auth_ok" } };
  },

  captureFunds: (customer, amount) => {
    const id = `ch_${crypto.randomUUID().slice(0, 8)}`;
    return { tag: "Captured", value: { __linear: "FundsCaptured", id, customer, amount } };
  },

  postChargeLed: (customer, amount, cap) => {
    const ledgerRef = `led_${ledger.length + 1}`;
    ledger.push({ ref: ledgerRef, type: "charge", chargeId: cap.id, customer, amount, at: new Date().toISOString() });
    const receipt = { id: cap.id, customer, amount, ledger: ledgerRef, status: "succeeded" };
    charges.set(cap.id, receipt);
    return receipt;
  },

  verifyRefund: (chargeId, amount) => {
    const orig = charges.get(chargeId);
    if (!orig) return { tag: "Failed", value: `Charge '${chargeId}' not found` };
    if (amount > orig.amount) return { tag: "Failed", value: "Refund amount exceeds original charge" };
    return { tag: "Approved", value: { __linear: "RefundAuthorized" } };
  },

  reverseFunds: (chargeId, amount) => ({ __linear: "FundsReversed", chargeId, amount }),

  postRefundLed: (chargeId, amount) => {
    const id = `re_${crypto.randomUUID().slice(0, 8)}`;
    const ledgerRef = `led_${ledger.length + 1}`;
    ledger.push({ ref: ledgerRef, type: "refund", refundId: id, original: chargeId, amount: -amount, at: new Date().toISOString() });
    const receipt = { id, original: chargeId, amount, ledger: ledgerRef, status: "refunded" };
    refunds.set(id, receipt);
    return receipt;
  },

  verifyCustomer: (customer, email) => {
    if (!email || !email.includes("@")) return { tag: "Failed", value: "Invalid email address" };
    return { tag: "Verified", value: { __linear: "CustomerVerified" } };
  },

  startRecurring: (customer, plan) => {
    const firstCharge = `ch_${crypto.randomUUID().slice(0, 8)}`;
    const sub = { id: `sub_${crypto.randomUUID().slice(0, 8)}`, customer, plan, firstCharge, status: "active" };
    subscriptions.set(sub.id, sub);
    return sub;
  },
});

const readJson = (req) =>
  new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (c) => (raw += c));
    req.on("end", () => {
      try { resolve(raw ? JSON.parse(raw) : {}); } catch (e) { reject(e); }
    });
  });

const send = (res, status, data) => {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(JSON.stringify(data, null, 2));
};

function checkIdempotency(req, res) {
  const key = req.headers["idempotency-key"];
  if (!key) {
    send(res, 400, { error: "Missing Idempotency-Key header" });
    return null;
  }
  if (seenIdempKeys.has(key)) {
    send(res, 409, { error: `Duplicate Idempotency-Key '${key}' rejected` });
    return null;
  }
  seenIdempKeys.add(key);
  return key;
}

export function createServer() {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url || "/", "http://localhost");
    try {
      if (req.method === "GET" && url.pathname === "/v1/ledger") {
        return send(res, 200, {
          charges: [...charges.values()],
          refunds: [...refunds.values()],
          subscriptions: [...subscriptions.values()],
          ledger,
        });
      }
      if (req.method === "POST" && url.pathname === "/v1/charges") {
        if (!checkIdempotency(req, res)) return;
        const body = await readJson(req);
        const out = api.createCharge(
          {
            customer: body.customer || "cus_demo",
            amount: Number(body.amount || 0),
            currency: body.currency || "usd",
            card: body.card || "tok_visa",
          },
          { __linear: "ChargeIdempKey" }
        );
        return send(res, out.tag === "Succeeded" ? 201 : 402, out);
      }
      if (req.method === "POST" && url.pathname === "/v1/refunds") {
        if (!checkIdempotency(req, res)) return;
        const body = await readJson(req);
        const out = api.issueRefund(
          body.chargeId || "",
          Number(body.amount || 0),
          { __linear: "RefundIdempKey" }
        );
        return send(res, out.tag === "Refunded" ? 201 : 400, out);
      }
      if (req.method === "POST" && url.pathname === "/v1/subscriptions") {
        if (!checkIdempotency(req, res)) return;
        const body = await readJson(req);
        const out = api.createSubscription(
          body.customer || "cus_demo",
          body.email || "",
          body.plan || "pro_monthly",
          { __linear: "SubIdempKey" }
        );
        return send(res, out.tag === "Active" ? 201 : 400, out);
      }
      return send(res, 404, { error: "Not found" });
    } catch (err) {
      return send(res, 400, { error: String(err.message || err) });
    }
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 3001);
  createServer().listen(port, () => {
    console.log(`Mulang Billing API listening on http://localhost:${port}`);
  });
}
