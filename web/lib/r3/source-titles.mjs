// B01: readable names for index sources the public catalogue does not name. Presentation only: the
// source ID, its bytes, hash, chunks, locators and the index are untouched, and nothing here is
// signed data. A name is used only when the owner approved it (content/source-titles.json).
import { publicationEnforced } from "./publication.mjs";

/**
 * @param {{ titles?: Record<string, { title: string, approved: boolean }> }} file
 * @returns {Record<string, string>} the names the page may show, by source ID
 */
export function visibleTitles(file, env = process.env) {
  // Local acceptance only: the owner reads the proposed names in place. Ignored on a deployed server.
  const preview = env.SARAG_PREVIEW_SOURCE_TITLES === "1" && !publicationEnforced(env);
  return Object.fromEntries(Object.entries(file?.titles ?? {})
    .filter(([, t]) => typeof t?.title === "string" && t.title.trim() && (preview || t.approved === true))
    .map(([id, t]) => [id, t.title.trim()]));
}
