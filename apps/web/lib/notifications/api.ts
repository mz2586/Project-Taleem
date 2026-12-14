// HTTP client for /v1/notifications/* and the inbox each portal uses.
//
// Learner: list + mark-read under the learner's session; reads made offline go to the durable
// replay queue (drained by the offline client). Guardian: list + mark-read under the guardian's
// session; reads made offline wait on this phone and are sent on the next refresh.

import { createApiClient } from "../apiClient";
import { getOfflineClient } from "../student/offlineClient";
import { API_BASE } from "../session/config";
import { currentAccessToken, withSession } from "../session/store";
import { NotificationInbox } from "./inbox";
import { localInboxStorage, replayInboxStorage } from "./storage";
import type { AppNotification, NotificationList } from "./types";

const client = createApiClient(API_BASE, () => currentAccessToken());
const seg = encodeURIComponent;

export const notificationsApi = {
  learner: (studentRef: string) =>
    withSession(() => client.get<NotificationList>(`/v1/notifications/learners/${seg(studentRef)}`)),
  learnerRead: (studentRef: string, id: string) =>
    withSession(() =>
      client.post<AppNotification>(`/v1/notifications/learners/${seg(studentRef)}/items/${seg(id)}:read`),
    ),
  guardian: () => withSession(() => client.get<NotificationList>("/v1/notifications/guardian")),
  guardianRead: (id: string) =>
    withSession(() => client.post<AppNotification>(`/v1/notifications/guardian/items/${seg(id)}:read`)),
};

/** The signed-in learner's inbox (browser only: it uses the offline client's IndexedDB stores). */
export function learnerInbox(studentRef: string): NotificationInbox {
  const offline = getOfflineClient();
  return new NotificationInbox({
    fetchList: () => notificationsApi.learner(studentRef),
    sendRead: (id) => notificationsApi.learnerRead(studentRef, id),
    storage: replayInboxStorage(studentRef, offline.reads, offline.sync.replay),
    flush: "external",
  });
}

/** The signed-in guardian's inbox. */
export function guardianInbox(guardianRef: string): NotificationInbox {
  const storage = typeof window === "undefined" ? null : window.localStorage;
  return new NotificationInbox({
    fetchList: () => notificationsApi.guardian(),
    sendRead: (id) => notificationsApi.guardianRead(id),
    storage: localInboxStorage(storage, guardianRef),
    flush: "inbox",
  });
}
