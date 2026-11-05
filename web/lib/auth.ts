// Auth.js (next-auth v4) with Google OIDC, restricted to an invite allowlist (ADR-002 AD2-07).
import type { NextAuthOptions } from "next-auth";
import { getServerSession } from "next-auth";
import GoogleProvider from "next-auth/providers/google";
import { isInvited } from "./assertion.mjs";

export const authOptions: NextAuthOptions = {
  providers: [
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID ?? "",
      clientSecret: process.env.GOOGLE_CLIENT_SECRET ?? "",
    }),
  ],
  session: { strategy: "jwt", maxAge: 8 * 60 * 60 },
  callbacks: {
    // Only verified Google accounts on the allowlist may sign in at all.
    async signIn({ profile }) {
      const p = profile as { email?: string; email_verified?: boolean } | undefined;
      return Boolean(p?.email_verified) && isInvited(p?.email, process.env.SARAG_ALLOWED_EMAILS);
    },
  },
};

const LOCAL_PREVIEW = "local-preview@localhost";

/** The signed-in, invited tester's email, or null. Re-checks the allowlist on every call.
 *  Local preview (no Google login) works only in `next dev` on a non-Netlify machine. */
export async function invitedEmail(): Promise<string | null> {
  const session = await getServerSession(authOptions);
  const email = session?.user?.email ?? null;
  if (email && isInvited(email, process.env.SARAG_ALLOWED_EMAILS)) return email.toLowerCase();
  if (
    process.env.NODE_ENV === "development" &&
    process.env.SARAG_LOCAL_PREVIEW === "1" &&
    !process.env.NETLIFY &&
    !process.env.CONTEXT
  ) {
    return LOCAL_PREVIEW;
  }
  return null;
}

export function isLocalPreview(email: string): boolean {
  return email === LOCAL_PREVIEW;
}

/** The R3 admin shell is read-only and demo-role, but it shows real source anomalies (HUX-06),
 *  so it is opt-in per account. No list means no admin shell for anyone. */
export function isAdminPreview(email: string): boolean {
  return isInvited(email, process.env.SARAG_ADMIN_PREVIEW_EMAILS);
}
