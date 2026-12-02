"""
Mini-test reliability: Pearson r between trial 1 and trial 2 (the same sequence), per chord.

    python3 mini_test_reliability.py              every participant with a mini test
    python3 mini_test_reliability.py 001 004      only these participants

  pupil value   mean pupil change from baseline (mm, diameter minus the trial's baseline median) in
                each chord, steadier eye, cleaned as in plot_trials.py
  pupil trend   chord-to-chord change of that value (does the pupil go up / down at the same chords)
  slider        mean slider value in each chord

Per participant: r and its two-sided p (Pearson, df = chords - 2).
Across participants: mean r (averaged via Fisher's z) and p of a one-sample t-test of the
Fisher z values against 0 (needs at least 2 participants).
* = p < .05. Neighbouring chords are not independent, so per-participant p values are
somewhat optimistic, most of all for pupil value; the across-participant test does not have this problem.
"""
import argparse
import math
from pathlib import Path

import numpy as np

import plot_trials
import recordings as rec

MIN_CHORDS = 5           # fewer paired chords than this -> NA
MIN_PUPIL_COVERAGE = 0.5  # a chord needs pupil data for at least half its duration
MEASURES = ["pupil value", "pupil trend", "slider"]


def chord_means(t, v, onsets, chord_dur, bin_s=None):
    out = np.full(len(onsets), np.nan)
    for k, on in enumerate(onsets):
        inside = (t >= on) & (t < on + chord_dur) & np.isfinite(v)
        if inside.any() and (bin_s is None or inside.sum() * bin_s >= MIN_PUPIL_COVERAGE * chord_dur):
            out[k] = v[inside].mean()
    return out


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


def correlations(participant_dir, trials, mini):
    data, timing, eye = plot_trials.load_trials(participant_dir, trials, mini)
    n_chords = min(int(d["row"]["n_chords"]) for d in data)
    onsets = timing["countdown"] + timing["chord_dur"] * np.arange(n_chords)
    pupil, slider = [], []
    for d in data:
        e = d["pupil"]["eyes"].get(eye, {"t": np.array([]), "delta": np.array([])})
        pupil.append(chord_means(e["t"], e["delta"], onsets, timing["chord_dur"], plot_trials.BIN_S))
        slider.append(chord_means(*d["slider"], onsets, timing["chord_dur"]))
    return {"pupil value": pearson(*pupil),
            "pupil trend": pearson(*(np.diff(p) for p in pupil)),
            "slider": pearson(*slider)}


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

    print(f"{'participant':<12}" + "".join(f"{m:>22}" for m in MEASURES))
    results = []
    for pid in ids:
        try:
            r = correlations(collected / pid, a.trials, mini)
        except (FileNotFoundError, LookupError) as e:
            print(f"{pid:<12}skipped: {e}")
            continue
        results.append(r)
        print(f"{pid:<12}" + "".join(fmt(r[m]) for m in MEASURES))
    if results:
        print(f"{'mean':<12}" + "".join(fmt(group([r[m][0] for r in results])) for m in MEASURES))
        print("\n* p < .05. Mean r averaged via Fisher's z; its p is a one-sample t-test of z against 0.")


if __name__ == "__main__":
    main()
