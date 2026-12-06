# Commercial terms — one page, paste into a contract or an email

> 商用和"做得好"的区别，全在这一页。
> 客户买的不是代码，是"出错的时候谁负责、负责到什么程度"。这一段不写清，专业客户不会签；
> 写了，反而更容易成交——因为愿意写的卖家极少。
>
> 用法：作为 Upwork 合同的附件，或第一封回复的第二段。不要整段照抄，删掉不适用的条目。

---

## 1 · Scope

I deliver a calculation tool for the model and the standard named in the order. The
deliverables are listed in the order and nowhere else. Anything not listed is a change,
quoted separately before it is started.

## 2 · The gate before anything else

Before I change a single line, I reproduce **your** worked example and return the comparison.
If my result does not match yours to the digit you specify, one of two things is true — your
example has an error, or my implementation does. We find out which, on the first day, at no
cost to you. If we cannot resolve it, the order is cancelled and no fee is due.

This is the only clause in this document I will not negotiate, because it is the one that
protects both of us.

## 3 · What this is not

- **Not a signed design document.** My output is a calculation and the evidence behind it.
  It is not a stamped drawing, and it does not replace review by a licensed engineer where
  your jurisdiction requires one.
- **Not a substitute for the standard.** I implement the clauses named in the order. I do
  not audit your procedure, and I do not rule on which clause applies to your case — that
  is your engineer's call, and I will ask when it is ambiguous.
- **Not a validated product for safety-critical use.** Nothing here is certified, and no
  claim of certification is made anywhere.

## 4 · Known limits, stated up front

For the IEC 60909 module, the following are **outside** the model, and appear on the last
page of every study: meshed networks, motor and generator contributions, the minimum-current
case used for protection grading, and the thermal equivalent current Ith. If your job needs
any of them, say so before the order and I will tell you honestly whether I can do it.

## 5 · Acceptance

Delivered when: (a) your reference example is reproduced within the tolerance agreed in the
order, (b) the test suite passes on a clean install, and (c) the handover note lists what the
tool does, what it does not, and the three commands that verify it. Nothing else is required
of either side.

## 6 · Revisions

One round of revisions inside the agreed scope, within 14 days of delivery, is included.
A revision is a correction or an adjustment of a number already in the model. A new clause,
a new standard, or a new deliverable is a change, not a revision.

## 7 · Warranty

For 30 days after delivery I fix, at no charge, any defect where the tool disagrees with the
formula or clause it claims to implement. I do not warrant that the tool suits a purpose
outside the scope in section 1.

## 8 · Liability

My liability under an order is limited to the fee paid for that order. I carry no liability
for downstream decisions, construction cost, outage cost, or consequential loss. Where your
jurisdiction does not allow that limit, liability is limited to the smallest amount it permits.

If that is not acceptable to you, this is the wrong seller — a firm with professional indemnity
insurance is the right one, and I will say so rather than sign something I cannot back.

## 9 · Confidentiality and data

NDA on request. Work runs on my own machine; client data is not uploaded to a third-party
service and is deleted within 30 days of the order closing, except the deliverables themselves.
I do not reuse client models, parameters, or results in other work or in any portfolio without
written permission — anonymised or not.

## 10 · Intellectual property

On final payment, the source code written for you, its tests and its documentation are yours,
to use, modify and hand to your own IT. I retain the right to reuse generic components
(unit handling, workbook I/O, report assembly) in other work, and I retain no right to your
model or your data.

---

## The paragraph I put in a proposal when the job is under $1,000

> Before I quote, one thing: I reproduce your example first and send back the delta. If it
> matches, we go ahead; if it does not, you have learned something about your own sheet for
> free and we part on good terms. Sections 3 and 4 of my terms say plainly what this tool is
> not — read them before you decide, not after.
