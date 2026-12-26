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

## Already have a score sheet? Drop it in

Most events score in a Google Form or a spreadsheet and will not set up accounts. `python app.py`, then open **`/sheet`** (no login): drop in the CSV, or paste the cells. The sheet stays in the browser.

- **Reads sheets as they arrive:** form exports (Timestamp, Email, Your name, Team, one column per criterion, added up), one row per team with a column per judge, or Team/Judge/Score. Scores typed as `8,5`, `8/10`, `85%` or `7 (good)`.
- **Cleans what goes wrong on the day:** a judge who resubmitted (the latest entry counts); `COI`, `absent`, `N/A` and blanks (left out, never zero); a row missing one criterion (left out, since a partial total looks harsh); the same team typed two ways ("team 7 " and "Team 7").
- **Catches a judge on the wrong scale.** A judge who scored out of 10 while everyone else used 100 is not harsh, they misread the form. The page spots it and rescales them, with a box to undo.
- **Says how sure the winner is.** "Too close to call: A (52%), B (46%)" instead of a ranking to one decimal place, plus a CSV of the result.

### Tested on real graders

The table above uses made-up judges. To check on real people, `bench/real_raters.py` stages events from MovieLens 100k (943 people rating films 1 to 5; grouplens.org, not stored here). Each event has 24 well-known films, 12 judges and 3 real ratings per film. The answer key is each film's average over the whole crowd of hundreds.

| 1,000 events from real ratings | plain average | **adjusted** |
|---|---|---|
| rank agreement with the crowd (Spearman) | 0.549 | **0.568** |
| picks the crowd's favourite | 17.8% | **19.9%** |
| error predicting a hidden rating (RMSE, all 100,000 ratings) | 1.021 | **0.943** |

Real raters do have habits, so the adjustment helps, but less than in the simulation. With 6 judges (only 128 events could be staged) it picked the favourite less often, 22.7% against 25.0%, within noise. The reason: on a 1 to 5 scale, three ratings per film are mostly noise. Real raters also differ in **spread**: a tenth of them use under half the typical range. Correcting for spread as well predicts hidden ratings slightly better (error 0.919 against 0.931 in one split), but in events with a few scores per judge it ranked worse than correcting for habit alone (rank agreement 0.553 against 0.565). So the page corrects habit, and corrects scale only for the blatant out-of-10 case.

**Is "chance of being first" honest?** `node bench/calibration.mjs` runs events with a known best team. A plain re-run is overconfident because the team on top is often the one whose noise ran high (the winner's curse): stated 96%, true 81%. The page shrinks each team towards the average by as much as its noise could explain. In most ranges the stated chance is now within about 5 points of the true rate. When scores are very noisy and the page says above 90%, the truth is still about 84%.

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
python -m unittest discover -s tests       # 13 tests
npm test                                   # 7 tests for the score-sheet page (Node 20+)
```

Log in as `organiser` to see the ranking. For the sample I picked random numbers that make the winner change, so you can see the effect; that is not always the case.

For a real event, set `SECRET_KEY`, create accounts with `python app.py create-user NAME ROLE` (admin, judge or team) and run `python app.py`.

## What I fixed

This was an early project of mine, and it had never worked as uploaded. Every page returned an error because the templates were in the wrong folder, and saving a score failed because the database had no column for it. Teams could never see their feedback. The deadline was fixed in the code, forms could be forged from another site, and the session key was the text `your_secret_key`. All of that is rebuilt. A page that read a spreadsheet missing from the repo was dropped.

## Predictions

I committed [five predictions](PREDICTIONS.md) before running the simulation. Four held. The wrong one: I expected the app's judge assignment to beat random panels by at least 3 points. At an 8-point spread it won by 1.4 (67.4% against 66.0%).

## Limits

- The main simulation is made up, and its judges behave the way the method assumes: each is off by a constant amount. The MovieLens check shows real habits are smaller relative to noise. A judge who is only harsh on one topic, or who uses a narrower range of scores, is not corrected.
- When judges do not differ at all, adjusting costs a little (68.0% against 68.8%).
- Even the adjusted winner is the true best only about two times in three, because three noisy scores per team are few.
- The method is standard least squares with a small pull towards "no bias". The strength of that pull is a fixed choice, not tuned.
- Login attempts are not limited, and `app.run` is Flask's development server. Put both right before using it on the open internet.
