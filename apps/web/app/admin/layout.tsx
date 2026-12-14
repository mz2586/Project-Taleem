// Operations console: platform administrators only. Internal, staff sign-in only, and separate
// from the student PWA, the Curriculum Studio and the safeguarding console.
import type { ReactNode } from "react";

import { AdminShell } from "./AdminShell";

export const metadata = {
  title: "Operations console",
  description: "Staff accounts, kill switch, safeguarding on-call and audit review — platform administrators only.",
  robots: { index: false, follow: false },
};

export default function AdminLayout({ children }: { children: ReactNode }) {
  return <AdminShell>{children}</AdminShell>;
}
