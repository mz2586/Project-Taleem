// Interface copy around the privacy notices (lib/privacy/notices.ts), mounted as `privacy`.
//
// Wording rules (binding): every notice is shown as a DRAFT pending privacy counsel; nothing here
// calls it final, legal, or compliant with any law.
import type { Catalog } from "./types";

export const privacyEn = {
  draftTitle: "DRAFT — pending privacy counsel",
  draftBody: "This notice has not been reviewed by a lawyer and is not final legal text. It explains how the app works today.",
  version: "Notice version: {version}",
  guardianTitle: "Privacy notice for parents and guardians",
  learnerTitle: "About your information",
  notFound: "There is no privacy notice for this version in this app. Please update the app.",
  readGuardian: "Read the privacy notice (version {version})",
  readLearner: "What Taleem saves about me",
  otherAudienceGuardian: "The version for parents and guardians",
  otherAudienceLearner: "The version for children",
  consentNotice: "You are agreeing to privacy notice version {version} (a draft, pending privacy counsel).",
  consentNoticeMissing: "This app has no privacy notice for the version the server is asking about. Please update the app before agreeing.",
};

export const privacyUr: Catalog<typeof privacyEn> = {
  draftTitle: "مسودہ — رازداری کے قانونی مشیر کا جائزہ باقی ہے",
  draftBody: "اس نوٹس کا کسی وکیل نے جائزہ نہیں لیا اور یہ حتمی قانونی متن نہیں ہے۔ یہ بتاتا ہے کہ ایپ آج کیسے کام کرتی ہے۔",
  version: "نوٹس کا ورژن: {version}",
  guardianTitle: "والدین اور سرپرستوں کے لیے رازداری کا نوٹس",
  learnerTitle: "آپ کی معلومات کے بارے میں",
  notFound: "اس ایپ میں اس ورژن کا رازداری کا نوٹس موجود نہیں۔ براہِ کرم ایپ اپ ڈیٹ کریں۔",
  readGuardian: "رازداری کا نوٹس پڑھیں (ورژن {version})",
  readLearner: "تعلیم میرے بارے میں کیا محفوظ کرتی ہے",
  otherAudienceGuardian: "والدین اور سرپرستوں کے لیے ورژن",
  otherAudienceLearner: "بچوں کے لیے ورژن",
  consentNotice: "آپ رازداری کے نوٹس کے ورژن {version} سے اتفاق کر رہے ہیں (یہ مسودہ ہے، قانونی مشیر کا جائزہ باقی ہے)۔",
  consentNoticeMissing: "سرور جس ورژن کے بارے میں پوچھ رہا ہے، اس کا رازداری کا نوٹس اس ایپ میں نہیں۔ اتفاق کرنے سے پہلے براہِ کرم ایپ اپ ڈیٹ کریں۔",
};
