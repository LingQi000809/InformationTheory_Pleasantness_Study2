"""
Mini-test reliability: Pearson r between trial 1 and trial 2 (the same sequence).
Two tables: one value per chord, and one value per 0.25 s.

    python3 mini_test_reliability.py              every participant with a mini test
    python3 mini_test_reliability.py 001 004      only these participants

  pupil value   mean pupil change from baseline (mm, diameter minus the trial's baseline median),
                steadier eye, cleaned as in plot_trials.py
  pupil trend   direction only: in each chord window, is the pupil getting larger (+1) or smaller (-1)?
                (sign of a straight-line fit over the window). r on these +1/-1 values is the phi
                coefficient; the table also shows how often the two trials agree.
  slider        slider value, as in Study 1: 5-point moving median, then the mode

Per chord: each chord is summarised from 1 s after its onset to its end (REACTION_DELAY, as in
Study 1's analysis.ipynb), allowing for the delay of the pupil response and of moving the slider.
Per 0.25 s: the same measures on a 0.25 s grid from chord 1 to the end of the last chord
(pupil: mean of the 50 ms bins in each step, at least half present; trend: direction from the
previous step; slider: mean of the median-smoothed slider in each step).

Per participant: r and its two-sided p (Pearson, df = chords - 2).
Across participants: mean r (averaged via Fisher's z) and p of a one-sample t-test of the
Fisher z values against 0 (needs at least 2 participants).
* = p < .05. Neighbouring chords are not independent, so per-participant p values are
somewhat optimistic, most of all for pupil value, and far more so per 0.25 s; the
across-participant test does not have this problem.
"""
import argparse
import math
from pathlib import Path

import numpy as np

import plot_trials
import recordings as rec

MIN_CHORDS = 5           # fewer paired chords than this -> NA
MIN_PUPIL_COVERAGE = 0.5  # a chord needs pupil data for at least half its window
REACTION_DELAY = plot_trials.REACTION_DELAY   # s; each chord window starts this long after its onset (Study 1)
MEDIAN_KERNEL = 5         # slider smoothing (Study 1: fifth-order moving median)
TIME_STEP = 0.25          # s, grid of the time-based table
MEASURES = ["pupil value", "pupil trend", "slider"]


def windows(t, onsets, chord_dur):
    """Boolean mask per chord: REACTION_DELAY after onset up to the chord's end."""
    return [(t >= on + REACTION_DELAY) & (t < on + chord_dur) for on in onsets]


def pupil_chords(t, v, onsets, chord_dur):
    """(value, direction) per chord window: the mean, and the sign (+1 / -1) of the slope of a
    straight-line fit. NaN when the window has pupil data for less than MIN_PUPIL_COVERAGE."""
    need = MIN_PUPIL_COVERAGE * (chord_dur - REACTION_DELAY)
    value, direction = [], []
    for w in windows(t, onsets, chord_dur):
        w &= np.isfinite(v)
        if w.sum() * plot_trials.BIN_S < need or w.sum() < 3:
            value.append(np.nan)
            direction.append(np.nan)
            continue
        slope = np.polyfit(t[w], v[w], 1)[0]
        value.append(v[w].mean())
        direction.append(np.sign(slope) if slope != 0 else np.nan)
    return np.array(value), np.array(direction)


def moving_median(v, k):
    """Symmetric moving median, zero-padded at the ends like scipy.signal.medfilt (Study 1)."""
    pad = np.pad(v, k // 2)
    return np.array([np.median(pad[i:i + k]) for i in range(len(v))])


def slider_chords(t, v, onsets, chord_dur):
    """Mode of the median-smoothed slider in each chord window (Study 1)."""
    ok = np.isfinite(v)
    t, s = t[ok], moving_median(v[ok], MEDIAN_KERNEL)
    out = []
    for w in windows(t, onsets, chord_dur):
        if not w.any():
            out.append(np.nan)
            continue
        vals, counts = np.unique(s[w], return_counts=True)
        out.append(vals[counts.argmax()])   # smallest value among ties, like pandas .mode().iloc[0]
    return np.array(out)


def _betainc(a, b, x):
    """Regularized incomplete beta I_x(a, b) (continued fraction, Numerical Recipes)."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    if x > (a + 1) / (a + b + 2):
        return 1 - _betainc(b, a, 1 - x)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)) / a
    c, d, f = 1.0, 1 - (a + b) * x / (a + 1), 0.0
    d = 1 / (d if abs(d) > 1e-30 else 1e-30)
    f = d
    for m in range(1, 300):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + num * d
            d = 1 / (d if abs(d) > 1e-30 else 1e-30)
            c = 1 + num / c
            c = c if abs(c) > 1e-30 else 1e-30
            f *= c * d
        if abs(c * d - 1) < 1e-12:
            break
    return front * f


def t_p(t, df):
    """Two-sided p of a t statistic."""
    return _betainc(df / 2, 0.5, df / (df + t * t)) if df > 0 and math.isfinite(t) else float("nan")


def pearson(a, b):
    """(r, p) over the chords present in both trials."""
    both = np.isfinite(a) & np.isfinite(b)
    n = int(both.sum())
    if n < MIN_CHORDS or np.std(a[both]) == 0 or np.std(b[both]) == 0:
        return float("nan"), float("nan")
    r = float(np.corrcoef(a[both], b[both])[0, 1])
    t = r * math.sqrt((n - 2) / max(1 - r * r, 1e-12))
    return r, t_p(t, n - 2)


def time_grid(t, v, t0, t1, min_share=0.0, sample_step=None):
    """Mean of v in each TIME_STEP step from t0 to t1. With sample_step, a step needs at least
    min_share of its duration covered by samples, otherwise NaN."""
    edges = np.arange(t0, t1 + 1e-9, TIME_STEP)
    out = np.full(len(edges) - 1, np.nan)
    ok = np.isfinite(v)
    idx = np.digitize(t[ok], edges) - 1
    vals = v[ok]
    for k in range(len(out)):
        x = vals[idx == k]
        if x.size and (sample_step is None or x.size * sample_step >= min_share * TIME_STEP):
            out[k] = x.mean()
    return out


def direction_and_agreement(a, b):
    """r between two +1/-1 direction series, and the share of steps where they agree."""
    both = np.isfinite(a) & np.isfinite(b)
    agree = float(np.mean(a[both] == b[both])) if both.any() else float("nan")
    return pearson(a, b), agree


def correlations(participant_dir, trials, mini):
    data, timing, eye = plot_trials.load_trials(participant_dir, trials, mini)
    n_chords = min(int(d["row"]["n_chords"]) for d in data)
    onsets = timing["countdown"] + timing["chord_dur"] * np.arange(n_chords)
    t0, t1 = onsets[0], onsets[-1] + timing["chord_dur"]
    chord = {"pupil": [], "dir": [], "slider": []}
    time = {"pupil": [], "dir": [], "slider": []}
    for d in data:
        e = d["pupil"]["eyes"].get(eye, {"t": np.array([]), "delta": np.array([])})
        value, sign = pupil_chords(e["t"], e["delta"], onsets, timing["chord_dur"])
        chord["pupil"].append(value)
        chord["dir"].append(sign)
        chord["slider"].append(slider_chords(*d["slider"], onsets, timing["chord_dur"]))

        grid = time_grid(e["t"], e["delta"], t0, t1, MIN_PUPIL_COVERAGE, plot_trials.BIN_S)
        step = np.r_[np.nan, np.diff(grid)]
        time["pupil"].append(grid)
        time["dir"].append(np.where(step == 0, np.nan, np.sign(step)))
        st, sv = d["slider"]
        ok = np.isfinite(sv)
        time["slider"].append(time_grid(st[ok], moving_median(sv[ok], MEDIAN_KERNEL), t0, t1))

    out = {}
    for name, series in (("chord", chord), ("time", time)):
        trend, agree = direction_and_agreement(*series["dir"])
        out[name] = {"pupil value": pearson(*series["pupil"]), "pupil trend": trend,
                     "slider": pearson(*series["slider"]), "agree": agree}
    return out


def group(rs):
    """(mean r via Fisher's z, p of a one-sample t-test of the z values against 0)."""
    z = np.array([math.atanh(np.clip(r, -0.9999, 0.9999)) for r in rs if math.isfinite(r)])
    if z.size == 0:
        return float("nan"), float("nan")
    if z.size < 2 or z.std(ddof=1) == 0:
        return math.tanh(z.mean()), float("nan")
    return math.tanh(z.mean()), t_p(z.mean() / (z.std(ddof=1) / math.sqrt(z.size)), z.size - 1)


def find_participants(collected_data, mini):
    pattern = "*_mini_session.json" if mini else "*_session.json"
    return sorted({p.relative_to(collected_data).parts[0] for p in Path(collected_data).rglob(pattern)
                   if mini or not p.name.endswith("_mini_session.json")})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("participants", nargs="*", help="participant IDs (default: every one with a mini test)")
    ap.add_argument("--collected-data", default=rec.COLLECTED_DATA)
    ap.add_argument("--trials", nargs=2, type=int, default=[1, 2], help="the two trials to compare")
    ap.add_argument("--main", action="store_true", help="use the main-experiment session (for testing)")
    a = ap.parse_args()

    collected, mini = Path(a.collected_data), not a.main
    ids = a.participants or find_participants(collected, mini)
    def fmt(rp):
        r, p = rp
        if not math.isfinite(r):
            return f"{'NA':>22}"
        ps = "p = NA   " if not math.isfinite(p) else ("p < .001 " if p < .001 else f"p = {p:.3f}"[:9].ljust(9))
        return f"{r:9.2f} ({ps}){'*' if p < .05 else ' '}"

    pct = lambda x: f"{x:9.0%}" if math.isfinite(x) else f"{'NA':>9}"
    results, skipped = [], []
    for pid in ids:
        try:
            results.append((pid, correlations(collected / pid, a.trials, mini)))
        except (FileNotFoundError, LookupError) as e:
            skipped.append(f"{pid}: {e}")
    for line in skipped:
        print(f"skipped {line}")
    if not results:
        return

    titles = {"chord": "PER CHORD (1 s after onset to chord end)",
              "time": f"PER {TIME_STEP} s (chord 1 to end of last chord)"}
    for unit in ("chord", "time"):
        print(f"\n{titles[unit]}, trial {a.trials[0]} vs {a.trials[1]}")
        print(f"{'participant':<12}" + "".join(f"{m:>22}" for m in MEASURES) + f"{'same dir.':>11}")
        for pid, r in results:
            r = r[unit]
            print(f"{pid:<12}" + "".join(fmt(r[m]) for m in MEASURES) + "  " + pct(r["agree"]))
        print(f"{'mean':<12}" + "".join(fmt(group([r[unit][m][0] for _, r in results])) for m in MEASURES)
              + "  " + pct(np.nanmean([r[unit]["agree"] for _, r in results])))

    print("\nr (p); * p < .05. Mean r averaged via Fisher's z; its p is a one-sample t-test of z against 0."
          "\npupil trend = direction only (up / down). same dir. = share where the pupil moved the same"
          "\nway in both trials (50% = chance). Per 0.25 s, per-participant p values are too small"
          "\n(neighbouring steps are not independent); use the mean row's p.")

if __name__ == "__main__":
    main()
