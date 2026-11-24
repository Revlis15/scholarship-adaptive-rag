// Build-time hook for the chat test double (Phase 7). Only the synthetic dev profile replaces this
// file (scripts/select-content-profile.mjs); in every other build there is no test double at all.
/** @returns {null} */
export function profileProvider() {
  return null;
}
