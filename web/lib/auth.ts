// Auth.js (next-auth v4) with Google OIDC.
// v1.2 (docs/decisions/V1_2_PUBLIC_ACCESS_DECISION.md): Google Login is optional. Any Google account
// with a verified email may sign in to save programmes and chat history; there is no invite list for
// ordinary accounts. The admin shell stays opt-in per account (SARAG_ADMIN_PREVIEW_EMAILS) and the
// R3 synthetic backend (/api/ask) keeps its own invite list (SARAG_ALLOWED_EMAILS).
import type { NextAuthOptions } from "next-auth";
import { getServerSession } from "next-auth";
import GoogleProvider from "next-auth/providers/google";
import { getToken } from "next-auth/jwt";
import { cookies } from "next/headers";
import { isInvited } from "./assertion.mjs";
import { getDb } from "./server/db";
import { findUser, upsertGoogleUser } from "./server/store.mjs";
import { GOOGLE_SCOPE, maySignIn } from "./server/signin.mjs";

type GoogleProfile = { sub?: string; email?: string; email_verified?: boolean; name?: string; picture?: string };

/** Only an https Google avatar is kept: the CSP allows images from lh3.googleusercontent.com only. */
function avatarOf(url: unknown): string | null {
  if (typeof url !== "string") return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" && u.hostname === "lh3.googleusercontent.com" ? u.href : null;
  } catch {
    return null;
  }
}

export const authOptions: NextAuthOptions = {
  debug: false,
  logger: {
    // Auth.js metadata can include an upstream OAuth response. Only framework error codes leave this callback.
    error(code) { console.error("[auth]", /^[A-Z_]{1,80}$/.test(code) ? code : "AUTH_ERROR"); },
    warn(code) { console.warn("[auth]", /^[A-Z_]{1,80}$/.test(code) ? code : "AUTH_WARNING"); },
    debug() {},
  },
  providers: [
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID ?? "",
      clientSecret: process.env.GOOGLE_CLIENT_SECRET ?? "",
      // Identity only: no Gmail, Contacts or Drive scope is ever requested.
      authorization: { params: { scope: GOOGLE_SCOPE } },
    }),
  ],
  session: { strategy: "jwt", maxAge: 8 * 60 * 60 },
  pages: { error: "/" },
  callbacks: {
    // Any Google account with a verified email; the account row is created or refreshed here.
    async signIn({ account, profile }) {
      const p = profile as GoogleProfile | undefined;
      if (!maySignIn(account, p) || !p?.sub || !p.email) return false;
      const db = getDb();
      if (!db) return "/?signin=unavailable";
      try {
        await upsertGoogleUser(db, { sub: p.sub, email: p.email, name: p.name ?? null, avatarUrl: avatarOf(p.picture) });
        return true;
      } catch {
        return "/?signin=unavailable";
      }
    },
    async jwt({ token, account, profile }) {
      if (account && profile) {
        const p = profile as GoogleProfile;
        const db = getDb();
        if (db && p.sub && p.email) {
          token.uid = await upsertGoogleUser(db, { sub: p.sub, email: p.email, name: p.name ?? null, avatarUrl: avatarOf(p.picture) });
          token.gsub = p.sub;
          token.picture = avatarOf(p.picture);
        }
      }
      // The browser session (/api/auth/session) carries display fields only; uid and gsub stay in
      // the encrypted JWT and are read on the server by currentViewer().
      return token;
    },
  },
};

export type Viewer = {
  /** Internal account ID from the server-side session, never from the browser. */
  id: string;
  email: string;
  name: string | null;
  avatarUrl: string | null;
};

/** The signed-in account behind this request, re-read from the database (a deleted account is
 *  signed out at once), or null for a guest. */
export async function currentViewer(): Promise<Viewer | null> {
  // The session cookie only: an Authorization header is never read as a session here.
  const jar = await cookies();
  const token = await getToken({
    req: { cookies: Object.fromEntries(jar.getAll().map((c) => [c.name, c.value])), headers: {} } as never,
    secret: process.env.NEXTAUTH_SECRET,
  });
  const uid = typeof token?.uid === "string" ? token.uid : null;
  const gsub = typeof token?.gsub === "string" ? token.gsub : null;
  if (!uid || !gsub) return null;
  const db = getDb();
  if (!db) return null;
  try {
    const u = await findUser(db, uid, gsub);
    return u ? { id: u.id, email: u.email, name: u.name, avatarUrl: avatarOf(u.avatar_url) } : null;
  } catch {
    return null;
  }
}

/** A verified, signed-in email from the session (any account), or null. */
export async function sessionEmail(): Promise<string | null> {
  const session = await getServerSession(authOptions);
  return session?.user?.email?.toLowerCase() ?? null;
}

const LOCAL_PREVIEW = "local-preview@localhost";

/** The signed-in, invited tester's email, or null. Used by the R3 backend BFF (/api/ask) only,
 *  which keeps its invite list. Local preview (no Google login) works only in `next dev` on a
 *  non-Netlify machine. */
export async function invitedEmail(): Promise<string | null> {
  const email = await sessionEmail();
  if (email && isInvited(email, process.env.SARAG_ALLOWED_EMAILS)) return email;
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
