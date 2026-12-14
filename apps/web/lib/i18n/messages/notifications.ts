// Interface copy for in-app notifications (NOTIFICATIONS_CONTRACT), mounted as `notifications`.
//
// Wording rules (binding):
//   - one short sentence per notification, with a picture beside it (lib/notifications/model.ts);
//     plain words a low-literacy reader can follow, no jargon;
//   - a child's copy is gentle and minimal — "you finished a check", never a score or pass / fail;
//   - a notification never quotes anyone (no teacher feedback, no child's answer): the server sends
//     only a kind and references, and these lines are the whole message;
//   - "moved up a grade" is always "in Taleem" for a guardian (an internal step, not a certificate).
import type { Catalog } from "./types";

export const notificationsEn = {
  bell: "Messages",
  bellUnread: "Messages, {count} new",
  title: "Messages",
  close: "Close",
  loading: "Getting messages…",
  empty: "No messages yet.",
  error: "Messages could not be loaded.",
  retry: "Try again",
  offline: "No internet. These are the messages saved on this phone.",
  markRead: "OK, seen",
  read: "Seen",
  queued: "Saved. It will be sent when the internet is back.",
  open: "Open",
  newBadge: "New",
  childFallback: "Your child",
  learner: {
    homework_assigned: "You have new homework.",
    homework_marked: "Your teacher checked your homework.",
    homework_returned: "Your teacher asked you to try your homework again.",
    report_card_issued: "Your report card is ready.",
    unit_check_done: "You finished a check. Well done!",
    exam_done: "You finished your test. Well done!",
    grade_promoted: "You moved up a grade in Taleem. Well done!",
    other: "You have something new.",
  },
  guardian: {
    homework_assigned: "{child} has new homework.",
    homework_marked: "The teacher checked {child}'s homework.",
    homework_returned: "The teacher asked {child} to try the homework again.",
    report_card_issued: "{child}'s report card is ready.",
    unit_check_done: "{child} finished a unit check.",
    exam_done: "{child} finished a test.",
    grade_promoted: "{child} moved up a grade in Taleem.",
    other: "Something new about {child}.",
  },
};

export const notificationsUr: Catalog<typeof notificationsEn> = {
  bell: "پیغامات",
  bellUnread: "پیغامات، {count} نئے",
  title: "پیغامات",
  close: "بند کریں",
  loading: "پیغامات آ رہے ہیں…",
  empty: "ابھی کوئی پیغام نہیں۔",
  error: "پیغامات نہیں کھل سکے۔",
  retry: "دوبارہ کوشش کریں",
  offline: "انٹرنیٹ نہیں ہے۔ یہ وہ پیغامات ہیں جو اس فون پر محفوظ ہیں۔",
  markRead: "ٹھیک ہے، دیکھ لیا",
  read: "دیکھ لیا",
  queued: "محفوظ ہو گیا۔ انٹرنیٹ آنے پر بھیج دیا جائے گا۔",
  open: "کھولیں",
  newBadge: "نیا",
  childFallback: "آپ کا بچہ",
  learner: {
    homework_assigned: "آپ کو نیا ہوم ورک ملا ہے۔",
    homework_marked: "آپ کے استاد نے آپ کا ہوم ورک دیکھ لیا ہے۔",
    homework_returned: "آپ کے استاد چاہتے ہیں کہ آپ ہوم ورک دوبارہ کریں۔",
    report_card_issued: "آپ کا رپورٹ کارڈ تیار ہے۔",
    unit_check_done: "آپ نے ایک جانچ مکمل کر لی۔ شاباش!",
    exam_done: "آپ نے اپنا امتحان مکمل کر لیا۔ شاباش!",
    grade_promoted: "آپ تعلیم میں اگلی جماعت میں پہنچ گئے۔ شاباش!",
    other: "آپ کے لیے کچھ نیا ہے۔",
  },
  guardian: {
    homework_assigned: "{child} کو نیا ہوم ورک ملا ہے۔",
    homework_marked: "استاد نے {child} کا ہوم ورک دیکھ لیا ہے۔",
    homework_returned: "استاد نے {child} سے ہوم ورک دوبارہ کرنے کو کہا ہے۔",
    report_card_issued: "{child} کا رپورٹ کارڈ تیار ہے۔",
    unit_check_done: "{child} نے یونٹ کی جانچ مکمل کر لی۔",
    exam_done: "{child} نے امتحان مکمل کر لیا۔",
    grade_promoted: "{child} تعلیم میں اگلی جماعت میں پہنچ گئے ہیں۔",
    other: "{child} کے بارے میں کچھ نیا ہے۔",
  },
};
