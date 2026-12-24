import type { ButtonHTMLAttributes, ReactNode } from "react";
import { TIER, dateText, type Doc, type Model } from "@/lib/r3/model";
import type { ViewerInfo } from "./App";
import type { Controller } from "./controller";

export type ViewProps = { ctl: Controller; m: Model };

const ICON: Record<string, string> = {
  cap: "M22 10 12 5 2 10l10 5 10-5zM6 12v5c3 2.5 9 2.5 12 0v-5", compass: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM15.5 8.5l-2 5-5 2 2-5z", chat: "M4 5h16v11H9l-5 4z",
  check: "M4 6h2l1 1 2-2M4 12h2l1 1 2-2M4 18h2l1 1 2-2M12 6h8M12 12h8M12 18h8", file: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6", compare: "M7 4v13M7 17l-3-3M7 17l3-3M17 20V7M17 7l-3 3M17 7l3 3",
  mark: "M6 3h12v18l-6-4-6 4z", clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2", shield: "M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6zM9 12l2 2 4-4", lib: "M5 4v16M9 4v16M13 5l5 15M3 20h18",
  plus: "M12 5v14M5 12h14", trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13", up: "M12 19V5M6 11l6-6 6 6", copy: "M9 9h11v11H9zM5 15H4V4h11v1", prev: "M15 6l-6 6 6 6", filter: "M4 6h16M7 12h10M10 18h4",
  layers: "M12 3 3 8l9 5 9-5zM3 13l9 5 9-5", menu: "M4 6h16M4 12h16M4 18h16", x: "M6 6l12 12M18 6 6 18", chev: "M9 6l6 6-6 6", updown: "M8 9l4-4 4 4M8 15l4 4 4-4", pin: "M12 21s7-6 7-11a7 7 0 1 0-14 0c0 5 7 11 7 11zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  cal: "M4 6h16v14H4zM8 3v5M16 3v5M4 11h16", arrow: "M5 12h14M13 6l6 6-6 6", out: "M8 16 18 6M9 6h9v9", search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4", help: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.7M12 17h.01", panel: "M4 4h16v16H4zM9 4v16", flask: "M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M8 3h8",
};

export function Ic({ n }: { n: string }) {
  return <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICON[n]} /></svg>;
}
export function Tag({ children, cls }: { children: ReactNode; cls?: string }) {
  return <span className={"tag " + (cls || "")}>{children}</span>;
}
export function TierTag({ t }: { t: string }) {
  return <Tag cls={"tier-" + t}>{TIER[t]}</Tag>;
}
const LINK_AUDIT_REASON: Record<string, string> = Object.freeze(Object.assign(Object.create(null), {
  ARCHIVE_MATCH_TITLE_BELOW_THRESHOLD: "Nội dung bản lưu khớp, nhưng việc đối chiếu liên kết chưa đạt ngưỡng audit.",
}));

/** A link's own audit result, kept apart from content verification, admission and QA. */
export function LinkState({ audit }: { audit: Doc["linkAudit"] }) {
  if (!audit) return null;
  if (audit.status === "VERIFIED") return <p className="stamp link-state">Liên kết đã được đối chiếu ngày {dateText(audit.date)}.</p>;
  const reason = (audit.reasonCode && LINK_AUDIT_REASON[audit.reasonCode]) || "Việc đối chiếu liên kết chưa đạt ngưỡng audit.";
  return (
    <p className="stamp link-state">
      <strong>Liên kết chưa được xác minh</strong> {reason} Kiểm tra ngày {dateText(audit.date)}; không phủ nhận nội dung nguồn.
    </p>
  );
}

export function Btn({ a, arg, cls, children, ...rest }: { a: string; arg?: string | number | null; cls?: string; children: ReactNode } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className={cls || "btn"} data-a={a} data-arg={arg == null ? "" : String(arg)} {...rest}>{children}</button>;
}

export function FilterSelect({ id, label, opts, val, ctl }: { id: string; label: string; opts: (string | { v: string; t: string })[]; val: string; ctl: Controller }) {
  return (
    <label className="field">
      <span className="sr-only">{label}</span>
      <select id={id} data-f={id} value={val} onChange={ctl.field}>
        <option value="">{label}: Tất cả</option>
        {opts.map((o) => {
          const v = typeof o === "string" ? o : o.v, t = typeof o === "string" ? o : o.t;
          return <option key={v} value={v}>{t}</option>;
        })}
      </select>
    </label>
  );
}

/** Google avatar when the account has one (CSP allows lh3.googleusercontent.com only), else initials. */
export function Avatar({ viewer }: { viewer: ViewerInfo }) {
  const label = (viewer.name ?? viewer.email).trim();
  const initials = label.split(/\s+/).slice(-2).map((w) => w[0]?.toUpperCase() ?? "").join("") || "TK";
  // eslint-disable-next-line @next/next/no-img-element
  return viewer.avatarUrl ? <img className="avatar" src={viewer.avatarUrl} alt="" referrerPolicy="no-referrer" width={28} height={28} /> : <span className="avatar" aria-hidden="true" data-initials={initials} />;
}
