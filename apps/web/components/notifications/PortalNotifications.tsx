"use client";
// The bell, wired to the signed-in reader: the learner's inbox (offline replay queue) on the learner
// home, the guardian's inbox (with their children's names) in the guardian portal.
import { useCallback, useEffect, useState } from "react";

import { familyApi } from "@/lib/guardian/api";
import { guardianInbox, learnerInbox } from "@/lib/notifications/api";
import { useLearner } from "@/lib/session/useLearner";
import { useSession } from "@/lib/session/useSession";

import { NotificationBell } from "./NotificationBell";

export function LearnerNotifications() {
  const { studentRef } = useLearner();
  const makeInbox = useCallback(() => (studentRef ? learnerInbox(studentRef) : null), [studentRef]);
  if (!studentRef) return null;
  return <NotificationBell key={studentRef} audience="learner" makeInbox={makeInbox} />;
}

export function GuardianNotifications() {
  const { session } = useSession("guardian");
  const guardianRef = session?.role === "guardian" ? session.subject : "";
  const [names, setNames] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!guardianRef) return;
    let live = true;
    familyApi
      .listLearners()
      .then((r) => {
        if (live) setNames(Object.fromEntries(r.learners.map((l) => [l.student_ref, l.display_name])));
      })
      // Offline or unavailable: the messages still read "Your child …".
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [guardianRef]);

  const makeInbox = useCallback(() => (guardianRef ? guardianInbox(guardianRef) : null), [guardianRef]);
  const childName = useCallback((ref: string | undefined) => (ref ? (names[ref] ?? null) : null), [names]);
  if (!guardianRef) return null;
  return <NotificationBell key={guardianRef} audience="guardian" makeInbox={makeInbox} childName={childName} />;
}
