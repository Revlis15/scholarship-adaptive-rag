// Build-time content profiles. The default is the HUST snapshot; "dev-synthetic" is the Phase 7
// SYNTHETIC test dataset (scripts/make-dev-synthetic.mjs). A profile is chosen when the image is
// built (SARAG_CONTENT_PROFILE build argument), never at run time.
import { isDeployBuild } from "./deploy-gate.mjs";

export const PROFILES = Object.freeze({
  hust: Object.freeze({
    content: "content/hust_r3",
    publication: "publication/PUBLICATION_MANIFEST.json",
    digestPath: "web/content/hust_r3",
    // IDs of the other profile that must never appear in this profile's build output.
    foreignMarkers: ["syn-doc-", "syn-ex-", "syn-deg-", "syn-res-", "dev-synthetic-1"],
  }),
  "dev-synthetic": Object.freeze({
    content: "content/dev_synthetic",
    publication: "publication/dev_synthetic/PUBLICATION_MANIFEST.json",
    digestPath: "web/content/dev_synthetic",
    foreignMarkers: ["hust-0", "doc-0", "hust-r3-meta-", "erasmus", "ulsan"], // not the schema id hust-r3-metadata/1
  }),
});

/** The selected profile. Throws on an unknown name, and on a non-HUST profile in a deploy build. */
export function contentProfile(env = process.env) {
  const name = (env.SARAG_CONTENT_PROFILE ?? "").trim() || "hust";
  if (!Object.hasOwn(PROFILES, name)) throw new Error(`unknown content profile "${name}"`);
  if (name !== "hust" && (isDeployBuild(env) || (env.SARAG_DEPLOY_CONTEXT ?? "").trim())) {
    throw new Error(`content profile "${name}" is refused in a deploy or production build`);
  }
  return { name, ...PROFILES[name] };
}
