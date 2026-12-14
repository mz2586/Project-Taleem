# In-app notifications contract

Status: implemented (notifications context, migration `0034_notifications`). API:
`packages/contracts/notifications.openapi.yaml`. Scope: master scope work packages 1 ("notification
channel") and 7 ("Guardian: notifications").

**In-app only.** Nothing leaves the platform: no SMS, email, WhatsApp or push. No provider is
approved (doc 30 open questions; master scope register item 21).

## 1. What notifies whom

Producers emit a domain event (references only) after their own write commits. The notifications
context turns it into one notification per recipient. The routing table is an allowlist; any other
event notifies nobody.

| Event (producer) | Kind | Learner | Guardian | Teacher |
|---|---|---|---|---|
| `homework.assigned` (school) | `homework_assigned` | yes | yes | — |
| `homework.marked` (school, by a teacher) | `homework_marked` | yes | yes | — |
| `homework.returned` (school) | `homework_returned` | yes | yes | — |
| `homework.submitted` (school, assignment answer waiting to be marked) | `homework_submitted` | — | — | class teacher |
| `report_card.issued` (reporting) | `report_card_issued` | yes | yes | — |
| `unit_check.finished` (learning) | `unit_check_done` | yes | yes | — |
| `exam.finished` (learning) | `exam_done` | yes | yes | — |
| `grade.promoted` (learning) | `grade_promoted` | yes | yes | — |

Recipients are resolved live: the learner only while the learner gate passes, the guardian of
record, and the class teacher only while they may see the learner (own class, progress sharing).

Surveyed but not producing notifications yet: consent requests (consent is given by the guardian
directly; there is no request flow), and examination scheduling (sittings are self-started; there
is no schedule). Homework due-date reminders need a scheduler and are not built; the
`homework_assigned` notification carries `due_at`.

## 2. What a notification may say

- A `kind` from the closed list and `params` from a per-kind, per-audience allowlist of scalar
  references (ids, codes, timestamps, flags). A string longer than 64 characters is dropped.
- **No free text.** Never a learner's answer, a teacher's feedback or a message body. Clients word
  each kind in the reader's language (`notifications` catalog, en and ur).
- **Safeguarding never notifies.** No safeguarding event is routed, and the event sink refuses any
  `safeguarding.*`, `concern.*` or `disclosure.*` event. An answer the disclosure screen flagged does
  not tell the teacher it is waiting. The safeguarding process owns every contact about a concern.
- **Child-facing copies are minimal.** A learner's copy has no score, no pass or fail and no
  `student_ref`. The wording is gentle ("You finished a check. Well done!").

## 3. Who may read

| Route family | Role | Scope |
|---|---|---|
| `/v1/notifications/learners/{ref}` | `student` | `ref` must be the token subject (else 403); learner gate; kill switch (child-facing) |
| `/v1/notifications/guardian` | `guardian` | own notifications, only about a child still linked; `student_ref` filter for another family's child: 404 |
| `/v1/notifications/teacher` | `teacher` | own notifications, only about a learner they may see now |

PDP resource `notifications.own`, actions `read` and `mark_read`, for `student`, `guardian` and
`teacher` only. Every other role is denied by default (403). A role on another role's route family
is a 404. A notification that is not the caller's is a 404, the same as one that does not exist.
Marking read is idempotent.

## 4. Offline

- Learner: the list is kept in the offline read cache. A read made offline goes to the durable
  replay queue (`notification.read`) and is sent when the connection returns. It is removed with
  the learner on sign-out, withdrawal or purge.
- Guardian: the list and unsent reads are kept in `localStorage` under the guardian's ref. Reads
  are sent on the next refresh, and the record is cleared on sign-out.

## 5. Privacy and retention

Notifications are exported and erased with the learner they are about (`notifications` section of
the export). They hold only pseudonymous refs. Retention class `notifications`: the period is not
set, so purge is disabled pending M-Gov (doc 57).

## 6. Future delivery channels

`DeliveryChannel` (application port) receives references only (`notification_id`, recipient role
and ref, `kind`). The only adapter is `NoOpDeliveryChannel`, which sends nothing. A real SMS or push
adapter needs the provider, cost and DPA decisions first.
