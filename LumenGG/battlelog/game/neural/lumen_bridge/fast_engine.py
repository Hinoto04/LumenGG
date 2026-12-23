# 자동 생성 파일: LumenConAI/lumen_bridge/fast_engine.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Fast, pure-Python wrapper around LumenGG's AutomaticGameEngine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Protocol
import time

from .config import ensure_lumen_gg_importable
from .loader import ImmutableRuleset

SYSTEM_ACTION_TYPES = frozenset({
    'pause_clock',
    'resume_clock',
    'request_rewind',
    'answer_rewind',
    'concede',
})


@dataclass(frozen=True)
class AgentDecision:
    action: dict[str, Any]
    selections: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0
    details: dict[str, Any] | None = None


class Agent(Protocol):
    name: str

    def select_action(
        self,
        engine: Any,
        observation: dict[str, Any],
        side: str,
        step_index: int,
        seed: str,
    ) -> AgentDecision | None:
        ...


@dataclass
class MatchResult:
    pair: str
    game_index: int
    seed: str
    completed: bool
    winner: str | None
    reason: str
    commands: int
    turns: int
    p1_hp: int
    p2_hp: int
    elapsed_sec: float
    p1_think_sec: float
    p2_think_sec: float
    p1_decisions: int
    p2_decisions: int
    error: str = ''


def create_engine(
    initial_state: dict[str, Any],
    ruleset: ImmutableRuleset | dict[str, Any],
    *,
    seed: str = 'lumenconai',
    now: datetime | None = None,
) -> Any:
    """Instantiate AutomaticGameEngine with a single internal fast_deepcopy of initial_state."""
    ensure_lumen_gg_importable()
    from battlelog.game.engine import AutomaticGameEngine

    if not getattr(ruleset, '_automatic_immutable_ruleset', False):
        ruleset = ImmutableRuleset(ruleset)
    return AutomaticGameEngine(
        initial_state,
        ruleset,
        version=1,
        now=now or datetime.now(timezone.utc),
        events=[],
        seed=seed,
    )


def clone_engine(
    engine: Any,
    *,
    seed: str | None = None,
    keep_events: bool = False,
) -> Any:
    """Fast single-copy clone of a running engine for lookahead / battle simulation.

    Avoids double-deepcopying ``engine.state`` (AutomaticGameEngine.__init__ already runs
    ``fast_deepcopy`` once) and shares the immutable ruleset + token supply cache.
    """
    ensure_lumen_gg_importable()
    from battlelog.game.engine import AutomaticGameEngine

    cloned = AutomaticGameEngine(
        engine.state,
        engine.ruleset,
        version=engine.version,
        now=engine.now,
        events=engine.events if keep_events else [],
        seed=seed or engine.seed,
    )
    return cloned


def meaningful_actions(legal_actions: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [a for a in (legal_actions or []) if a.get('type') not in SYSTEM_ACTION_TYPES]


def observe_annotated(
    engine: Any,
    side: str,
    *,
    include_memory: bool = True,
    judge: bool = True,
) -> dict[str, Any]:
    ensure_lumen_gg_importable()
    from battlelog.game.ai_decisions import annotate_effect_codes

    obs = engine.observe(side, include_memory=include_memory)
    return annotate_effect_codes(obs, engine.ruleset, judge=judge)


def advance_clock_if_needed(engine: Any) -> bool:
    clock = engine.engine_state.get('clock') or {}
    deadline = clock.get('deadline')
    if deadline and not clock.get('paused'):
        engine.now = datetime.fromisoformat(deadline) + timedelta(milliseconds=1)
        engine.reconcile_clock()
        return True
    return False


def _pick_acting_side(engine: Any) -> tuple[str | None, list[dict[str, Any]]]:
    """Determine which player should act next without wasting duplicate agent queries.

    Returns ``(side, meaningful_legal_actions)`` so callers do not recompute legal actions.
    """
    priority = engine.state.get('priority_player')
    order = ('p1', 'p2') if priority != 'p2' else ('p2', 'p1')
    for side in order:
        actions = meaningful_actions(engine.list_legal_actions(side))
        if actions:
            return side, actions
    return None, []


def _next_observation(engine: Any) -> tuple[str | None, dict[str, Any] | None]:
    """다음에 둘 쪽과 그 관측. 관측에 둘 수 있는 수가 들어 있으므로 따로 세지 않는다(같은 계산을 두 번 하지 않게)."""
    pending = engine.engine_state.get('pending_decision') or {}
    first = pending.get('owner') or engine.state.get('priority_player')
    for side in (('p2', 'p1') if first == 'p2' else ('p1', 'p2')):
        obs = observe_annotated(engine, side, include_memory=True, judge=True)
        if meaningful_actions(obs.get('legal_actions')):
            return side, obs
    return None, None


def run_match(
    initial_state: dict[str, Any],
    ruleset: ImmutableRuleset | dict[str, Any],
    p1_agent: Agent,
    p2_agent: Agent,
    *,
    pair: str = '',
    game_index: int = 0,
    seed: str = 'lumenconai',
    max_commands: int = 2000,
    on_decision: Callable[[Any, str, dict[str, Any], AgentDecision], None] | None = None,
) -> MatchResult:
    """Run a full headless match between any two Agents using the official engine contract."""
    t_start = time.perf_counter()
    p1_think = 0.0
    p2_think = 0.0
    p1_cnt = 0
    p2_cnt = 0

    try:
        engine = create_engine(initial_state, ruleset, seed=seed)
    except Exception as exc:
        return MatchResult(
            pair=pair,
            game_index=game_index,
            seed=seed,
            completed=False,
            winner=None,
            reason='init_error',
            commands=0,
            turns=0,
            p1_hp=0,
            p2_hp=0,
            elapsed_sec=time.perf_counter() - t_start,
            p1_think_sec=0.0,
            p2_think_sec=0.0,
            p1_decisions=0,
            p2_decisions=0,
            error=f'{type(exc).__name__}: {exc}',
        )

    agents = {'p1': p1_agent, 'p2': p2_agent}

    for step_idx in range(max_commands):
        if engine.engine_state.get('status') != 'running':
            players = engine.state.get('players') or {}
            return MatchResult(
                pair=pair,
                game_index=game_index,
                seed=seed,
                completed=True,
                winner=engine.engine_state.get('winner'),
                reason=str(engine.engine_state.get('reason') or ''),
                commands=step_idx,
                turns=int(engine.state.get('turn') or 0),
                p1_hp=int((players.get('p1') or {}).get('hp') or 0),
                p2_hp=int((players.get('p2') or {}).get('hp') or 0),
                elapsed_sec=time.perf_counter() - t_start,
                p1_think_sec=p1_think,
                p2_think_sec=p2_think,
                p1_decisions=p1_cnt,
                p2_decisions=p2_cnt,
            )

        side, obs = _next_observation(engine)
        if side is None:
            if advance_clock_if_needed(engine):
                continue
            players = engine.state.get('players') or {}
            return MatchResult(
                pair=pair,
                game_index=game_index,
                seed=seed,
                completed=False,
                winner=None,
                reason='deadlock',
                commands=step_idx,
                turns=int(engine.state.get('turn') or 0),
                p1_hp=int((players.get('p1') or {}).get('hp') or 0),
                p2_hp=int((players.get('p2') or {}).get('hp') or 0),
                elapsed_sec=time.perf_counter() - t_start,
                p1_think_sec=p1_think,
                p2_think_sec=p2_think,
                p1_decisions=p1_cnt,
                p2_decisions=p2_cnt,
                error='No meaningful legal actions and no active clock deadline.',
            )

        t0 = time.perf_counter()
        decision = agents[side].select_action(engine, obs, side, step_idx, seed)
        dt = time.perf_counter() - t0
        if side == 'p1':
            p1_think += dt
            p1_cnt += 1
        else:
            p2_think += dt
            p2_cnt += 1

        if decision is None:
            if advance_clock_if_needed(engine):
                continue
            players = engine.state.get('players') or {}
            return MatchResult(
                pair=pair,
                game_index=game_index,
                seed=seed,
                completed=False,
                winner=None,
                reason='no_decision',
                commands=step_idx,
                turns=int(engine.state.get('turn') or 0),
                p1_hp=int((players.get('p1') or {}).get('hp') or 0),
                p2_hp=int((players.get('p2') or {}).get('hp') or 0),
                elapsed_sec=time.perf_counter() - t_start,
                p1_think_sec=p1_think,
                p2_think_sec=p2_think,
                p1_decisions=p1_cnt,
                p2_decisions=p2_cnt,
                error=f'Agent {agents[side].name} returned None for {side}.',
            )

        if on_decision is not None:
            on_decision(engine, side, obs, decision)

        try:
            engine.submit_action(
                side,
                decision.action['action_id'],
                decision.selections,
                command_id=f'cmd-{step_idx}',
            )
        except Exception as exc:
            players = engine.state.get('players') or {}
            return MatchResult(
                pair=pair,
                game_index=game_index,
                seed=seed,
                completed=False,
                winner=None,
                reason='engine_error',
                commands=step_idx,
                turns=int(engine.state.get('turn') or 0),
                p1_hp=int((players.get('p1') or {}).get('hp') or 0),
                p2_hp=int((players.get('p2') or {}).get('hp') or 0),
                elapsed_sec=time.perf_counter() - t_start,
                p1_think_sec=p1_think,
                p2_think_sec=p2_think,
                p1_decisions=p1_cnt,
                p2_decisions=p2_cnt,
                error=f'{type(exc).__name__}: {exc}',
            )

    players = engine.state.get('players') or {}
    return MatchResult(
        pair=pair,
        game_index=game_index,
        seed=seed,
        completed=False,
        winner=None,
        reason='command_limit',
        commands=max_commands,
        turns=int(engine.state.get('turn') or 0),
        p1_hp=int((players.get('p1') or {}).get('hp') or 0),
        p2_hp=int((players.get('p2') or {}).get('hp') or 0),
        elapsed_sec=time.perf_counter() - t_start,
        p1_think_sec=p1_think,
        p2_think_sec=p2_think,
        p1_decisions=p1_cnt,
        p2_decisions=p2_cnt,
        error=f'Exceeded max_commands={max_commands}',
    )
