"""Fair rankings when every judge scores only some of the teams. Standard library only.

A harsh judge pulls down whoever they happen to see. The model is: score = team quality + judge leniency + noise.
Both parts are fitted together by least squares, so a team is compared through the judges it shares with others.
"""
from collections import defaultdict


def fit(scores, shrink=1.0, rounds=2000, tol=1e-9):
    """scores: list of (team, judge, score). Returns (quality by team, leniency by judge).

    shrink pulls leniency towards zero, as if each judge had `shrink` extra scores showing no bias.
    It keeps a judge with one or two scores from looking extreme.
    """
    by_team, by_judge = defaultdict(list), defaultdict(list)
    for team, judge, score in scores:
        by_team[team].append((judge, score))
        by_judge[judge].append((team, score))
    lenient = dict.fromkeys(by_judge, 0.0)
    quality = {}
    for _ in range(rounds):
        quality = {t: sum(s - lenient[j] for j, s in rows) / len(rows) for t, rows in by_team.items()}
        new = {j: sum(s - quality[t] for t, s in rows) / (len(rows) + shrink) for j, rows in by_judge.items()}
        moved = max((abs(new[j] - lenient[j]) for j in new), default=0)
        lenient = new
        if moved < tol:
            break
    return quality, lenient


def averages(scores):
    by_team = defaultdict(list)
    for team, _, score in scores:
        by_team[team].append(score)
    return {t: sum(s) / len(s) for t, s in by_team.items()}


def ranking(values):
    return sorted(values, key=lambda t: (-values[t], str(t)))


def groups(scores):
    """Sets of teams connected by shared judges. Teams in different groups cannot be compared fairly."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for team, judge, _ in scores:
        parent[find(("team", team))] = find(("judge", judge))
    out = defaultdict(set)
    for team, _, _ in scores:
        out[find(("team", team))].add(team)
    return sorted(out.values(), key=len, reverse=True)


def fragile_winner(scores):
    """Who would win if one judge had stayed at home? Returns {judge: other winner} where the winner changes."""
    winner = ranking(fit(scores)[0])[:1]
    changes = {}
    for judge in sorted({j for _, j, _ in scores}):
        rest = [s for s in scores if s[1] != judge]
        if winner and winner[0] in {t for t, _, _ in rest}:
            other = ranking(fit(rest)[0])[0]
            if other != winner[0]:
                changes[judge] = other
    return changes


def assign(teams, judges, per_team):
    """Give each team `per_team` judges so that workloads are even and every pair of judges overlaps as often as possible."""
    if not 1 <= per_team <= len(judges):
        raise ValueError("per_team must be between 1 and the number of judges")
    load, met, plan = dict.fromkeys(judges, 0), defaultdict(int), {}
    for team in teams:
        panel = []
        while len(panel) < per_team:
            panel.append(min((j for j in judges if j not in panel),
                             key=lambda j: (load[j], sum(met[frozenset((j, p))] for p in panel), judges.index(j))))
            load[panel[-1]] += 1
        for i, a in enumerate(panel):
            for b in panel[i + 1:]:
                met[frozenset((a, b))] += 1
        plan[team] = panel
    return plan
