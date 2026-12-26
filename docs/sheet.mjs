// Fair ranking from the score sheet an event already has. Runs in the browser and in Node; no dependencies.
// Mirrors scoring.py (fit, groups, fragile winner) and adds what real sheets need: reading the many
// shapes a score sheet comes in, cleaning names and scores, and saying how sure the winner is.

// ---------- reading ----------
export function readTable(text) {
  text = String(text).replace(/^\uFEFF/, "");
  const first = text.split(/\r?\n/, 1)[0];
  const count = (c) => (first.match(new RegExp(c === "|" ? "\\|" : c, "g")) || []).length;
  const sep = ["\t", ";", ","].sort((a, b) => count(b) - count(a))[0];
  const rows = [];
  let row = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"' && cell === "") quoted = true;
    else if (ch === sep) { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      if (row.some((c) => c.trim() !== "")) rows.push(row);
      row = [];
    } else cell += ch;
  }
  row.push(cell);
  if (row.some((c) => c.trim() !== "")) rows.push(row);
  if (rows.length < 2) throw new Error("The sheet needs a header row and at least one row of scores.");
  const header = rows[0].map((h) => h.trim());
  return { header, rows: rows.slice(1).map((r) => header.map((_, i) => (r[i] ?? "").trim())), sep };
}

const norm = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, "");
const TEAM = ["team", "teamname", "entry", "project", "projectname", "proposal", "startup", "applicant", "candidate", "submission", "paper", "group", "participant", "entrant", "pitch", "idea", "title", "school", "company"];
const JUDGE = ["judge", "judgename", "yourname", "name", "reviewer", "evaluator", "assessor", "panelist", "panellist", "jury", "juror", "mentor", "examiner", "grader", "marker", "emailaddress", "email", "username"];
const TOTAL = ["total", "totalscore", "score", "overall", "overallscore", "points", "marks", "rating", "grade", "final", "finalscore", "sum"];
const TIME = ["timestamp", "time", "submittedat", "date", "completed", "endtime", "starttime"];
const SKIP = ["comment", "comments", "feedback", "notes", "remarks", "strengths", "weaknesses", "suggestions", "id", "room", "track", "category", "round", "table", "slot"];
const ABSENT = /^(n\/?a|na|none|nil|-+|—|absent|abstain|abstained|coi|conflict|recused|skip|skipped|not scored|did not score|dns|x|\?)$/i;

function findCol(header, names, taken = new Set()) {
  const h = header.map(norm);
  for (const n of names) { const i = h.findIndex((x, k) => x === n && !taken.has(k)); if (i >= 0) return i; }
  for (const n of names) { const i = h.findIndex((x, k) => !taken.has(k) && n.length > 3 && (x.startsWith(n) || x.endsWith(n))); if (i >= 0) return i; }
  return -1;
}

// "8", "8.5", "8,5", "85%", "8/10", "8 out of 10", "7 (good)" -> number; blanks and "N/A", "COI" -> null.
export function parseScore(raw) {
  const s = String(raw ?? "").trim();
  if (!s || ABSENT.test(s)) return { value: null, absent: true };
  let m = s.match(/^(-?\d+(?:[.,]\d+)?)\s*(?:\/|out of|of)\s*(\d+(?:[.,]\d+)?)$/i);
  if (m) return { value: num(m[1]), outOf: num(m[2]) };
  m = s.match(/^(-?\d+(?:[.,]\d+)?)\s*%$/);
  if (m) return { value: num(m[1]), outOf: 100 };
  m = s.match(/^(-?\d+(?:[.,]\d+)?)(?:\s*[(\-–:].*)?$/);
  if (m) return { value: num(m[1]) };
  return { value: null, bad: true };
}
const num = (x) => Number(String(x).replace(",", "."));

function cleanName(s) { return String(s).replace(/\s+/g, " ").trim(); }

// Returns { scores: [{team, judge, score}], shape, notes, criteria }.
export function readScores(text, opts = {}) {
  const { header, rows } = readTable(text);
  const notes = [];
  const taken = new Set();
  let team = opts.team != null ? header.indexOf(opts.team) : findCol(header, TEAM, taken);
  if (team >= 0) taken.add(team);
  let judge = opts.judge != null ? header.indexOf(opts.judge) : findCol(header, JUDGE, taken);
  if (judge >= 0) taken.add(judge);
  const time = findCol(header, TIME, taken);
  if (time >= 0) taken.add(time);

  // wide sheet: one row per team, one column per judge
  const numericShare = (i) => {
    let n = 0, filled = 0;
    for (const r of rows) { const p = parseScore(r[i]); if (r[i] !== "") filled++; if (p.value != null) n++; }
    return filled ? n / filled : 0;
  };
  const otherCols = header.map((_, i) => i).filter((i) => !taken.has(i) && !SKIP.some((k) => norm(header[i]) === k || norm(header[i]).startsWith(k)));
  const numericCols = otherCols.filter((i) => numericShare(i) >= 0.8);

  if (judge < 0) {
    if (team < 0) team = 0;
    const cols = numericCols.filter((i) => i !== team);
    if (cols.length < 2) throw new Error("Could not find who judged. Use columns like Team, Judge, Score; or one row per team with a column per judge.");
    const scores = [];
    for (const r of rows) for (const i of cols) {
      const p = parseScore(r[i]);
      if (p.value != null) scores.push({ team: cleanName(r[team]), judge: cleanName(header[i]), score: scaled(p) });
    }
    notes.push({ level: "info", text: `Read as one row per ${header[team] || "team"}, one column per judge (${cols.length} judges).` });
    return finish(scores, "wide", notes, []);
  }
  if (team < 0) throw new Error(`Found the judge column ("${header[judge]}") but not the team column. Name it Team, Project or Entry.`);

  // long sheet: a total column, or several criteria to add up
  let total = opts.total != null ? header.indexOf(opts.total) : findCol(header, TOTAL, taken);
  if (total >= 0 && numericShare(total) < 0.8) total = -1;
  let criteria = [];
  if (total < 0) {
    criteria = numericCols;
    if (!criteria.length) throw new Error("No score column found: name it Score or Total, or give one column per criterion.");
    notes.push({ level: "info", text: criteria.length === 1 ? `Score column: "${header[criteria[0]]}".` : `No total column, so the ${criteria.length} criteria are added up: ${criteria.map((i) => `"${header[i]}"`).join(", ")}.` });
  } else notes.push({ level: "info", text: `Score column: "${header[total]}".` });
  const weights = opts.weights || {};

  // keep the latest entry when a judge submitted the same team twice (forms let people resubmit)
  const latest = new Map();
  let bad = 0, absent = 0, resubmitted = 0;
  rows.forEach((r, k) => {
    const t = cleanName(r[team]), j = cleanName(r[judge]);
    if (!t || !j) return;
    let s;
    if (total >= 0) {
      const p = parseScore(r[total]);
      if (p.value == null) { p.absent ? absent++ : bad++; return; }
      s = scaled(p);
    } else {
      let sum = 0, any = false, missing = false;
      for (const i of criteria) {
        const p = parseScore(r[i]);
        if (p.value == null) { missing = true; continue; }
        sum += scaled(p) * (weights[header[i]] ?? 1); any = true;
      }
      if (!any) { absent++; return; }
      if (missing) { bad++; return; } // a partial total would look like a harsh score
      s = sum;
    }
    const key = norm(t) + "\u0000" + norm(j);
    const when = time >= 0 ? Date.parse(r[time]) : NaN;
    const prev = latest.get(key);
    if (prev) resubmitted++;
    if (!prev || !(when < prev.when)) latest.set(key, { team: t, judge: j, score: s, when: Number.isNaN(when) ? k : when });
  });
  if (resubmitted) notes.push({ level: "warn", text: `${resubmitted} score(s) were entered twice by the same judge for the same team; the latest one is used.` });
  if (absent) notes.push({ level: "info", text: `${absent} row(s) marked absent, conflict of interest or blank: left out, not counted as zero.` });
  if (bad) notes.push({ level: "warn", text: `${bad} row(s) with an unreadable or incomplete score were left out (a missing criterion would make a partial total look harsh).` });
  return finish([...latest.values()].map(({ team, judge, score }) => ({ team, judge, score })), "long", notes, criteria.map((i) => header[i]));
}

function scaled(p) { return p.outOf ? (100 * p.value) / p.outOf : p.value; }

function finish(scores, shape, notes, criteria) {
  // the same team or judge typed two ways ("Team 7", "team 7 ") becomes one
  for (const key of ["team", "judge"]) {
    // show the spelling used most often (ties: the first one seen)
    const spellings = new Map();
    for (const s of scores) {
      const k = norm(s[key]);
      if (!spellings.has(k)) spellings.set(k, new Map());
      const m = spellings.get(k); m.set(s[key], (m.get(s[key]) ?? 0) + 1);
    }
    const seen = new Map(), merged = new Set();
    for (const [k, m] of spellings) {
      const best = [...m].reduce((a, b) => (b[1] > a[1] ? b : a))[0];
      seen.set(k, best);
      for (const name of m.keys()) if (name !== best) merged.add(`"${name}" = "${best}"`);
    }
    for (const s of scores) s[key] = seen.get(norm(s[key]));
    if (merged.size) notes.push({ level: "info", text: `Treated as the same ${key}: ${[...merged].slice(0, 6).join(", ")}${merged.size > 6 ? "…" : ""}.` });
  }
  if (!scores.length) throw new Error("No readable scores in the sheet.");
  return { scores, shape, notes, criteria };
}

// ---------- judges on the wrong scale ----------
// A judge who scored out of 10 while everyone else used 100 is not harsh, they misread the form. The
// leniency model would treat them as 80 points harsh and their scores as nearly flat. Detected when a
// judge's highest score sits below the other judges' typical lowest, by a factor that is a power of ten
// or a common scale ratio.
export function scaleMismatch(scores) {
  const by = groupBy(scores, (s) => s.judge);
  if (by.size < 3) return [];
  const stats = [...by].map(([j, v]) => ({ j, max: Math.max(...v.map((s) => s.score)), med: median(v.map((s) => s.score)), n: v.length }));
  const out = [];
  for (const s of stats) {
    const others = stats.filter((o) => o !== s);
    const otherMed = median(others.map((o) => o.med)), otherLowMax = median(others.map((o) => o.max));
    if (s.max <= 0 || s.n < 2) continue;
    for (const f of [10, 20, 5, 4, 2]) {
      // their scores times f look like everyone else's, and unscaled they are far outside
      if (s.max * 1.05 < otherMed / 1.5 && Math.abs(Math.log((s.med * f) / otherMed)) < Math.log(1.6) && s.max * f <= otherLowMax * 1.25) {
        out.push({ judge: s.j, factor: f });
        break;
      }
    }
  }
  return out;
}

export function applyScale(scores, fixes) {
  const f = new Map(fixes.map((x) => [x.judge, x.factor]));
  return scores.map((s) => (f.has(s.judge) ? { ...s, score: s.score * f.get(s.judge) } : s));
}

// ---------- the model (same as scoring.py) ----------
export function fit(scores, shrink = 1, rounds = 2000, tol = 1e-9, start = null) {
  const ix = index(scores);
  const len = fitIndexed(ix, scores.map((s) => s.score), shrink, rounds, tol, start ? ix.judges.map((j) => start.get(j) ?? 0) : null);
  return { quality: new Map(ix.teams.map((t, i) => [t, len.q[i]])), lenient: new Map(ix.judges.map((j, i) => [j, len.l[i]])) };
}

function index(scores) {
  const tIx = new Map(), jIx = new Map();
  const ti = new Int32Array(scores.length), ji = new Int32Array(scores.length);
  scores.forEach((s, k) => {
    if (!tIx.has(s.team)) tIx.set(s.team, tIx.size);
    if (!jIx.has(s.judge)) jIx.set(s.judge, jIx.size);
    ti[k] = tIx.get(s.team); ji[k] = jIx.get(s.judge);
  });
  const nt = new Float64Array(tIx.size), nj = new Float64Array(jIx.size);
  for (let k = 0; k < scores.length; k++) { nt[ti[k]]++; nj[ji[k]]++; }
  return { teams: [...tIx.keys()], judges: [...jIx.keys()], ti, ji, nt, nj };
}

// Alternating least squares on arrays: quality = mean(score - leniency), leniency = sum(score - quality) / (n + shrink).
function fitIndexed(ix, y, shrink, rounds, tol, l0) {
  const { ti, ji, nt, nj } = ix, K = y.length;
  const q = new Float64Array(nt.length), l = l0 ? Float64Array.from(l0) : new Float64Array(nj.length), acc = new Float64Array(nj.length);
  for (let r = 0; r < rounds; r++) {
    q.fill(0);
    for (let k = 0; k < K; k++) q[ti[k]] += y[k] - l[ji[k]];
    for (let t = 0; t < q.length; t++) q[t] /= nt[t];
    acc.fill(0);
    for (let k = 0; k < K; k++) acc[ji[k]] += y[k] - q[ti[k]];
    let moved = 0;
    for (let j = 0; j < l.length; j++) { const v = acc[j] / (nj[j] + shrink); moved = Math.max(moved, Math.abs(v - l[j])); l[j] = v; }
    if (moved < tol) break;
  }
  return { q, l };
}

export function averages(scores) {
  return new Map([...groupBy(scores, (s) => s.team)].map(([t, v]) => [t, v.reduce((a, s) => a + s.score, 0) / v.length]));
}

export const ranking = (values) => [...values.keys()].sort((a, b) => values.get(b) - values.get(a) || String(a).localeCompare(String(b)));

export function groups(scores) {
  const parent = new Map();
  const find = (x) => { if (!parent.has(x)) parent.set(x, x); while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  for (const s of scores) parent.set(find("t:" + s.team), find("j:" + s.judge));
  const out = new Map();
  for (const s of scores) { const r = find("t:" + s.team); if (!out.has(r)) out.set(r, new Set()); out.get(r).add(s.team); }
  return [...out.values()].sort((a, b) => b.size - a.size);
}

export function fragileWinner(scores) {
  const { quality, lenient } = fit(scores);
  const winner = ranking(quality)[0];
  const changes = {};
  for (const j of [...new Set(scores.map((s) => s.judge))].sort()) {
    const rest = scores.filter((s) => s.judge !== j);
    if (!rest.some((s) => s.team === winner)) continue;
    const other = ranking(fit(rest, 1, 2000, 1e-7, lenient).quality)[0];
    if (other !== winner) changes[j] = other;
  }
  return changes;
}

// How sure is the order? A fitted top score is partly luck (the winner's curse): the team on top is often
// the one whose noise ran high. So each team's fitted quality is pulled towards the average by as much as
// its noise could explain (empirical Bayes), and likely true qualities are drawn around that. Uncertainty
// in the judges' habits is included by refitting on resampled residuals before each draw.
export function confidence(scores, reps = 400, seed = 1) {
  const ix = index(scores), y = scores.map((s) => s.score), T = ix.teams.length;
  const base = fitIndexed(ix, y, 1, 5000, 1e-10, null);
  const fitted = y.map((_, k) => base.q[ix.ti[k]] + base.l[ix.ji[k]]);
  const resid = y.map((v, k) => v - fitted[k]);
  const dof = scores.length - T - ix.judges.length + 1;
  const sigma2 = resid.reduce((a, e) => a + e * e, 0) / Math.max(1, dof);
  const inflate = dof > 0 ? Math.sqrt(scores.length / dof) : 1;
  // standard error of each team's quality: its own scores, plus how well its judges' habits are known
  const se2 = new Float64Array(T);
  for (let k = 0; k < y.length; k++) se2[ix.ti[k]] += sigma2 / (ix.nj[ix.ji[k]] + 1);
  for (let t = 0; t < T; t++) se2[t] = sigma2 / ix.nt[t] + se2[t] / (ix.nt[t] * ix.nt[t]);
  const mean = base.q.reduce((a, v) => a + v, 0) / T;
  const varQ = base.q.reduce((a, v) => a + (v - mean) ** 2, 0) / Math.max(1, T - 1);
  const tau2 = Math.max(varQ - se2.reduce((a, v) => a + v, 0) / T, 1e-9);
  let x = seed >>> 0;
  const rand = () => { x = (x + 0x6d2b79f5) >>> 0; let t = x; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const gauss = () => Math.sqrt(-2 * Math.log(rand() + 1e-300)) * Math.cos(2 * Math.PI * rand());
  const wins = new Float64Array(T), top3 = new Float64Array(T), fake = new Float64Array(y.length), draw = new Float64Array(T);
  for (let r = 0; r < reps; r++) {
    for (let k = 0; k < y.length; k++) fake[k] = fitted[k] + inflate * resid[Math.floor(rand() * resid.length)];
    const { q } = fitIndexed(ix, fake, 1, 500, 1e-6, base.l);
    const m = q.reduce((a, v) => a + v, 0) / T;
    for (let t = 0; t < T; t++) {
      const w = tau2 / (tau2 + se2[t]);
      // q already carries the sampling noise once, so shrink it and add only the remaining posterior spread
      draw[t] = m + w * (q[t] - m) + Math.sqrt(Math.max(0, w * se2[t] - w * w * se2[t])) * gauss();
    }
    const order = [...draw.keys()].sort((a, b) => draw[b] - draw[a]);
    wins[order[0]]++;
    for (const t of order.slice(0, 3)) top3[t]++;
  }
  const asMap = (arr) => new Map(ix.teams.map((t, i) => [t, arr[i] / reps]).filter(([, p]) => p > 0));
  return { win: asMap(wins), top3: asMap(top3), noiseSd: Math.sqrt(sigma2) };
}

// ---------- the whole job ----------
export function rankSheet(text, opts = {}) {
  const read = readScores(text, opts);
  const notes = [...read.notes];
  let scores = read.scores;
  const mismatch = scaleMismatch(scores);
  const fixScale = opts.fixScale ?? true;
  if (mismatch.length) {
    notes.push({ level: "warn", text: `${mismatch.map((m) => `${m.judge} seems to have scored on a scale ${m.factor} times smaller than everyone else`).join("; ")}. ${fixScale ? "Their scores are multiplied to match. Untick this if it is wrong." : "Not corrected."}`, kind: "scale" });
    if (fixScale) scores = applyScale(scores, mismatch);
  }
  const teams = new Set(scores.map((s) => s.team)), judges = new Set(scores.map((s) => s.judge));
  if (judges.size < 2) throw new Error("Only one judge in the sheet: there is nothing to adjust. The plain order is the only order.");
  const raw = averages(scores), { quality, lenient } = fit(scores);
  const rawPlace = new Map(ranking(raw).map((t, i) => [t, i + 1]));
  const counts = groupBy(scores, (s) => s.team), jcounts = groupBy(scores, (s) => s.judge);
  const conf = confidence(scores, opts.reps ?? 400);
  const grp = groups(scores);
  if (grp.length > 1) notes.push({ level: "warn", text: `The teams fall into ${grp.length} groups with no judge in common (sizes ${grp.map((g) => g.size).join(", ")}). Teams in different groups cannot be compared fairly by any method: have one judge score a few teams from each group.`, kind: "groups" });
  const thin = [...counts].filter(([, v]) => v.length === 1).map(([t]) => t);
  if (thin.length) notes.push({ level: "warn", text: `${thin.length} team(s) have only one score, so one judge's mood decides their place: ${thin.slice(0, 5).join(", ")}${thin.length > 5 ? "…" : ""}.` });
  const lone = [...jcounts].filter(([, v]) => v.length === 1).map(([j]) => j);
  if (lone.length) notes.push({ level: "info", text: `${lone.length} judge(s) scored a single team, so their habit cannot be measured; their score counts nearly as given.` });
  const fragile = fragileWinner(scores);
  const order = ranking(quality);
  const winP = conf.win.get(order[0]) ?? 0;
  return {
    shape: read.shape, criteria: read.criteria, notes, mismatch, fixScale,
    n: { scores: scores.length, teams: teams.size, judges: judges.size },
    teams: order.map((t, i) => ({ name: t, place: i + 1, adjusted: quality.get(t), raw: raw.get(t), rawPlace: rawPlace.get(t), scores: counts.get(t).length, win: conf.win.get(t) ?? 0, top3: conf.top3.get(t) ?? 0 })),
    judges: [...lenient].sort((a, b) => a[1] - b[1]).map(([j, v]) => ({ name: j, leniency: v, count: jcounts.get(j).length })),
    groups: grp.map((g) => [...g]), fragile, noiseSd: conf.noiseSd,
    verdict: verdict(order[0], winP, conf.win),
  };
}

function verdict(first, winP, win) {
  if (winP >= 0.9) return `${first} wins clearly: first in ${Math.round(100 * winP)}% of re-runs with the scores' own noise.`;
  const contenders = [...win].filter(([, p]) => p >= 0.05).sort((a, b) => b[1] - a[1]);
  const list = contenders.map(([t, p]) => `${t} (${Math.round(100 * p)}%)`).join(", ");
  if (contenders.length >= 2 && contenders[0][1] < 0.7)
    return `Too close to call. Chance of being truly first: ${list}. A short final round between them would settle it more fairly than the decimals.`;
  return `${first} is probably the best (${Math.round(100 * winP)}% of re-runs with the scores' own noise), not certainly. Also in contention: ${contenders.filter(([t]) => t !== first).map(([t, p]) => `${t} (${Math.round(100 * p)}%)`).join(", ") || "none above 5%"}.`;
}

export function toCSV(result) {
  const q = (s) => (/[",\n]/.test(s) ? `"${String(s).replace(/"/g, '""')}"` : s);
  const lines = [["place", "team", "adjusted score", "plain average", "plain place", "scores", "chance of being first"].join(",")];
  for (const t of result.teams) lines.push([t.place, q(t.name), t.adjusted.toFixed(2), t.raw.toFixed(2), t.rawPlace, t.scores, (100 * t.win).toFixed(0) + "%"].join(","));
  return lines.join("\n");
}

function groupBy(xs, key) { const m = new Map(); for (const x of xs) { const k = key(x); if (!m.has(k)) m.set(k, []); m.get(k).push(x); } return m; }
function median(xs) { const s = [...xs].sort((a, b) => a - b), n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : NaN; }
