"""Real graders, real habits: does the judge adjustment help when the judges are real people?

Uses MovieLens 100k (943 people rating films 1-5; grouplens.org, research licence, not stored here).
Each simulated event takes 24 well-known films as the "teams" and gives each film 3 real ratings from a
small pool of judges who actually rated it. The reference answer is each film's average over the whole
crowd (hundreds of ratings), where one rater's habit no longer matters.

    python bench/real_raters.py path/to/u.data [events]

Reports, per method: how often the event picks the crowd's favourite, and the rank correlation with the
crowd's ranking. Also the error in predicting a held-out rating, which needs no reference at all.
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scoring  # noqa: E402


def load(path):
    rows = []
    for line in Path(path).read_text().splitlines():
        u, i, r, _ = line.split("\t")
        rows.append((int(i), int(u), float(r)))
    return rows


def spearman(a, b):
    keys = list(a)
    ra = {k: i for i, k in enumerate(sorted(keys, key=lambda k: -a[k]))}
    rb = {k: i for i, k in enumerate(sorted(keys, key=lambda k: -b[k]))}
    n = len(keys)
    return 1 - 6 * sum((ra[k] - rb[k]) ** 2 for k in keys) / (n * (n * n - 1))


def event(rng, by_item, crowd, films, n_judges, per_film):
    """Pick 24 films and a judge pool; each film gets per_film real ratings from pool members who rated it."""
    for _ in range(200):
        chosen = rng.sample(films, 24)
        # judges who rated many of the chosen films, like a panel that saw most of the entries
        count = defaultdict(int)
        for f in chosen:
            for u in by_item[f]:
                count[u] += 1
        pool = [u for u, c in count.items() if c >= 10]
        if len(pool) < n_judges:
            continue
        judges = rng.sample(pool, n_judges)
        load = dict.fromkeys(judges, 0)
        scores = []
        ok = True
        for f in chosen:
            able = [u for u in judges if u in by_item[f]]
            if len(able) < per_film:
                ok = False
                break
            able.sort(key=lambda u: (load[u], rng.random()))  # spread the work, as an organiser would
            for u in able[:per_film]:
                load[u] += 1
                scores.append((f, u, by_item[f][u]))
        if ok:
            return chosen, scores
    return None, None


def heldout(rows, rng, n=4000):
    """Predict one hidden rating from all the others: the film's average vs film + rater habit."""
    sample = rng.sample(range(len(rows)), n)
    hidden = set(sample)
    rest = [r for k, r in enumerate(rows) if k not in hidden]
    plain = scoring.averages(rest)
    quality, lenient = scoring.fit(rest, rounds=60, tol=1e-6)
    err_p = err_a = 0.0
    m = 0
    for k in sample:
        f, u, r = rows[k]
        if f not in plain:
            continue
        err_p += (r - plain[f]) ** 2
        err_a += (r - quality[f] - lenient.get(u, 0.0)) ** 2
        m += 1
    return {"ratings_hidden": m, "rmse_film_average": (err_p / m) ** 0.5, "rmse_film_plus_rater_habit": (err_a / m) ** 0.5}


def main():
    path = sys.argv[1]
    events = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    rng = random.Random(7)
    rows = load(path)
    by_item = defaultdict(dict)
    for f, u, r in rows:
        by_item[f][u] = r
    crowd = {f: sum(v.values()) / len(v) for f, v in by_item.items()}
    films = [f for f, v in by_item.items() if len(v) >= 150]
    # habit of each rater over the whole data: how far they sit from the crowd
    habit = defaultdict(list)
    for f, u, r in rows:
        habit[u].append(r - crowd[f])
    spread = sorted(sum(v) / len(v) for v in habit.values() if len(v) >= 50)
    out = {"films_used": len(films), "rater_habit_sd": (sum(x * x for x in spread) / len(spread) - (sum(spread) / len(spread)) ** 2) ** 0.5,
           "rater_habit_p10_p90": [spread[len(spread) // 10], spread[9 * len(spread) // 10]], "settings": []}
    for n_judges, per_film in [(6, 3), (12, 3), (12, 2)]:
        res = {"plain": [0, 0.0], "adjusted": [0, 0.0]}
        done = 0
        for _ in range(events):
            chosen, scores = event(rng, by_item, crowd, films, n_judges, per_film)
            if not scores:
                continue
            done += 1
            ref = {f: crowd[f] for f in chosen}
            best = max(chosen, key=lambda f: ref[f])
            for name, vals in (("plain", scoring.averages(scores)), ("adjusted", scoring.fit(scores)[0])):
                res[name][0] += scoring.ranking(vals)[0] == best
                res[name][1] += spearman(vals, ref)
        out["settings"].append({"judges": n_judges, "ratings_per_film": per_film, "events": done,
                                **{f"{k}_picks_crowd_favourite": v[0] / done for k, v in res.items()},
                                **{f"{k}_rank_correlation": v[1] / done for k, v in res.items()}})
        print(out["settings"][-1], flush=True)
    out["heldout"] = heldout(rows, rng)
    print(out["heldout"])
    Path(__file__).with_name("real_raters.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
