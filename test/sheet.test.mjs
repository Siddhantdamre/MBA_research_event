import test from "node:test";
import assert from "node:assert/strict";
import { readScores, parseScore, fit, rankSheet, scaleMismatch, toCSV, groups } from "../docs/sheet.mjs";

const near = (a, b, tol = 1e-4) => assert.ok(Math.abs(a - b) < tol, `${a} vs ${b}`);

test("the browser model gives scoring.py's numbers", () => {
  const rows = [["A", "j1", 82], ["A", "j2", 64], ["B", "j2", 70], ["B", "j3", 75], ["C", "j3", 60], ["C", "j1", 71], ["D", "j1", 90], ["D", "j3", 80]];
  const { quality, lenient } = fit(rows.map(([team, judge, score]) => ({ team, judge, score })));
  // printed by scoring.fit on the same rows
  near(quality.get("A"), 72.185714); near(quality.get("B"), 75.614286); near(quality.get("C"), 63.2); near(quality.get("D"), 82.7);
  near(lenient.get("j1"), 6.228571); near(lenient.get("j2"), -4.6); near(lenient.get("j3"), -1.628571);
});

test("scores as people type them", () => {
  assert.equal(parseScore("8").value, 8);
  assert.equal(parseScore("8,5").value, 8.5);
  assert.deepEqual(parseScore("8/10"), { value: 8, outOf: 10 });
  assert.deepEqual(parseScore("7 out of 10"), { value: 7, outOf: 10 });
  assert.deepEqual(parseScore("85%"), { value: 85, outOf: 100 });
  assert.equal(parseScore("7 (good)").value, 7);
  for (const s of ["", "N/A", "COI", "absent", "-", "Recused"]) assert.equal(parseScore(s).value, null, s);
  assert.ok(parseScore("excellent").bad);
});

test("a Google Forms export: criteria added up, resubmissions, absent, names typed two ways", () => {
  const csv = [
    "Timestamp,Email Address,Your name,Team,Innovation (1-10),Feasibility (1-10),Pitch (1-10),Comments",
    "2026/03/01 10:00:00,a@x.org,Dr Rao,Team 7,8,7,9,great",
    "2026/03/01 10:05:00,a@x.org,Dr Rao,team 7 ,6,6,6,changed my mind",
    "2026/03/01 10:02:00,b@x.org,Ms Iyer,Team 7,7,8,8,",
    "2026/03/01 10:03:00,b@x.org,Ms Iyer,Blue Owls,COI,COI,COI,conflict",
    "2026/03/01 10:04:00,c@x.org,Mr Shah,Blue Owls,9,8,,forgot one",
    "2026/03/01 10:06:00,c@x.org,Mr Shah,Team 7,5,5,5,",
  ].join("\n");
  const r = readScores(csv);
  assert.equal(r.shape, "long");
  assert.deepEqual(r.criteria, ["Innovation (1-10)", "Feasibility (1-10)", "Pitch (1-10)"]);
  const rao = r.scores.find((s) => s.judge === "Dr Rao");
  assert.equal(rao.score, 18, "the later resubmission wins");
  assert.equal(r.scores.filter((s) => s.team === "Team 7").length, 3, "\"team 7 \" is Team 7");
  assert.ok(!r.scores.some((s) => s.team === "Blue Owls"), "COI and a partial total are both left out");
  const text = r.notes.map((n) => n.text).join(" | ");
  assert.match(text, /entered twice/); assert.match(text, /conflict of interest/); assert.match(text, /incomplete/);
});

test("a wide sheet pasted from a spreadsheet: one row per team, a column per judge, blanks not assigned", () => {
  const tsv = "Project\tAnand\tBela\tChen\tComments\nSolar dryer\t78\t\t70\tnice\nWater ATM\t\t65\t72\t\nCrop app\t88\t70\t\t\n";
  const r = readScores(tsv);
  assert.equal(r.shape, "wide");
  assert.equal(r.scores.length, 6);
  assert.deepEqual([...new Set(r.scores.map((s) => s.judge))].sort(), ["Anand", "Bela", "Chen"]);
});

test("a judge who scored out of 10 while the rest used 100 is rescaled, not treated as harsh", () => {
  const rows = ["Team,Judge,Score"];
  const teams = ["A", "B", "C", "D", "E", "F"], truth = { A: 85, B: 80, C: 75, D: 70, E: 65, F: 60 };
  teams.forEach((t, i) => {
    rows.push(`${t},P,${truth[t] + (i % 2 ? 2 : -2)}`, `${t},Q,${truth[t] + 3}`);
    rows.push(`${t},R,${((truth[t] - 1) / 10).toFixed(1)}`); // thinks the form is out of 10
  });
  const csv = rows.join("\n");
  assert.deepEqual(scaleMismatch(readScores(csv).scores), [{ judge: "R", factor: 10 }]);
  const r = rankSheet(csv, { reps: 100 });
  assert.equal(r.teams[0].name, "A");
  assert.ok(r.judges.every((j) => Math.abs(j.leniency) < 5), "nobody looks 70 points harsh after the fix");
  // and nobody is flagged when all judges use the same scale but differ in taste
  const fair = csv.replace(/,R,(\d+\.\d)/g, (_, x) => `,R,${Math.round(Number(x) * 10 - 8)}`);
  assert.deepEqual(scaleMismatch(readScores(fair).scores), []);
});

test("the organiser is told when the winner is a coin toss, and when rooms share no judge", () => {
  const close = ["Team,Judge,Score", "A,j1,80", "A,j2,79", "B,j1,79", "B,j2,80", "C,j1,60", "C,j2,62"].join("\n");
  const r = rankSheet(close, { reps: 200 });
  assert.match(r.verdict, /Too close to call/);
  assert.match(r.verdict, /final round/);
  const rooms = ["Team,Judge,Score", "A,j1,80", "B,j1,70", "C,j2,90", "D,j2,60"].join("\n");
  assert.equal(groups(readScores(rooms).scores).length, 2);
  assert.ok(rankSheet(rooms, { reps: 50 }).notes.some((n) => n.kind === "groups"));
  const csv = toCSV(r);
  assert.match(csv.split("\n")[0], /chance of being first/);
});

test("readable errors instead of a wrong ranking", () => {
  assert.throws(() => rankSheet("Team,Judge,Score\nA,j1,80\nB,j1,70"), /Only one judge/);
  assert.throws(() => readScores("Team,Judge,Notes\nA,j1,good"), /No score column/);
  assert.throws(() => readScores("just one line"), /header row/);
});
