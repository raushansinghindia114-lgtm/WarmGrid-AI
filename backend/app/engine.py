"""Deterministic simulation on immutable inputs. No database or network calls."""

from collections import defaultdict
from datetime import datetime
from time import perf_counter
from typing import Literal
from uuid import UUID

from .config import Settings
from .eligibility import Reason, check_pair, request_reason
from .models import AssistanceRequest, Model, Priority, Shelter, Strategy, now

type Choices = dict[int, int]
URGENT = {Priority.HIGH, Priority.CRITICAL}
PRIORITIES = {p: i for i, p in enumerate(reversed(list(Priority)))}


class Assignment(Model):
    request_id: UUID
    shelter_id: UUID
    people_count: int
    distance_km: float
    explanation: str


class Rejection(Model):
    request_id: UUID
    reasons: list[Reason]
    explanation: str


class Metrics(Model):
    total_requests: int
    allocated_requests: int
    total_people: int
    allocated_people: int
    unallocated_people: int
    allocation_rate: float
    urgent_allocation_rate: float | None
    average_distance_km: float
    total_person_distance_km: float
    shelter_utilization: float
    capacity_violations: int
    execution_time_ms: float
    solver_status: str
    optimality_proven: bool
    fallback_used: bool


class Plan(Metrics):
    data_source: Literal["SIMULATED"] = "SIMULATED"
    strategy: Strategy
    assignments: list[Assignment]
    unallocated_requests: list[Rejection]
    remaining_capacities: dict[UUID, int]


class Problem:
    def __init__(
        self,
        requests: list[AssistanceRequest],
        shelters: list[Shelter],
        settings: Settings,
        at: datetime,
        confirmed: set[UUID],
    ):
        self.requests = sorted(requests, key=lambda r: (PRIORITIES[r.priority], r.created_at, r.id))
        self.shelters = sorted(shelters, key=lambda s: s.id)
        if len({r.id for r in requests}) != len(requests) or len({s.id for s in shelters}) != len(
            shelters
        ):
            raise ValueError("Duplicate request or shelter ID")
        self.capacities = [s.available_capacity for s in self.shelters]
        self.edges: list[dict[int, float]] = []
        self.blocked: list[list[Reason]] = []
        # Older creation time gives a larger waiting rank, equal times have equal weight.
        rank = {
            t: i for i, t in enumerate(sorted({r.created_at for r in requests}, reverse=True), 1)
        }
        self.wait = [rank[r.created_at] for r in self.requests]
        for req in self.requests:
            eligible = {}
            reason = request_reason(req, req.id in confirmed)
            reasons = {reason} if reason else set()
            if not reason:
                for j, shelter in enumerate(self.shelters):
                    distance, errors = check_pair(req, shelter, settings, at)
                    if errors:
                        reasons.update(errors)
                    else:
                        eligible[j] = distance
            self.edges.append(eligible)
            self.blocked.append(sorted(reasons) or [Reason.NO_SHELTERS])

    def coefficients(self, i: int, j: int) -> tuple[int, int, int, int]:
        r = self.requests[i]
        return (
            int(r.priority in URGENT),
            r.people_count,
            -round(self.edges[i][j] * 1000) * r.people_count,
            self.wait[i],
        )

    def score(self, choices: Choices) -> tuple:
        values = [self.coefficients(i, j) for i, j in choices.items()]
        return tuple(map(sum, zip(*values))) if values else (0, 0, 0, 0)

    def greedy(self, initial: Choices | None = None) -> Choices:
        remaining = self.capacities.copy()
        choices = dict(initial or {})
        for i, j in choices.items():
            remaining[j] -= self.requests[i].people_count
        for i, row in enumerate(self.edges):
            if i in choices:
                continue
            n = self.requests[i].people_count
            j = min(
                (j for j in row if remaining[j] >= n),
                key=lambda j: (row[j], j),
                default=None,
            )
            if j is not None:
                choices[i] = j
                remaining[j] -= n
        return choices


def optimize(p: Problem, settings: Settings, baseline: Choices) -> tuple[Choices, str, bool]:
    """Maximize each component in order and freeze it only after an optimal solve."""
    from ortools.sat.python import cp_model

    deadline = perf_counter() + settings.solver_timeout_seconds
    model = cp_model.CpModel()
    pairs = {}
    unused = []
    loads = defaultdict(list)
    terms = [[] for _ in range(4)]
    for i, row in enumerate(p.edges):
        skip = model.new_bool_var(f"unserved_{i}")
        unused.append(skip)
        options = [skip]
        for j in row:
            x = model.new_bool_var(f"x_{i}_{j}")
            pairs[i, j] = x
            options.append(x)
            loads[j].append(x * p.requests[i].people_count)
            for level, value in enumerate(p.coefficients(i, j)):
                if value:
                    terms[level].append(value * x)
        model.add_exactly_one(options)
    for j, load in loads.items():
        model.add(sum(load) <= p.capacities[j])
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = settings.solver_seed
    solver.parameters.num_search_workers = (
        1 if settings.solver_deterministic else settings.solver_workers
    )
    best = baseline
    found = False
    for level, components in enumerate(terms):
        objective = sum(components)
        model.maximize(objective)
        model.clear_hints()
        for (i, j), var in pairs.items():
            model.add_hint(var, best.get(i) == j)
        for i, skip in enumerate(unused):
            model.add_hint(skip, i not in best)
        left = deadline - perf_counter()
        if left <= 0:
            return best, "FEASIBLE" if found else "UNKNOWN", best is baseline
        solver.parameters.max_time_in_seconds = left
        status = solver.solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return (
                best,
                "FEASIBLE" if found else solver.status_name(status),
                best is baseline,
            )
        found = True
        candidate = {i: j for (i, j), var in pairs.items() if solver.value(var)}
        # A time-limited urgent-only solve may leave free beds unused. Fill them
        # without moving any incumbent before comparing all four objectives.
        candidate = p.greedy(candidate)
        score = p.score(candidate)
        if score > p.score(best) or (
            score == p.score(best) and sorted(candidate.items()) < sorted(best.items())
        ):
            best = candidate
        if status != cp_model.OPTIMAL:
            return best, "FEASIBLE", best is baseline
        model.add(objective == score[level])
    return best, "OPTIMAL", False


def plan(
    requests: list[AssistanceRequest],
    shelters: list[Shelter],
    strategy: Strategy,
    settings: Settings,
    *,
    at: datetime | None = None,
    confirmed: set[UUID] | None = None,
) -> Plan:
    started = perf_counter()
    p = Problem(requests, shelters, settings, at or now(), confirmed or set())
    chosen = p.greedy()
    status, fallback = "GREEDY", False
    if strategy == "optimized":
        chosen, status, fallback = optimize(p, settings, chosen)
    elif strategy != "greedy":
        raise ValueError("Unsupported strategy")
    remaining = p.capacities.copy()
    assignments, rejected = [], []
    for i, r in enumerate(p.requests):
        if i not in chosen:
            reasons = [Reason.CAPACITY_COMPETITION] if p.edges[i] else p.blocked[i]
            explanation = (
                "Other groups were prioritized for the eligible beds."
                if p.edges[i]
                else "No eligible placement. " + ", ".join(x.value for x in reasons)
            )
            rejected.append(Rejection(request_id=r.id, reasons=reasons, explanation=explanation))
            continue
        j = chosen[i]
        shelter = p.shelters[j]
        km = p.edges[i][j]
        remaining[j] -= r.people_count
        why = (
            "Nearest available match"
            if strategy == "greedy" or fallback
            else "Selected in the joint plan"
        )
        assignments.append(
            Assignment(
                request_id=r.id,
                shelter_id=shelter.id,
                people_count=r.people_count,
                distance_km=km,
                explanation=f"{why}. {shelter.name} fits the entire group of {r.people_count}, meets mandatory requirements and is {km:.2f} km away in a straight line (limit {settings.max_distance_km:g} km).",
            )
        )
    if any(n < 0 for n in remaining):
        raise RuntimeError("Unsafe capacity result")
    people = sum(r.people_count for r in p.requests)
    urgent_count = sum(r.priority in URGENT for r in p.requests)
    served_urgent, served, _, _ = p.score(chosen)
    capacity = sum(s.open_beds for s in shelters)
    return Plan(
        strategy=strategy,
        assignments=assignments,
        unallocated_requests=rejected,
        total_requests=len(requests),
        allocated_requests=len(assignments),
        total_people=people,
        allocated_people=served,
        unallocated_people=people - served,
        allocation_rate=served / people if people else 0,
        urgent_allocation_rate=served_urgent / urgent_count if urgent_count else None,
        total_person_distance_km=sum(a.distance_km * a.people_count for a in assignments),
        average_distance_km=sum(a.distance_km for a in assignments) / max(1, len(assignments)),
        shelter_utilization=served / capacity if capacity else 0,
        remaining_capacities={s.id: remaining[j] for j, s in enumerate(p.shelters)},
        capacity_violations=sum(n < 0 for n in remaining),
        execution_time_ms=round((perf_counter() - started) * 1000, 3),
        solver_status=status,
        optimality_proven=status == "OPTIMAL",
        fallback_used=fallback,
    )
