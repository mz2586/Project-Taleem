"""Policy Decision Point — deny-by-default (pure-stdlib).

Implements the core authorization posture from docs/12: **deny by default**, **fail closed**.
M1 carries a tiny governance-safe policy set (only a `system` role may reach the demo protected
route). It implements NO child/guardian/mentor authorization — that is a Phase-2 item.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: str


# Role groups for the Curriculum Studio authoring lifecycle.
_REVIEWER_ROLES = (
    "subject_expert",
    "instructional_designer",
    "a11y_specialist",
    "language_editor",
    "safety_officer",
)
_CURRICULUM_ROLES = ("subject_author", "curriculum_architect", *_REVIEWER_ROLES)
# Public view of the Studio role set.
CURRICULUM_ROLES: tuple[str, ...] = _CURRICULUM_ROLES
# The safeguarding triage role (contexts/safeguarding). Deliberately NOT a Studio role and holding
# no curriculum, learning, school or identity permission: it reads safeguarding concerns and nothing
# else. The doc-15 "Safety Officer" curriculum reviewer (`safety_officer`) is a different role.
SAFEGUARDING_ROLES: tuple[str, ...] = ("safeguarding_lead",)
# The platform administrator (operations console, docs/06-portals/27 §3). An operator-provisioned
# staff account, not a superuser: it runs the kill switch, manages Curriculum Studio staff
# accounts, keeps the safeguarding on-call roster and reviews the identity audit log. It holds no
# curriculum, learning, school, reporting or safeguarding-triage permission, so it never reads a
# concern, a child's words or a learner's progress; and only ``system`` provisions, suspends or
# reinstates a platform_admin or a safeguarding_lead (settled in the staff service).
ADMIN_ROLES: tuple[str, ...] = ("platform_admin",)
# Every role an operator-provisioned staff account may hold (identity/domain/staff.py pins its own
# copy equal to this one in a test).
STAFF_ACCOUNT_ROLES: tuple[str, ...] = (*_CURRICULUM_ROLES, *SAFEGUARDING_ROLES, *ADMIN_ROLES)


def _staff_rules() -> set[tuple[str, str, str]]:
    """Operators provision and suspend staff; each staff role reads its own account."""
    rules = {("system", "manage", "identity.staff")}
    rules |= {(r, "read", "identity.staff_self") for r in STAFF_ACCOUNT_ROLES}
    return rules


def _ops_console_rules() -> set[tuple[str, str, str]]:
    """Operations and governance console (contexts/ops; OPS_CONSOLE in ops.openapi.yaml).

    - ``ops.audit`` — the identity audit log, read-only, paginated; every read is itself audited.
      Refs and PII-light detail only; there is no route that edits or deletes an entry.
    - ``safeguarding.on_call`` — who is on call plus an anonymised queue overview (priority,
      status, age, overdue, escalation): no concern id, learner ref, category or free text. A lead
      keeps the roster for their own team; the operator and the platform admin may too.
    - The platform admin also runs the kill switch and manages Studio staff accounts.
    """
    admin = "platform_admin"
    return {
        ("system", "read", "ops.audit"),
        (admin, "read", "ops.audit"),
        ("system", "read", "safeguarding.on_call"),
        (admin, "read", "safeguarding.on_call"),
        ("safeguarding_lead", "read", "safeguarding.on_call"),
        ("system", "manage", "safeguarding.on_call"),
        (admin, "manage", "safeguarding.on_call"),
        ("safeguarding_lead", "manage", "safeguarding.on_call"),
        (admin, "manage", "identity.staff"),
        (admin, "read", "ops.status"),
        (admin, "operate", "ops.control"),
    }


def _safeguarding_rules() -> set[tuple[str, str, str]]:
    """Safeguarding concerns (contexts/safeguarding).

    A child, a guardian and a teacher may *raise* a concern; which learner a guardian or teacher
    may name (their own child; a learner in one of their own classes), and that a guardian lists
    only concerns they raised, are ownership rules the service settles against the token subject.
    Only ``safeguarding_lead`` triages (reads the queue, free text, notes, audit). A teacher
    raises and reads nothing back; mentors, operators and other staff roles are denied by default.
    """
    return {
        ("student", "raise", "safeguarding.concern"),
        ("guardian", "raise", "safeguarding.concern"),
        ("teacher", "raise", "safeguarding.concern"),
        ("guardian", "read", "safeguarding.own_concern"),
        ("safeguarding_lead", "triage", "safeguarding.concern"),
    }


def _curriculum_rules() -> set[tuple[str, str, str]]:
    res = "curriculum.lesson"
    rules: set[tuple[str, str, str]] = {(r, "read", res) for r in _CURRICULUM_ROLES}
    rules.add(("subject_author", "author", res))  # create/submit their own drafts
    rules |= {(r, "review", res) for r in _REVIEWER_ROLES}
    rules.add(("curriculum_architect", "publish", res))
    rules.add(("curriculum_architect", "rollback", res))
    # Lesson media (diagrams, recorded audio): every Studio role reads; authors, the accessibility
    # reviewer (alt text) and the architect register. Registering never publishes anything.
    media = "curriculum.media"
    rules |= {(r, "read", media) for r in _CURRICULUM_ROLES}
    rules |= {(r, "register", media) for r in ("subject_author", "a11y_specialist")}
    rules.add(("curriculum_architect", "register", media))
    return rules


def _identity_rules() -> set[tuple[str, str, str]]:
    """Guardian self-service over their own family (ownership is re-checked in the service).

    The PDP answers only "may a guardian manage learners at all"; *which* learners is an ownership
    question the identity service settles against the token subject, because a policy table keyed on
    roles cannot express "their own". Operators get read access to the audit trail for safeguarding
    and nothing else — no operator route can grant consent or reset a child's PIN on a guardian's
    behalf, which keeps consent something only the responsible adult can give.
    """
    return {
        ("guardian", "read", "identity.self"),
        # Their own credentials: regenerating recovery codes (current passphrase also required).
        ("guardian", "manage", "identity.self"),
        ("guardian", "manage", "identity.learner"),
        ("guardian", "manage", "identity.consent"),
        ("guardian", "read", "identity.audit"),
        ("system", "read", "identity.audit"),
    }


def _learning_rules() -> set[tuple[str, str, str]]:
    return {
        ("student", "operate", "learning.session"),
        ("student", "read", "learning.knowledge"),
        ("mentor", "read", "learning.knowledge"),
        ("mentor", "read", "learning.session"),
        # Unit checks + the academic record (PROGRESSION_AND_EXAMINATION_CONTRACT). Which learner
        # is a relationship question settled per request: a learner only their own; a guardian
        # only their own child; a teacher only a visible learner in one of their own classes.
        ("student", "operate", "learning.unit_check"),
        # End-of-grade examinations (EXAMINATION_CONTRACT): a learner sits only their own; a
        # guardian reads their own child's results through ``learning.record``.
        ("student", "operate", "learning.examination"),
        ("student", "read", "learning.record"),
        ("guardian", "read", "learning.record"),
        ("teacher", "read", "learning.record"),
        # Grade placement (where a new learner starts, per subject). A learner reads and takes
        # only their own; a guardian only their own linked child's (an early-years placement is
        # guardian-assisted). Teachers, mentors, operators and staff roles: denied by default.
        ("student", "read", "learning.placement"),
        ("student", "operate", "learning.placement"),
        ("guardian", "read", "learning.placement"),
        ("guardian", "operate", "learning.placement"),
    }


def _school_rules() -> set[tuple[str, str, str]]:
    """Organization / teacher pilot minimum (contexts/school).

    The PDP answers only "may a teacher manage classes at all". *Which* classes and learners is an
    ownership + consent question the school service settles per request: the teacher's own
    organization and classes, and only learners whose guardian currently shares progress. Operators
    create organizations and teacher accounts and nothing else — no operator rule reads a learner's
    progress. A guardian may enrol their own learner (ownership re-checked against identity). A
    learner reads and submits their own homework; a teacher marks it in their own classes.
    """
    return {
        ("system", "manage", "school.organization"),
        ("teacher", "read", "school.self"),
        ("teacher", "manage", "school.class"),
        ("teacher", "manage", "school.assignment"),
        ("teacher", "read", "school.learner_progress"),
        ("teacher", "manage", "school.marking"),  # marking queue, mark, return
        ("guardian", "manage", "school.enrolment"),
        ("student", "operate", "school.homework"),  # their own homework (ownership in the route)
    }


def _reporting_rules() -> set[tuple[str, str, str]]:
    """Report cards (contexts/reporting, REPORT_CARD_CONTRACT.md).

    Relationship-scoped: the PDP answers only "may this role reach report cards at all". *Which*
    cards is settled per request in the reporting service: a teacher previews, issues and reads
    only in their own class, for learners they may currently see; a guardian reads and
    acknowledges only their own child's cards; a learner reads only their own (ownership in the
    route, behind the live consent gate). Operators, mentors and staff roles are denied by default.
    """
    return {
        ("teacher", "issue", "reporting.report_card"),
        ("teacher", "read", "reporting.report_card"),
        ("guardian", "read", "reporting.report_card"),
        ("guardian", "acknowledge", "reporting.report_card"),
        ("student", "read", "reporting.own_report_card"),
    }


def _records_rules() -> set[tuple[str, str, str]]:
    """Academic records: report cards, transcripts (contexts/records, ACADEMIC_RECORDS_CONTRACT).

    Relationship-scoped: the PDP answers only "may this role reach academic records at all".
    *Which* learner is settled per request in the records service: a learner only themself; a
    guardian only their own child, and only while the child's learning consent is live; a teacher
    reads (never issues) only a visible learner in one of their own classes. Another family's
    child is never reachable. Operators, mentors and staff roles are denied by default. The
    public verify route takes no token and reveals only valid / invalid (no PDP decision).
    """
    return {
        ("student", "read", "records.academic_record"),
        ("student", "issue", "records.academic_record"),
        ("guardian", "read", "records.academic_record"),
        ("guardian", "issue", "records.academic_record"),
        ("teacher", "read", "records.academic_record"),
    }


def _notifications_rules() -> set[tuple[str, str, str]]:
    """In-app notifications (contexts/notifications, NOTIFICATIONS_CONTRACT).

    Recipient-scoped: each of the three recipient roles reads and marks read only its *own*
    notifications (selected by the token subject, never by a request parameter; a learner's route
    ref must be the token subject). A guardian's are further limited to a child still linked to
    them, a teacher's to a learner they may see now. Mentors, operators, safeguarding and Studio
    roles receive no notifications and are denied by default.
    """
    return {
        (role, action, "notifications.own")
        for role in ("student", "guardian", "teacher")
        for action in ("read", "mark_read")
    }


# The Studio content reviewers whose doc-15 remit matches the AI_TEACHER_EVALUATION.md §9 transcript
# criteria: subject_expert (faithful to the passages, no answer leak), instructional_designer (age
# appropriateness, tone), language_editor (language quality, Urdu quality) and safety_officer
# (child safety of the content). Deliberately excluded: a11y_specialist (no §9 criterion),
# subject_author and curriculum_architect (they write and publish the lessons the model rephrases;
# grading its output is a separate check), safeguarding_lead (deliberately narrow: real concerns
# about real children, never evaluation data), and platform_admin (imports, never judges).
TRANSCRIPT_REVIEWER_ROLES: tuple[str, ...] = (
    "subject_expert",
    "instructional_designer",
    "language_editor",
    "safety_officer",
)


def _ai_eval_review_rules() -> set[tuple[str, str, str]]:
    """Human review of AI Teacher evaluation transcripts (contexts/ops; AI_TEACHER_EVALUATION §9).

    Synthetic evaluation content only (the import refuses anything else); no learner data.

    - ``ai_eval.transcript_bundle`` — ``import``: ``system`` and ``platform_admin``; ``read`` (the
      list of imported bundles): the importers and the transcript reviewers.
    - ``ai_eval.transcript`` — ``read`` and ``review`` (prompts, passages, replies, own review):
      the transcript reviewers only.
    - ``ai_eval.transcript_summary`` — ``read`` (aggregates and export): importers and reviewers.
    """
    importers = ("system", "platform_admin")
    rules = {(r, "import", "ai_eval.transcript_bundle") for r in importers}
    for role in (*importers, *TRANSCRIPT_REVIEWER_ROLES):
        rules.add((role, "read", "ai_eval.transcript_bundle"))
        rules.add((role, "read", "ai_eval.transcript_summary"))
    for role in TRANSCRIPT_REVIEWER_ROLES:
        rules.add((role, "read", "ai_eval.transcript"))
        rules.add((role, "review", "ai_eval.transcript"))
    return rules


# Policy table: (role, action, resource) -> allow. Everything not listed is DENIED (fail closed).
# Note: the Curriculum Studio *workflow* rules (correct stage role, no self-approval) are also
# enforced in the domain service — the PDP is the coarse authZ gate, the domain is defence in depth.
_ALLOW: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("system", "read", "skeleton.protected"),
        ("system", "write", "sync.batch"),
        ("system", "operate", "ops.control"),  # kill switch + ops controls (operator only)
        ("system", "read", "ops.status"),  # ops health/analytics summary (operator/monitoring)
        ("mentor", "read", "ops.status"),  # mentors may read the (pseudonymous) ops summary
        ("guardian", "read", "guardian.self"),  # a guardian may read its own portal (linked kids)
        *_curriculum_rules(),
        *_learning_rules(),
        *_identity_rules(),
        *_school_rules(),
        *_staff_rules(),
        *_safeguarding_rules(),
        *_reporting_rules(),
        *_records_rules(),
        *_notifications_rules(),
        *_ops_console_rules(),
        *_ai_eval_review_rules(),
    }
)


def authorize(role: str, action: str, resource: str) -> Decision:
    if (role, action, resource) in _ALLOW:
        return Decision(True, "explicit-allow")
    # Deny by default (docs/12 §1) — absence of an allow is a deny.
    return Decision(False, "deny-by-default")
