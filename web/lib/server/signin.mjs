// v1.2 sign-in rule, kept pure so it can be tested without a Google round trip: any Google account
// whose email Google reports as verified may sign in. There is no invite list for ordinary
// accounts; admin rights are a separate server-side list (SARAG_ADMIN_PREVIEW_EMAILS).
export const GOOGLE_SCOPE = "openid email profile";

/** @returns {boolean} */
export function maySignIn(account, profile) {
  return account?.provider === "google" &&
    typeof profile?.sub === "string" && profile.sub.length > 0 &&
    typeof profile?.email === "string" && profile.email.includes("@") &&
    profile.email_verified === true;
}
