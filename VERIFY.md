# Verify this in three minutes

Five checks. Each one either reproduces a number or exposes a lie. If any of them fails
on your machine, that is more useful to me than a compliment — please open an issue.

You do not have to trust this README. Run it, then judge.

---

## 0 · Setup

```bash
git clone https://github.com/1ouxilisi/citygrid
cd citygrid
pip install -e . pytest
```

Python 3.9 / 3.11 / 3.12 are what CI runs. Anything older will fail on the f-strings.

---

## 1 · The test suite (about 8 s)

```bash
python3 -m pytest -q
```

**Expect:** `299 passed`

**If it fails:** the "299 tests" claim on the front page is false. Tell me. This is the
single most load-bearing number in the whole project, so it is the first thing to break
on purpose.

---

## 2 · The IEC 60909 module (about 1 s)

```bash
python3 -m citygrid sc -i citygrid/examples/iec60909_10kv.json
```

**Expect exactly:**

```
Zk   = 0.05612 + j0.15704 Ω　|Zk| = 0.16677 Ω
R/X  = 0.357
Ik'' = 38.08 kA
ip   = 73.0 kA　(κ = 1.355)
```

---

## 3 · Same number, by hand

Do this one yourself. It takes longer than reading it, which is the point.

**First without K_T** (the plain ukr impedance, everything a calculator can do):

| Step | Formula | Value |
|---|---|---|
| Grid, at 110 kV | `Z_Q = c·Un²/Ssc = 1.1·110²/5000` | 2.662 Ω |
| Referred to 10 kV | `× (10/110)²` | 0.00219 + j0.02189 Ω |
| One transformer | `Z_T = 0.105·10²/50` ; `R_T = 0.2·10²/50²` | 0.00800 + j0.20985 Ω |
| Two in parallel | `Z_T / 2` | 0.00400 + j0.10492 Ω |
| Cable path | `(0.125 + j0.080)·1.2/3` | 0.0500 + j0.0320 Ω |
| Plain total (no K_T) | sum | 0.05619 + j0.15881 Ω |

Then the correction factor, which is where the engine's number comes from:

| Step | Formula | Value |
|---|---|---|
| x_T on the transformer's own base | `X_T / (Un²/Sr) = 0.20985/2.0` | 0.10493 |
| **K_T** | `0.95·c/(1 + 0.6·x_T) = 0.95·1.1/(1+0.0630)` | **0.9831** |
| Transformer, corrected | `Z_T · K_T` | 0.00786 + j0.20630 Ω |
| Two in parallel | `Z / 2` | 0.00393 + j0.10315 Ω |
| **Total with K_T** | + grid + cable | **0.05612 + j0.15704 Ω**, \|Z\| = 0.16677 |
| **Ik″** | `1.1·10 / (√3·0.16677)` | **38.08 kA** |
| κ | `1.02 + 0.98·e^(−3·0.3574)` | 1.355 |
| **ip** | `1.355·√2·38.08` | **73.0 kA** |

Both paths are in the test suite: `apply_kt: false` gives 27.38 kA on the single-transformer
case, the default gives 27.80 kA, and the 1.55 % step is the factor above — not an error.

If your calculator disagrees with any row, my sheet is wrong and the module is wrong with
it. That is a real finding, not a nitpick.

---

## 4 · The urban grid example (about 1 s)

```bash
python3 -m citygrid check -c citygrid/examples/shanghai_shibei.json
```

The CLI prints in Chinese (the rule set it checks against is Chinese). Read the numbers,
not the words — the first line carries them in this order:

| Field | Expect |
|---|---|
| district / type | `上海市北供电区（urban）` |
| load | 5719.0 MW |
| 220 kV substations | 24 |
| 110 kV substations | 43 |
| 10 kV feeders | 954 |

Then 19 rule lines, of which 8 fail. The failures are the interesting part: 220 kV
capacity ratio 2.01 against a 1.7–2.0 band, 10 kV busbar 32.28 kA against a 25 kA limit.
A tool that reports everything green on a 5,719 MW district is lying to you.

---

## 5 · Cross-check one drawing against the report

Open `docs/screenshots/G-01-地理接线.png` (or any A2 sheet in the delivered package) and
count the 220 kV substations. Then compare with the 24 in check 4. If the drawing shows a
station the report does not count, the whole "deliverables cannot disagree" claim collapses.

---

## What you cannot verify — and I would rather say it

The Shanghai figures are **reconstructed from public planning data**, not taken from a
commissioned design. You can verify that they are internally consistent, that the rules
fire correctly, and that the arithmetic reproduces. You cannot verify that they are
"real", because they are not a deliverable of any specific project.

That is written in the README's 已知边界 §4 as well. It would be easier to leave it out. It is the one line that decides
whether the rest of this is worth reading.

---

## If you find something

Open an issue with the command, the output you got, and the output you expected. A
disagreement about a coefficient is worth more to me than a star.
