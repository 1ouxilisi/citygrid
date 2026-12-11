# Compiling grid-planning codes into an auditable calculation chain

**An independently delivered project: citygrid 2.53.0 · 333 tests · Python · open source**

---

## One line

Compliance checking for urban distribution-grid planning is done by hand: someone reads the code, someone plugs numbers into a spreadsheet, someone fills the forms. I wrote the decision rules from GB 50293 / GB 50059 / GB 50613 into code. You give it city parameters; it returns a compliance package where every verdict traces back to the clause it came from.

## What I am looking for

Remote work in AI engineering or grid digitalisation. The scope is wider than this project: six years in applied AI — Python, LLMs, RAG, fine-tuning, agent tooling — plus Node and MySQL full-stack.

The value of this project is not what it could sell for. It is the one thing it proves: **give me a set of rules, and I will hand back something another person can verify.**

---

Contact: 1401360873@qq.com
Code: github.com/1ouxilisi/citygrid

---

## The problem is not automation. It is traceability.

This field does not lack fast calculators. It lacks the ability to answer one question under pressure: *when a reviewer asks why a number was judged this way, can you turn to the clause in ten seconds?*

So every verdict carries four things: the clause reference, the judgement expression, the actual value substituted, and — when it fails — the remediation and its **cost tier**. The same code, run by a second person, gives the same number. That is what "auditable" means, concretely.

## Three decisions only someone who has shipped this would agonize over

**One: hand the client a page of what the design does not achieve.**

A compliance table is for internal checking. A deviation note is what the client reads. What the client actually needs is: how far off, what closes the gap, and **at which cost tier** — site level (re-approval required), equipment level (procurement and an outage window), parameter level (change one number). That ordering is not a technical taxonomy; it is the approval path. The order on that page is the order of their meeting.

**Two: do not quote a remediation cost.**

The same fix can vary threefold depending on land acquisition conditions. Quoting a figure would be inventing one. The cost tier is not invented, and the tier is exactly what determines which process you enter. **Numbers where numbers are real; structure where they are not; never a fake number that looks professional.**

**Three: any approximation must state which way it errs.**

Public data does not give transformer unit counts, so the model approximates with an average station type. The approximation pushes N-1 reserve ratios up and single-station share down — meaning **reality is worse than the table, never better**. That sentence goes in the report. Without it, a client carries an optimistic number into a review.

## Two recent additions, each answering one question

**"Why should I believe you about my spreadsheet?"** — A compliance baseline across 20 real cities, public data only. The useful finding was not how many cities fail; it was **where the public record stops**: service area 95%, peak load 80%, transformer capacity only 15–30%. That line is exactly the boundary between planning from public documents and verifying against internal data.

**"If the code changes, does my result still hold?"** — `watch`: a case fingerprint combining parameters, a rules-file digest, and the code version. Tighten one limit and it reports "R03 changed from PASS 14.664 to FAIL 14.664" — the verdict flipped, the value did not. The code version is in the fingerprint because fixing a judgement bug changes verdicts while parameters and rules stay untouched. That is the change most easily missed and most important to disclose.

## What you can verify yourself

```
pip install -e .
python -m pytest citygrid/tests -q        # 333 passed
python -m citygrid check -c citygrid/examples/shanghai_shibei.json
python -m citygrid baseline               # public-data coverage, 20 cities
```

Short-circuit current follows IEC 60909 (equivalent voltage source) including the K_T transformer correction. Main worked example, hand-reproducible: `Ik″ = 38.08 kA`, κ = 1.355, ip = 73.0 kA. Without K_T: 37.6991 kA — a 1.015% gap, documented not hidden. CI: Python 3.9 / 3.11 / 3.12.

## Three bugs worth mentioning (all reproducible)

- **Matching by name silently dropped a rule.** The deviation note returned hand-written rule names ("10kV bus short-circuit, parallel") while the rule table used "10kV bus short-circuit (parallel)". Any lookup by name missed R07 without an error. Fixed by aligning on position — the worst kind of bug is the one that just returns one row less.
- **The delivery manifest hard-coded "expect 281 passed" while the real run was 310.** <!-- sync:skip historical, not current --> The client would have seen the mismatch on their first run. Changed to "all pass, 0 failed": numbers that expire do not belong in a deliverable.
- **The test count was hard-coded in eight outward-facing files and drifted three times in three months** (299 → 301 → 304 → 310). Wrote `scripts/sync_counts.py` to read pytest and rewrite every file. Any number maintained by memory will eventually be wrong.

## Where it honestly stops

- **0 stars on GitHub, no external users.** Nobody has run this on a real project — what I lack most, and why this page exists.
- 20 rules, at most 19 applicable per case. Short-circuit, reliability and economics are modelled in detail; **land acquisition, corridors and policy constraints are not in the code** — those need a qualified engineer. Built by one person: no team, no institution, no client case studies.