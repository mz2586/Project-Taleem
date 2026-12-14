"""The Session aggregate (pure-stdlib) — the learning-session saga (SESSION_ENGINE.md).

A durable state machine spanning multiple interactions, resumable and interruptible. Escalation and
safe-end are reachable from any active state (child safety is structural, not an error path).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class SessionState(StrEnum):
    CREATED = "created"
    LOADING = "loading"
    PLANNING = "planning"
    TEACHING = "teaching"
    INTERACTING = "interacting"
    ASSESSING = "assessing"
    UPDATING = "updating"
    SCHEDULING = "scheduling"
    RECORDING = "recording"
    ENDED = "ended"
    PAUSED = "paused"
    ESCALATED = "escalated"
    ENDED_SAFELY = "ended_safely"
    ABANDONED = "abandoned"


_ACTIVE = {
    SessionState.LOADING,
    SessionState.PLANNING,
    SessionState.TEACHING,
    SessionState.INTERACTING,
    SessionState.ASSESSING,
    SessionState.UPDATING,
    SessionState.SCHEDULING,
    SessionState.RECORDING,
    SessionState.PAUSED,
}

# Canonical forward edges of the lifecycle; loops back to TEACHING for the next objective.
_FORWARD: dict[SessionState, set[SessionState]] = {
    SessionState.CREATED: {SessionState.LOADING},
    SessionState.LOADING: {SessionState.PLANNING},
    SessionState.PLANNING: {SessionState.TEACHING, SessionState.ENDED},
    SessionState.TEACHING: {SessionState.INTERACTING},
    SessionState.INTERACTING: {SessionState.ASSESSING},
    SessionState.ASSESSING: {SessionState.UPDATING},
    SessionState.UPDATING: {SessionState.SCHEDULING},
    SessionState.SCHEDULING: {SessionState.RECORDING},
    SessionState.RECORDING: {SessionState.TEACHING, SessionState.ENDED},
    SessionState.PAUSED: _ACTIVE,
}


class SessionError(ValueError):
    """Raised on an illegal session state transition."""


@dataclass
class Turn:
    actor: str  # 'tutor' | 'student'
    kind: str
    text: str
    at: float


# Who chose what is taught: the decision engine, or the learner (a lesson picked from the path).
CHOSEN_BY_ENGINE = "engine"
CHOSEN_BY_LEARNER = "learner"


@dataclass
class Interaction:
    interaction_id: str
    objective_code: str
    decision_kind: str
    turns: list[Turn] = field(default_factory=list)
    outcome: str | None = None
    evidence_id: str | None = None
    occurred_at: float = 0.0
    chosen_by: str = CHOSEN_BY_ENGINE
    # The item the learner answered, as the SERVER resolved it when scoring (never re-read from a
    # later client request). "" = not recorded: nothing that trusts it (the tutoring turn) runs.
    item_ref: str = ""


@dataclass(frozen=True)
class TutoringTurnRecord:
    """One served turn of a bounded tutoring conversation on a practice item (AI Teacher §10.5).

    Refs, a turn index and OUR OWN text only: the option is an authored option's index, and
    ``text`` is set only for a generated turn the tutoring gate accepted ("" otherwise; a refused
    output is never stored). Held in the transient session, so it is exported with the live
    session and erased with it, and it lives no longer than the session itself.
    """

    objective_code: str
    item_ref: str
    interaction_id: str  # the recorded wrong answer this turn followed
    turn_index: int
    option: int
    hints_shown: int
    locale: str
    grade_band: str
    status: str  # accepted | refused | unavailable | skipped
    text: str = ""
    at: float = 0.0


@dataclass(frozen=True)
class DecisionRecord:
    """One "what next" decision in the session, with its rationale and who made it — so the
    session's "why" stays honest ("You chose this lesson" vs the AI teacher's pick)."""

    kind: str
    objective_code: str | None
    chosen_by: str
    rationale: tuple[str, ...] = ()
    at: float = 0.0


@dataclass
class Session:
    session_id: str
    student_ref: str
    state: SessionState = SessionState.CREATED
    started_at: float = 0.0
    ended_at: float | None = None
    correlation_id: str = ""
    interactions: list[Interaction] = field(default_factory=list)
    decisions: list[DecisionRecord] = field(default_factory=list)
    # The objective the learner chose and is being taught (None: the engine's pick).
    learner_chosen_objective: str | None = None
    lock_version: int = 1
    # Turns of bounded tutoring conversations (only while the tutoring flag is on for the learner).
    tutoring_turns: list[TutoringTurnRecord] = field(default_factory=list)

    def transition_to(self, to: SessionState) -> None:
        allowed = _FORWARD.get(self.state, set())
        if to not in allowed:
            raise SessionError(f"illegal session transition: {self.state} -> {to}")
        self.state = to

    def escalate(self) -> None:
        """Reachable from any active state — safety/pedagogical handoff (never blocked)."""
        if self.state in _ACTIVE or self.state in (SessionState.CREATED, SessionState.RECORDING):
            self.state = SessionState.ESCALATED
        else:
            raise SessionError(f"cannot escalate from {self.state}")

    def pause(self) -> None:
        if self.state in _ACTIVE:
            self.state = SessionState.PAUSED
        else:
            raise SessionError(f"cannot pause from {self.state}")

    def end(self, at: float, *, safely: bool = False) -> None:
        self.state = SessionState.ENDED_SAFELY if safely else SessionState.ENDED
        self.ended_at = at

    def add_interaction(self, interaction: Interaction) -> None:
        self.interactions.append(interaction)

    def record_decision(self, record: DecisionRecord) -> None:
        self.decisions.append(record)
        self.learner_chosen_objective = (
            record.objective_code if record.chosen_by == CHOSEN_BY_LEARNER else None
        )
