"""How often does the best team win? Made-up events with a known true ranking. python bench/simulate.py"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from scoring import assign, averages, fit, ranking  # noqa: E402

TEAMS, JUDGES, PER_TEAM, QUALITY, NOISE = 24, 6, 3, 8, 5


def plans(rng):
    teams, judges = list(range(TEAMS)), [f"J{i}" for i in range(JUDGES)]
    half = TEAMS // 2
    return {
        "two rooms": {t: judges[:3] if t < half else judges[3:] for t in teams},
        "random": {t: rng.sample(judges, PER_TEAM) for t in teams},
        "linked": assign(teams, judges, PER_TEAM),
    }


def pairs_wrong(order, truth):
    place = {t: i for i, t in enumerate(order)}
    bad = sum((truth[a] > truth[b]) != (place[a] < place[b]) for a in truth for b in truth if a < b)
    return bad / (len(truth) * (len(truth) - 1) / 2)


def run(events=2000, seed=1):
    out = []
    for bias in (0, 4, 8, 12):
        rng, total = random.Random(seed), {}
        for _ in range(events):
            truth = {t: rng.gauss(60, QUALITY) for t in range(TEAMS)}
            lenient = {f"J{i}": rng.gauss(0, bias) for i in range(JUDGES)}
            best = max(truth, key=truth.get)
            for plan, panels in plans(rng).items():
                scores = [(t, j, min(100, max(0, round(truth[t] + lenient[j] + rng.gauss(0, NOISE))))) for t, p in panels.items() for j in p]
                for method, values in (("average", averages(scores)), ("adjusted", fit(scores, tol=1e-4)[0])):
                    order = ranking(values)
                    row = total.setdefault((plan, method), [0, 0])
                    row[0] += order[0] == best
                    row[1] += pairs_wrong(order, truth)
        for (plan, method), (wins, wrong) in total.items():
            out.append({"judge_spread": bias, "plan": plan, "method": method, "best_team_wins": wins / events, "pairs_wrong": wrong / events})
    return out


if __name__ == "__main__":
    events = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    rows = run(events)
    for r in rows:
        print(f"judge spread {r['judge_spread']:>2}  {r['plan']:<9}  {r['method']:<8}  best team wins {r['best_team_wins']:.1%}  pairs in the wrong order {r['pairs_wrong']:.1%}")
    if events >= 2000:
        setup = dict(teams=TEAMS, judges=JUDGES, scores_per_team=PER_TEAM, quality_sd=QUALITY, noise_sd=NOISE, events=events, seed=1)
        Path(__file__).with_name("results.json").write_text(json.dumps({"setup": setup, "rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")
