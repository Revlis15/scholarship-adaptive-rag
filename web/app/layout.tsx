import type { Metadata, Viewport } from "next";
import "./globals.css";
import "./admin.css";

export const metadata: Metadata = {
  title: "ScholarLens – Trợ lý AI học bổng và trao đổi quốc tế",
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
        {/* F-04: without JavaScript the load notice shows at once (it explains why nothing works). */}
        <noscript><style>{"#boot-note{animation:none!important;visibility:visible!important}"}</style></noscript>
      </head>
      <body>
        {/* F-04: shown only if the app has not started after a few seconds (bundle blocked, offline,
            JavaScript off); hidden as soon as App.tsx marks the page mounted. Fixed, so no layout shift. */}
        <div id="boot-note" role="status">
          Trang chưa tải xong. Kiểm tra kết nối mạng rồi <a href="">tải lại trang</a>. ScholarLens cần JavaScript để hoạt động.
        </div>
        {children}
      </body>
    </html>
  );
}
