// The ONE client for end-of-grade examinations (EXAMINATION_CONTRACT.md). Every path for this
// feature is spelled here and nowhere else. Examinations are online only: the paper is drawn and
// every answer is marked on the server, and no answer key reaches the device while a sitting is open.
import { createApiClient } from "../apiClient";
import { checkAnswerBody, type CheckAnswerBody } from "../progression/api";
import { API_BASE } from "../session/config";
import { currentAccessToken, withSession } from "../session/store";
import type { AnswerBody } from "../student/itemAnswer";
import type { ExamOverviewWire, ExamResultsWire, ExamResultWire, ExamSittingWire } from "./types";
import type { AnswerResultWire } from "../progression/types";

const client = createApiClient(API_BASE, () => currentAccessToken());
const seg = encodeURIComponent;
const learner = (studentRef: string) => `/v1/learning/students/${seg(studentRef)}/exams`;

export const EXAM_PATHS = {
  overview: (studentRef: string) => learner(studentRef),
  start: (studentRef: string, subjectKey: string) => `${learner(studentRef)}/${seg(subjectKey)}/sittings`,
  sitting: (studentRef: string, subjectKey: string, sittingId: string) =>
    `${learner(studentRef)}/${seg(subjectKey)}/sittings/${seg(sittingId)}`,
  answer: (studentRef: string, subjectKey: string, sittingId: string) =>
    `${learner(studentRef)}/${seg(subjectKey)}/sittings/${seg(sittingId)}:answer`,
  submit: (studentRef: string, subjectKey: string, sittingId: string) =>
    `${learner(studentRef)}/${seg(subjectKey)}/sittings/${seg(sittingId)}:submit`,
  guardian: (studentRef: string) => `/v1/guardian/children/${seg(studentRef)}/exams`,
} as const;

export function examAnswerBody(itemRef: string, answer: AnswerBody): CheckAnswerBody {
  return checkAnswerBody(itemRef, answer);
}

export const examApi = {
  overview: (studentRef: string) => withSession(() => client.get<ExamOverviewWire>(EXAM_PATHS.overview(studentRef))),
  start: (studentRef: string, subjectKey: string) =>
    withSession(() => client.post<ExamSittingWire>(EXAM_PATHS.start(studentRef, subjectKey))),
  sitting: (studentRef: string, subjectKey: string, sittingId: string) =>
    withSession(() => client.get<ExamSittingWire & ExamResultWire>(EXAM_PATHS.sitting(studentRef, subjectKey, sittingId))),
  answer: (studentRef: string, subjectKey: string, sittingId: string, body: CheckAnswerBody) =>
    withSession(() => client.post<AnswerResultWire>(EXAM_PATHS.answer(studentRef, subjectKey, sittingId), body)),
  submit: (studentRef: string, subjectKey: string, sittingId: string) =>
    withSession(() => client.post<ExamResultWire>(EXAM_PATHS.submit(studentRef, subjectKey, sittingId))),
  guardian: (studentRef: string) => withSession(() => client.get<ExamResultsWire>(EXAM_PATHS.guardian(studentRef))),
};
