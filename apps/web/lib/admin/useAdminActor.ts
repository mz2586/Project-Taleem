"use client";
// React binding for the platform admin session. "loading" until mounted (sessionStorage does not
// exist during the server render), so a signed-in admin never sees the sign-in form flash.
import { useEffect, useState } from "react";

import { adminSession, type AdminActor } from "./session";

export type AdminActorState =
  | { status: "loading" }
  | { status: "signed-out" }
  | { status: "signed-in"; actor: AdminActor };

export function useAdminActor(): AdminActorState {
  const [state, setState] = useState<AdminActorState>({ status: "loading" });
  useEffect(() => {
    const apply = (actor: AdminActor | null) =>
      setState(actor ? { status: "signed-in", actor } : { status: "signed-out" });
    apply(adminSession.actor());
    return adminSession.subscribe(apply);
  }, []);
  return state;
}
