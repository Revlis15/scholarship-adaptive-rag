// Server side only (imported by app/page.tsx and the v1.2 API routes, both server code).
// The HUST metadata must stay out of the static /_next/static bundle: tests/r3.e2e.test.mjs
// greps the build output for it. data.json comes from scripts/export-r3-metadata.mjs. The payload
// is built field by field from schema.json, so a new field cannot reach it unnoticed; publicLink
// runs on every URL again as a second layer behind the per-source URL policy of the export.
// v1.2: every non-admin visitor (guest or signed in) gets the public projection; only a server-
// authorised admin gets the admin projection (docs/decisions/V1_2_PUBLIC_ACCESS_DECISION.md).
import data from "@/content/hust_r3/data.json";
import overlay from "@/content/hust_r3/overlay.json";
import schema from "@/content/hust_r3/schema.json";
import { projectSnapshot, publicProjection } from "./metadata.mjs";
import type { Snapshot } from "./model";

export function loadSnapshot(isAdmin: boolean): Snapshot {
  if (isAdmin) return projectSnapshot({ data, overlay, schema, audience: "admin" }) as Snapshot;
  return publicProjection(projectSnapshot({ data, overlay, schema, audience: "learner" }) as Snapshot);
}

let publicCache: Snapshot | null = null;
/** The public projection, for server code that needs programme facts (the chat context, saved IDs). */
export function publicSnapshot(): Snapshot {
  return (publicCache ??= loadSnapshot(false));
}
