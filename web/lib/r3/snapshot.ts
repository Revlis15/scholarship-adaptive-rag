// Server side only (imported by app/page.tsx, a server component, after the session check).
// The HUST metadata must stay out of the public /_next/static bundle: tests/r3.e2e.test.mjs
// greps the build output for it. data.json comes from scripts/export-r3-metadata.mjs. The payload
// is built field by field from schema.json, so a new field cannot reach it unnoticed; publicLink
// runs on every URL again as a second layer behind the per-source URL policy of the export.
import data from "@/content/hust_r3/data.json";
import overlay from "@/content/hust_r3/overlay.json";
import schema from "@/content/hust_r3/schema.json";
import { projectSnapshot } from "./metadata.mjs";
import type { Snapshot } from "./model";

export function loadSnapshot(isAdmin: boolean): Snapshot {
  return projectSnapshot({ data, overlay, schema, audience: isAdmin ? "admin" : "learner" }) as Snapshot;
}
