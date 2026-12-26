# A harsh judge should not pick the winner

[![CI](https://github.com/Siddhantdamre/MBA_research_event/actions/workflows/ci.yml/badge.svg)](https://github.com/Siddhantdamre/MBA_research_event/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A web app for running a research competition: teams submit proposals, judges score them, the organiser gets a ranking. Each judge sees only some of the teams, so a strict one drags down whoever they happen to get. The app measures each judge's habit from the teams they share with others and takes it out.

How often the truly best team wins, in 2,000 made-up events per row (24 teams, 6 judges, 3 scores per team):

| how much judges differ | plain average | **adjusted** |
|---|---|---|
| not at all | 68.8% | 68.0% |
| 4 points | 64.9% | **68.1%** |
| 8 points | 57.0% | **67.4%** |
| 12 points | 48.5% | **67.2%** |

*Judges assigned by the app. Differences are standard deviations on a 0 to 100 scale. Source: [`bench/results.json`](bench/results.json), `python bench/simulate.py`, about 15 seconds.*

## The organiser also gets warned

A ranking can look exact and still be unsafe. The results page says so when:

- **Two groups of teams share no judge.** In the simulation, splitting the event into two rooms made the adjustment worth exactly nothing: with judges 12 points apart, the best team won 55.0% of the time with or without it. No calculation can fix that, so the app tells you to have one judge visit the other room.
- **One judge decides the winner.** It re-runs the ranking without each judge in turn and names who would have won.
- **Scores are missing.**

The same arithmetic applies whenever several graders each see part of the work, including panels of language models grading other models. [`scoring.py`](scoring.py) has no dependencies and can be used by itself:

```python
from scoring import fit
quality, leniency = fit([("team A", "judge 1", 82), ("team A", "judge 2", 64), ("team B", "judge 2", 70)])
```

## Quick start

```bash
pip install -r requirements.txt            # Flask only
python app.py --demo                       # sample event at http://localhost:5000, prints the logins
python -m unittest discover -s tests       # 12 tests
```

Log in as `organiser` to see the ranking. For the sample I picked random numbers that make the winner change, so you can see the effect; that is not always the case.

For a real event, set `SECRET_KEY`, create accounts with `python app.py create-user NAME ROLE` (admin, judge or team) and run `python app.py`.

## What I fixed

This was an early project of mine, and it had never worked as uploaded. Every page returned an error because the templates were in the wrong folder, and saving a score failed because the database had no column for it. Teams could never see their feedback. The deadline was fixed in the code, forms could be forged from another site, and the session key was the text `your_secret_key`. All of that is rebuilt. A page that read a spreadsheet missing from the repo was dropped.

## Predictions

I committed [five predictions](PREDICTIONS.md) before running the simulation. Four held. The wrong one: I expected the app's judge assignment to beat random panels by at least 3 points. At an 8-point spread it won by 1.4 (67.4% against 66.0%).

## Limits

- The simulation is made up, and its judges behave the way the method assumes: each is off by a constant amount. A judge who is only harsh on one topic, or who uses a narrower range of scores, is not corrected.
- When judges do not differ at all, adjusting costs a little (68.0% against 68.8%).
- Even the adjusted winner is the true best only about two times in three, because three noisy scores per team are few.
- The method is standard least squares with a small pull towards "no bias". The strength of that pull is a fixed choice, not tuned.
- Login attempts are not limited, and `app.run` is Flask's development server. Put both right before using it on the open internet.
