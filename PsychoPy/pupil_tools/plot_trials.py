"""
Plot pupil size and slider ratings for one or more trials of one participant.

    python3 plot_trials.py <ID> <trial> [<trial> ...]          main-experiment session
    python3 plot_trials.py <ID> 1 2 --mini                     mini-test session
    python3 plot_trials.py 001 5 12 --collected-data /path/to/collected_data --show

One column of panels on a shared time axis: the pupil panels of all trials stacked on top,
then the slider panels of all trials, so the same measure lines up vertically.
  pupil       pupil diameter (3D, mm) minus that eye's trial baseline (median of the 2 s
              baseline), after removing blinks and artefacts (recordings.usable_mask). Both eyes are drawn;
              the steadier eye (most usable samples over the plotted trials) is solid, the
              other is faint.
  slider      the slider value (-100 to 100) as sampled during the trial.
Lines are drawn on time from audio onset; the x ticks mark the chord onsets (chord index).
Grey shading = trial baseline, light shading = countdown.

Saved to collected_data/<ID>/sub-<ID>_trials-<list>.png unless --out is given.
"""
import argparse
import sys
from pathlib import Path

import matplotlib
import numpy as np

import recordings as rec

BIN_S = 0.05            # pupil samples are averaged into 50 ms bins for a readable line
COLORS = {0: "#2b6cb0", 1: "#c05621"}   # eye 0 blue, eye 1 orange
SLIDER_COLOR = "#2d3748"


# ─────────────────────────────────────────────
# DATA FOR ONE TRIAL
# ─────────────────────────────────────────────

def find_trial_recording(recs, trial_num, start_time=None):
    """The recording containing trial_<N>_start. With several candidates (e.g. a main and a
    mini-test session in one folder), the one whose start marker matches PsychoPy's log wins."""
    label = f"trial_{trial_num}_start"
    hits = [r for r in recs if label in r.labels]
    if not hits:
        raise LookupError(f"no recording contains the marker {label}")
    if len(hits) > 1 and start_time not in (None, "", "None"):
        hits.sort(key=lambda r: abs(r.annotation_time(label) - float(start_time)))
    return hits[0]


def trial_pupil(recording, trial_num, countdown, baseline_dur):
    """
    Per eye: binned (time from audio onset, diameter_3d minus baseline), plus the share of usable
    samples. Audio onset in Pupil time = chord 1 marker - countdown.
    """
    chord1 = recording.annotation_time(f"trial_{trial_num}_chord_1")
    base_t = recording.annotation_time(f"trial_{trial_num}_baseline")
    if chord1 is None or base_t is None:
        raise LookupError(f"trial {trial_num}: missing chord_1 or baseline marker in {recording.path}")
    onset = chord1 - countdown
    last_chord = max((a["timestamp"] for a in recording.annotations
                      if a["label"].startswith(f"trial_{trial_num}_chord_")), default=chord1)

    eyes = {}
    for eye in (0, 1):
        t, d, conf = recording.eye_3d(eye)
        if t.size == 0:
            continue
        in_trial = (t >= base_t) & (t <= last_chord + 5)
        usable = in_trial & rec.usable_mask(t, d, conf)
        in_base = usable & (t >= base_t) & (t < base_t + baseline_dur)
        if not in_base.any():
            continue
        baseline = np.median(d[usable & in_base])
        rel_t = t[usable] - onset
        edges = np.arange(base_t - onset, last_chord + 5 - onset + BIN_S, BIN_S)
        idx = np.digitize(rel_t, edges) - 1
        sums = np.bincount(idx, weights=d[usable] - baseline, minlength=len(edges))[:len(edges) - 1]
        counts = np.bincount(idx, minlength=len(edges))[:len(edges) - 1]
        with np.errstate(invalid="ignore"):
            binned = sums / counts                 # empty bins -> NaN, drawn as gaps
        eyes[eye] = {"t": edges[:-1] + BIN_S / 2, "delta": binned,
                     "usable": usable.sum() / max(in_trial.sum(), 1), "baseline_mm": baseline}
    return {"onset": onset, "baseline_start": base_t - onset, "eyes": eyes}


def trial_slider(continuous, trial_num):
    rows = [r for r in continuous if r["trial_num"] == str(trial_num)]
    t = np.array([float(r["sample_time"]) for r in rows])
    v = np.array([np.nan if r["pleasantness_continuous"] in ("NA", "") else float(r["pleasantness_continuous"])
                  for r in rows])
    return t, v


# ─────────────────────────────────────────────
# FIGURE
# ─────────────────────────────────────────────

def chord_ticks(ax, n_chords, countdown, chord_dur):
    onsets = countdown + chord_dur * np.arange(n_chords)
    step = 1 if n_chords <= 16 else 2 if n_chords <= 32 else 4
    ax.set_xticks(onsets, minor=True)
    ax.set_xticks(onsets[::step])
    ax.set_xticklabels([str(i + 1) for i in range(0, n_chords, step)])


def shade_phases(ax, baseline_start, baseline_dur, countdown):
    ax.axvspan(baseline_start, baseline_start + baseline_dur, color="#a0aec0", alpha=0.35, lw=0)
    ax.axvspan(0, countdown, color="#e2e8f0", alpha=0.6, lw=0)


def load_trials(participant_dir, trial_nums, mini):
    """
    Loads the given trials of one participant's session. Returns (data, timing, best_eye):
    data has one dict per trial (num, row, pupil, slider, recording); timing holds countdown,
    chord_dur and baseline_dur from the session config; best_eye is the eye with the most usable
    samples over these trials. Raises LookupError / FileNotFoundError when something is missing.
    """
    participant_dir = Path(participant_dir)
    if not participant_dir.is_dir():
        raise FileNotFoundError(f"Participant folder not found: {participant_dir}")
    prefix = rec.find_session(participant_dir, mini=mini)
    info, trials, continuous = rec.load_session(prefix)
    cfg = info.get("config", {})
    timing = {"countdown": cfg.get("COUNTDOWN_DURATION", 4.8), "chord_dur": cfg.get("CHORD_DURATION", 2.4),
              "baseline_dur": cfg.get("TRIAL_BASELINE_DURATION", 2)}
    trial_rows = {r["trial_num"]: r for r in trials}

    recs = [rec.load_recording(p) for p in rec.find_recordings(participant_dir)]
    if not recs:
        raise FileNotFoundError(f"No Pupil Capture recordings under {participant_dir}")

    data = []
    for n in trial_nums:
        row = trial_rows.get(str(n))
        if row is None:
            raise LookupError(f"Trial {n} is not in {Path(prefix).name}_trials.csv")
        recording = find_trial_recording(recs, n, row.get("trial_start_annotation_time"))
        data.append({"num": n, "row": row,
                     "pupil": trial_pupil(recording, n, timing["countdown"], timing["baseline_dur"]),
                     "slider": trial_slider(continuous, n), "recording": recording})

    # the steadier eye over all these trials: most usable samples
    usable = {e: np.mean([d["pupil"]["eyes"][e]["usable"] for d in data if e in d["pupil"]["eyes"]] or [0])
              for e in (0, 1)}
    return data, timing, max(usable, key=usable.get)


def plot(participant, trial_nums, mini, collected_data, out, show):
    participant_dir = Path(collected_data) / participant
    try:
        data, timing, best = load_trials(participant_dir, trial_nums, mini)
    except (FileNotFoundError, LookupError) as e:
        sys.exit(str(e))
    countdown, chord_dur, baseline_dur = timing["countdown"], timing["chord_dur"], timing["baseline_dur"]

    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # one column: all pupil panels stacked first, then all slider panels, every panel on one time axis
    n = len(data)
    fig, axes = plt.subplots(2 * n, 1, figsize=(13, 2.6 * 2 * n + 0.8), sharex=True, squeeze=False,
                             gridspec_kw={"height_ratios": [1.25] * n + [1] * n})
    axes = axes[:, 0]
    pupil_axes, slider_axes = axes[:n], axes[n:]
    for ax in pupil_axes[1:]:
        ax.sharey(pupil_axes[0])
    max_chords = max(int(d["row"]["n_chords"]) for d in data)
    for d, ax_p, ax_s in zip(data, pupil_axes, slider_axes):
        p = d["pupil"]
        label = f"Trial {d['num']}  ·  {d['row']['stimulus_file']}"
        for ax in (ax_p, ax_s):
            shade_phases(ax, p["baseline_start"], baseline_dur, countdown)
            ax.grid(axis="x", which="minor", color="#edf2f7", lw=0.6)
            ax.grid(axis="y", color="#edf2f7", lw=0.6)
            ax.set_axisbelow(True)
        for eye, e in sorted(p["eyes"].items(), key=lambda kv: kv[0] == best):   # best eye drawn on top
            is_best = eye == best
            ax_p.plot(e["t"], e["delta"], color=COLORS[eye], lw=1.6 if is_best else 1.0,
                      alpha=1.0 if is_best else 0.3,
                      label=f"eye {eye} ({rec.EYE_SIDE[eye]}), {e['usable']:.0%} usable, "
                            f"baseline {e['baseline_mm']:.2f} mm")
        ax_p.axhline(0, color="#4a5568", lw=0.8)
        ax_p.legend(loc="lower left", fontsize=8, frameon=True, framealpha=0.85, edgecolor="none")
        ax_p.set_title(f"Pupil  ·  {label}", fontsize=10.5, loc="left")
        ax_p.set_ylabel("Change from\nbaseline (mm)")

        t, v = d["slider"]
        ax_s.plot(t, v, color=SLIDER_COLOR, lw=1.4, drawstyle="steps-post")
        ax_s.axhline(0, color="#a0aec0", lw=0.8)
        ax_s.set_ylim(-105, 105)
        ax_s.set_title(f"Slider  ·  {label}", fontsize=10.5, loc="left")
        ax_s.set_ylabel("Slider value\n(-100 to 100)")

    chord_ticks(axes[-1], max_chords, countdown, chord_dur)
    axes[-1].set_xlabel("Chord (lines drawn on time from audio onset)")
    session = "mini test" if mini else "main experiment"
    fig.suptitle(f"sub-{participant}  ·  {session}  ·  solid line = steadier eye ({best}, "
                 f"{rec.EYE_SIDE[best]})", fontsize=12, x=0.01, ha="left")
    fig.tight_layout()

    out = Path(out) if out else participant_dir / \
        f"sub-{participant}_trials-{'-'.join(map(str, trial_nums))}{'_mini' if mini else ''}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    print(f"Saved {out}")
    for d in data:
        print(f"  trial {d['num']}: {d['recording'].path.name} ({d['recording'].source})")
    if show:
        plt.show()
    return out


def main(argv=None, default_mini=False, default_trials=None, out_name=None):
    """out_name: default file name inside the participant folder, with {participant} filled in."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("participant", help="participant ID, the folder name inside collected_data (e.g. 001)")
    ap.add_argument("trials", nargs="*" if default_trials else "+", type=int, help="trial number(s)")
    ap.add_argument("--mini", action="store_true", default=default_mini, help="use the mini-test session")
    ap.add_argument("--collected-data", default=rec.COLLECTED_DATA, help=f"collected_data folder (default {rec.COLLECTED_DATA})")
    ap.add_argument("--out", help="output PNG path")
    ap.add_argument("--show", action="store_true", help="also open the figure in a window")
    a = ap.parse_args(argv)
    trials = a.trials or default_trials
    out = a.out or (Path(a.collected_data) / a.participant / out_name.format(participant=a.participant)
                    if out_name else None)
    plot(a.participant, trials, a.mini, a.collected_data, out, a.show)


if __name__ == "__main__":
    main()
