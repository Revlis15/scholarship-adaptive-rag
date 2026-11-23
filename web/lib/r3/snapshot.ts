// Server side only (imported by app/page.tsx and the v1.2 API routes, both server code).
// The HUST metadata must stay out of the static /_next/static bundle: tests/r3.e2e.test.mjs
// greps the build output for it. data.json comes from scripts/export-r3-metadata.mjs. The payload
// is built field by field from schema.json, so a new field cannot reach it unnoticed; publicLink
// runs on every URL again as a second layer behind the per-source URL policy of the export.
// v1.2 (V12-SEC-01): every non-admin visitor (guest or signed in) gets the public projection, built
// only from what publication/PUBLICATION_MANIFEST.json lists. The manifest must match this snapshot;
// on a deployed server it must also be OWNER_APPROVED, otherwise nothing is published at all.
// Only a server-authorised admin gets the admin projection.
import data from "@/content/hust_r3/data.json";
import overlay from "@/content/hust_r3/overlay.json";
import schema from "@/content/hust_r3/schema.json";
import snapshotManifest from "@/content/hust_r3/SNAPSHOT_MANIFEST.json";
import publication from "@/publication/PUBLICATION_MANIFEST.json";
import { projectSnapshot } from "./metadata.mjs";
import { APPROVED, publicProjection, publicationEnforced, validatePublication } from "./publication.mjs";
import type { Snapshot } from "./model";

export class PublicationUnavailable extends Error {
  constructor(reason: string) {
    super(reason);
    this.name = "PublicationUnavailable";
  }
}

/** Throws PublicationUnavailable when the public projection may not be served. */
function checkedPublication() {
  const problems = validatePublication(publication, snapshotManifest, data);
  if (problems.length) throw new PublicationUnavailable("publication manifest invalid");
  if (publication.status !== APPROVED && publicationEnforced()) throw new PublicationUnavailable("publication not approved by the owner");
  return publication;
}

export function loadSnapshot(isAdmin: boolean): Snapshot {
  if (isAdmin) return projectSnapshot({ data, overlay, schema, audience: "admin" }) as Snapshot;
  return publicProjection(projectSnapshot({ data, overlay, schema, audience: "learner" }) as Snapshot, checkedPublication());
}

let publicCache: Snapshot | null = null;
/** The public projection, for server code that needs programme facts (the chat context, saved IDs). */
export function publicSnapshot(): Snapshot {
  return (publicCache ??= loadSnapshot(false));
}
