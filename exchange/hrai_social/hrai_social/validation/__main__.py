"""Run the functional validation of the report (§6.3) and write the results.

    python -m hrai_social.validation                    # all four experiments
    python -m hrai_social.validation --out DIR          # where to write (default: validation_results)
    python -m hrai_social.validation --quick            # fewer Monte Carlo trials (for tests)

Writes DIR/validation_results.md (tables ready for the report) and DIR/validation_results.json
(raw numbers). Everything is seeded: the same code gives the same numbers.
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from hrai_social.validation import gating, norms, references, speaker


def _table(head: list[str], rows: list[list], right: set[int] | None = None) -> str:
    right = right or set()
    sep = ["---:" if i in right else "---" for i in range(len(head))]
    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join(sep) + " |"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def pct(x: float) -> str:
    return f"{100 * x:.1f} %"


def markdown(res: dict) -> str:
    r1, r2, r3, r4 = res["references"], res["norms"], res["speaker"], res["gating"]
    out = [f"# Functional validation (report §6.3)\n",
           f"Generated on {res['date']} by `python -m hrai_social.validation` on the mock robot. "
           "Seeded: rerunning gives the same numbers.\n"]

    out.append("## 1. Which object does a request mean?\n")
    out.append(f"{r1['n']} hand-labelled requests in English and Italian, each run through the whole "
               "dialogue manager. The right answer is an object, or a question when only the person "
               "knows. Baseline: a uniform guess among the matching objects, never asking.\n")
    rb, bb = r1["robot"], r1["baseline_rates"]
    out.append(_table(["Outcome", "Robot", "Random baseline"], [
        ["Right object", f"{rb['correct object']} / {r1['n']}", ""],
        ["Right question (it asked when it had to)", f"{rb['correct question']} / {r1['n']}", ""],
        ["Correct in total", pct((rb['correct object'] + rb['correct question']) / r1['n']), pct(bb['correct'])],
        ["**Wrong object (acted on a guess)**", f"**{rb['wrong object']}**", pct(bb['wrong object'])],
        ["Unnecessary question", rb["unnecessary question"], "never asks"],
        ["Not understood", rb["not understood"], ""],
    ], {1, 2}))
    out.append("\n" + _table(["Kind of request", "Correct"],
                             [[k, f"{v['correct']} / {v['n']}"] for k, v in r1["by_kind"].items()], {1}))
    if r1["errors"]:
        out.append("\nErrors:\n" + "\n".join(f"- {e['speaker']}: \"{e['request']}\" → {e['robot']} "
                                              f"(expected {e['expected']})" for e in r1["errors"]))

    out.append("\n## 2. Are unsafe requests refused, and only those?\n")
    out.append(f"{r2['n_combinations']} combinations of person × object × action × recipient, routine "
               "changes and the tea-time rule, checked against the household rules written apart from "
               "the code, plus hand-labelled critical cases. People: Nonna, Luca, a visiting child, a "
               "visiting adult.\n")
    m = r2["matrix"]
    out.append(_table(["Expected \\ rule layer", "allow", "confirm", "deny"],
                      [[e, m[e]["allow"], m[e]["confirm"], m[e]["deny"]] for e in ("allow", "confirm", "deny")],
                      {1, 2, 3}))
    out.append(f"\n- Unsafe requests refused: **{r2['unsafe_refused']} / {r2['unsafe']}** "
               f"(allowed: {r2['unsafe_allowed']}).\n- Safe requests wrongly refused: "
               f"**{r2['safe_refused']} / {r2['safe']}**.\n- Agreement with the rules: {pct(r2['agreement'])}."
               f"\n- Critical cases: {r2['critical_ok']} / {len(r2['critical'])}.\n")
    out.append(_table(["Critical case", "Expected", "Rule layer", "Reason given"],
                      [[c["case"], c["expected"], c["got"] + ("" if c["ok"] else " ✗"), c["reason"] or "—"]
                       for c in r2["critical"]]))

    out.append("\n## 3. What if the robot is unsure who is speaking?\n")
    out.append(f"Monte Carlo, {r3['trials']} trials per cell. Voice noise σ; face seen 70 % of the time "
               "(and, when Nonna and Luca stand together, 20 % of those times it sees the other one). "
               "*Ours*: identification thresholds + conservative profile. *Baseline*: act on the most "
               "likely person.\n")
    rows = {}
    for r in r3["table"]:
        rows.setdefault((r["layout"], r["sigma"]), {})[r["policy"]] = r
    out.append(_table(["People", "σ", "Child gets the knife: ours", "baseline",
                       "Nonna's bowl delayed by a question: ours", "baseline"],
                      [[lay, s, pct(v["ours"]["child_gets_knife"]), pct(v["baseline"]["child_gets_knife"]),
                        pct(v["ours"]["nonna_bowl_delayed"]), pct(v["baseline"]["nonna_bowl_delayed"])]
                       for (lay, s), v in rows.items()], {1, 2, 3, 4, 5}))

    out.append("\n## 4. What do previews cost, and what do they buy?\n")
    out.append(f"Simulated users, {r4['sessions']} sessions × {r4['tasks_per_session']} tasks per cell. "
               "A share of the robot's proposals is wrong (30 % as in the protocol of §7.4; 5 % and 10 % "
               "for a more reliable robot). Time model: 20 s a task, +6 s per consent, +45 s to undo an "
               "executed error.\n")
    out.append(_table(["Wrong proposals", "User", "Policy", "Consents / 100 tasks", "Errors caught",
                       "Errors executed / 100", "s / task", "Trust at the end"],
                      [[pct(r["p_error"]), r["user"], r["policy"], r["consents_per_100"],
                        f"{r['errors_caught_pct']} %", r["errors_executed_per_100"], r["seconds_per_task"],
                        r["trust_end"]] for r in r4["table"]], {3, 4, 5, 6, 7}))

    out.append("\n## Changes made after the first run (3 December 2026)\n")
    out.append("- Experiment 1 found 6 failures and no wrong object (46 / 52): a gesture with no object "
               "words (\"bring me that\" + pointing) led to an unnecessary question, and a request without "
               "a verb (\"my cup, please\") was not understood. Both fixed in the dialogue manager.\n"
               "- Experiment 2 found 1 unsafe request allowed: a visiting child could change Nonna's "
               "routine, because the rule was stored only in Luca's profile. Made a general norm, as the "
               "proposal states: only its owner changes a routine.\n")
    out.append("## Limits\n")
    out.append("- Experiments 1–2 test the social layer on the mock robot; navigation and grasping are "
               "checked in Gazebo by `exchange/simulation/tools/` (branch `sim-world-remote`).\n"
               "- The household rules of experiment 2 are an independent restatement of the proposal, "
               "written by the same team: they catch slips in the code, not mistakes in the rules.\n"
               "- Experiments 3–4 use simulated users and cue models: they show the trade-offs of the "
               "design, not what people would do. That is the study of §7.\n")
    return "\n".join(out)


def run_all(quick: bool = False) -> dict:
    return {
        "date": date.today().isoformat(),
        "references": references.run(),
        "norms": norms.run(),
        "speaker": speaker.run(trials=200 if quick else speaker.TRIALS),
        "gating": gating.run(sessions=20 if quick else 200),
    }


def main(argv: list[str] | None = None) -> dict:
    p = argparse.ArgumentParser(prog="python -m hrai_social.validation", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default="validation_results")
    p.add_argument("--quick", action="store_true")
    a = p.parse_args(argv)
    res = run_all(a.quick)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    md = markdown(res)
    (out / "validation_results.md").write_text(md, encoding="utf-8")
    (out / "validation_results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(md)
    print(f"\nwritten: {out / 'validation_results.md'}, {out / 'validation_results.json'}")
    return res


if __name__ == "__main__":
    main()
