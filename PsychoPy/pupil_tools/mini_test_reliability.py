"""
Mini-test reliability: Pearson r between trial 1 and trial 2 (the same sequence), per chord.

    python3 mini_test_reliability.py              every participant with a mini test
    python3 mini_test_reliability.py 001 004      only these participants

  pupil value   mean pupil change from baseline in each chord (steadier eye, as in plot_trials.py)
  pupil trend   chord-to-chord change of that value (does the pupil go up / down at the same chords)
  slider        mean slider value in each chord

Prints r per participant and the mean across participants (averaged via Fisher's z).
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


def pearson(a, b):
    both = np.isfinite(a) & np.isfinite(b)
    if both.sum() < MIN_CHORDS or np.std(a[both]) == 0 or np.std(b[both]) == 0:
        return float("nan")
    return float(np.corrcoef(a[both], b[both])[0, 1])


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


def fisher_mean(rs):
    rs = [r for r in rs if math.isfinite(r)]
    return math.tanh(np.mean([math.atanh(np.clip(r, -0.9999, 0.9999)) for r in rs])) if rs else float("nan")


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
    fmt = lambda r: f"{r:12.2f}" if math.isfinite(r) else f"{'NA':>12}"

    print(f"{'participant':<12}" + "".join(f"{m:>12}" for m in MEASURES))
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
        print(f"{'mean':<12}" + "".join(fmt(fisher_mean([r[m] for r in results])) for m in MEASURES))


if __name__ == "__main__":
    main()
