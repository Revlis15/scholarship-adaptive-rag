// SEC-02-R2: the only path from a reservation to a provider call. Order, with no await in between
// the last two steps:
//   1. authorizeDispatch()  RESERVED -> DISPATCHED on the database clock, round trip measured on
//                           the local monotonic clock from before sending;
//   2. check                the time left before the lease ends (minus a safety margin) still covers
//                           the whole provider deadline; otherwise no call;
//   3. call(signal)         the provider, aborted by the earlier of the provider deadline and the
//                           lease-derived deadline, so no upstream HTTP call is open after the lease.
// Whatever happens, the reservation is settled once: usage or a conservative charge if the provider
// was called, 0 if it never was (or the API reports it refused before the model call). If settlement cannot be written, expiry settles it later (in full
// for a dispatched reservation, 0 for one that never was).
// Invariant at the level of this application: an upstream provider HTTP call is only open while its
// reservation is DISPATCHED and unexpired, so it holds its global slot. An aborted HTTP call does not
// prove the remote side stopped computing; accounting for that stays conservative.
import { performance } from "node:perf_hooks";
import { PROVIDER_DEADLINE_MS, authorizeDispatch, chargeFor, settleBudget } from "./ratelimit.mjs";

async function settleOrDefer(db, args) {
  try {
    await settleBudget(db, args);
    return true;
  } catch {
    console.warn("[chat] budget settlement deferred to expiry");
    return false;
  }
}

/**
 * @param {import("./ratelimit.mjs").Queryable} db
 * @param {{ id: string, reserved: number, inputEstimate: number,
 *           call: (signal: AbortSignal) => Promise<{ tokens: number | null }>,
 *           clock?: () => number }} input
 * @returns {Promise<{ kind: "ok", result: any } | { kind: "not-dispatched", reason: string } | { kind: "provider-error", error: unknown, code: string }>}
 */
export async function runReserved(db, { id, reserved, inputEstimate, call, clock = () => performance.now() }) {
  let auth;
  try {
    auth = await authorizeDispatch(db, { id, clock });
  } catch {
    // Unknown whether the dispatch committed; the provider is not called either way, so 0 is exact.
    await settleOrDefer(db, { id, charged: 0, outcome: "DISPATCH_UNCONFIRMED" });
    return { kind: "not-dispatched", reason: "DISPATCH_UNCONFIRMED" };
  }
  if (!auth.ok) {
    await settleOrDefer(db, { id, charged: 0, outcome: auth.reason });
    return { kind: "not-dispatched", reason: auth.reason };
  }
  // Re-check right before the call: event-loop delays after the round trip count against the lease.
  const left = auth.callDeadline - clock();
  if (left < PROVIDER_DEADLINE_MS) {
    await settleOrDefer(db, { id, charged: 0, outcome: "AUTHORIZATION_TOO_SLOW" });
    return { kind: "not-dispatched", reason: "AUTHORIZATION_TOO_SLOW" };
  }
  let result;
  try {
    result = await call(AbortSignal.timeout(Math.min(PROVIDER_DEADLINE_MS, Math.floor(left))));
  } catch (error) {
    const code = typeof error?.code === "string" ? error.code : "PROVIDER_ERROR";
    // D2-06: the API said it refused before any model call (rag-provider MODEL_NOT_CALLED): 0.
    // Anything else, including a timeout, may have reached the model: the conservative charge.
    const charged = error?.modelNotCalled === true ? 0 : chargeFor({ reserved, inputEstimate, outcome: code, usedTokens: null });
    await settleOrDefer(db, { id, charged, outcome: code });
    return { kind: "provider-error", error, code };
  }
  await settleOrDefer(db, { id, charged: chargeFor({ reserved, inputEstimate, outcome: "SUCCESS", usedTokens: result.tokens }), outcome: "SUCCESS" });
  return { kind: "ok", result };
}
