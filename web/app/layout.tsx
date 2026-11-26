import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ScholarLens HUST – STAGING",
  robots: { index: false, follow: false },
};

// resizes-content: with a touch keyboard open, 100dvh shrinks, so the chat composer stays above it.
export const viewport: Viewport = { width: "device-width", initialScale: 1, interactiveWidget: "resizes-content" };

// The server always renders the default route: it cannot see the URL hash. Before the first paint
// this marks the hash route, so a deep link (#/explore, #/detail…) does not flash the default screen
// and then shift the layout when the client applies the route (globals.css, App.tsx data-mounted).
const ROUTE_HINT = "document.documentElement.dataset.route=(/^#\\/([a-z]+)/.exec(location.hash)||[])[1]||'chat'";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: ROUTE_HINT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
