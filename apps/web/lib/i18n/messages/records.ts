// Interface copy for academic records — signed report cards and the transcript
// (docs/05-education/ACADEMIC_RECORDS_CONTRACT.md), mounted as the `records` namespace.
//
// Wording rules (binding): every record is a "Taleem internal record — not an accredited
// qualification"; a completed grade is "completed in Taleem", never a certificate; "verified" means
// only that Taleem's signature and hash still match, nothing about recognition elsewhere.
import type { Catalog } from "./types";

export const recordsEn = {
  title: "Report cards and transcript",
  notice: "Taleem internal record — not an accredited qualification",
  intro:
    "Taleem signs each report card and transcript so anyone you share it with can check it has not been changed. Signed records are kept as they were issued; a new transcript replaces the old one without editing it.",
  loading: "Getting the signed records…",
  error: "The signed records could not be loaded.",
  consent: "Records are paused while learning consent is not given.",
  devKey: "Signed with a development key — for testing only, not for sharing.",
  signingUnavailable: "Signing is not available right now, so new records cannot be issued.",
  periodsTitle: "Report cards this academic year ({year})",
  term: "Term {n}",
  year: "Academic year {year}",
  periodClosed: "Ended",
  periodOpen: "Not ended yet — a card is issued once it ends",
  getCard: "Get the signed report card for {period}",
  issuing: "Signing…",
  gradesTitle: "Grades",
  gradeStatus: {
    not_started: "Not started",
    in_progress: "In progress",
    completed: "Completed in Taleem",
  },
  gradeSubjects: "{done} of {required} required subjects completed",
  contentUnavailable: "Lessons not yet available: {subjects}",
  promoted: "Moved up inside Taleem on {date}",
  documentsTitle: "Signed records",
  documentsEmpty: "No signed records yet.",
  kind: {
    report_card: "Report card",
    transcript: "Transcript",
  },
  status: {
    current: "Current",
    superseded: "Replaced by a newer one",
  },
  verified: "Signature and hash check out",
  notVerified: "Does not verify — do not rely on this record",
  issuedOn: "Issued {date}",
  hashLabel: "Record hash",
  idLabel: "Record id",
  openCard: "Open the report card",
  issueTranscript: "Issue a signed transcript",
  transcriptIssued: "Transcript issued.",
  issueFailed: "The record could not be issued. Please try again.",
  periodNotClosed: "That period has not ended yet.",
};

export const recordsUr: Catalog<typeof recordsEn> = {
  title: "رپورٹ کارڈ اور ٹرانسکرپٹ",
  notice: "تعلیم کا اندرونی ریکارڈ — یہ تسلیم شدہ سند نہیں ہے",
  intro:
    "تعلیم ہر رپورٹ کارڈ اور ٹرانسکرپٹ پر دستخط کرتا ہے تاکہ جس کو بھی آپ دکھائیں وہ جانچ سکے کہ اس میں تبدیلی نہیں ہوئی۔ دستخط شدہ ریکارڈ جیسے جاری ہوئے ویسے ہی رکھے جاتے ہیں؛ نیا ٹرانسکرپٹ پرانے کو بدلے بغیر اس کی جگہ لیتا ہے۔",
  loading: "دستخط شدہ ریکارڈ لائے جا رہے ہیں…",
  error: "دستخط شدہ ریکارڈ نہیں کھل سکے۔",
  consent: "تعلیم کی اجازت نہ ہونے تک ریکارڈ رکے ہوئے ہیں۔",
  devKey: "ڈویلپمنٹ کلید سے دستخط شدہ — صرف جانچ کے لیے، دوسروں کو دکھانے کے لیے نہیں۔",
  signingUnavailable: "ابھی دستخط دستیاب نہیں، اس لیے نئے ریکارڈ جاری نہیں ہو سکتے۔",
  periodsTitle: "اس تعلیمی سال ({year}) کے رپورٹ کارڈ",
  term: "ٹرم {n}",
  year: "تعلیمی سال {year}",
  periodClosed: "ختم ہو چکا",
  periodOpen: "ابھی ختم نہیں ہوا — ختم ہونے پر کارڈ جاری ہوتا ہے",
  getCard: "{period} کا دستخط شدہ رپورٹ کارڈ لیں",
  issuing: "دستخط ہو رہے ہیں…",
  gradesTitle: "جماعتیں",
  gradeStatus: {
    not_started: "شروع نہیں ہوئی",
    in_progress: "جاری ہے",
    completed: "تعلیم میں مکمل",
  },
  gradeSubjects: "{required} میں سے {done} لازمی مضامین مکمل",
  contentUnavailable: "اسباق ابھی دستیاب نہیں: {subjects}",
  promoted: "{date} کو تعلیم کے اندر اگلی جماعت میں گئے",
  documentsTitle: "دستخط شدہ ریکارڈ",
  documentsEmpty: "ابھی کوئی دستخط شدہ ریکارڈ نہیں۔",
  kind: {
    report_card: "رپورٹ کارڈ",
    transcript: "ٹرانسکرپٹ",
  },
  status: {
    current: "موجودہ",
    superseded: "نئے ریکارڈ نے اس کی جگہ لے لی",
  },
  verified: "دستخط اور ہیش درست ہیں",
  notVerified: "تصدیق نہیں ہوتی — اس ریکارڈ پر بھروسا نہ کریں",
  issuedOn: "جاری: {date}",
  hashLabel: "ریکارڈ ہیش",
  idLabel: "ریکارڈ شناخت",
  openCard: "رپورٹ کارڈ کھولیں",
  issueTranscript: "دستخط شدہ ٹرانسکرپٹ جاری کریں",
  transcriptIssued: "ٹرانسکرپٹ جاری ہو گیا۔",
  issueFailed: "ریکارڈ جاری نہیں ہو سکا۔ دوبارہ کوشش کریں۔",
  periodNotClosed: "یہ مدت ابھی ختم نہیں ہوئی۔",
};
