// The build-time content profile (Phase 7). scripts/select-content-profile.mjs rewrites this file
// for the synthetic dev profile; the committed version selects the HUST snapshot. Server only:
// imported by lib/r3/snapshot.ts, so the snapshot never reaches the static client bundle.
import data from "@/content/hust_r3/data.json";
import overlay from "@/content/hust_r3/overlay.json";
import schema from "@/content/hust_r3/schema.json";
import snapshotManifest from "@/content/hust_r3/SNAPSHOT_MANIFEST.json";
import publication from "@/publication/PUBLICATION_MANIFEST.json";
import sourceTitles from "@/content/source-titles.json";

export const CONTENT_PROFILE = "hust";
export { data, overlay, schema, snapshotManifest, publication, sourceTitles };
