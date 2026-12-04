"""
Plot every main-experiment trial of one participant, grouped by sequence.

    python3 plot_trials.py <ID>
    python3 plot_trials.py <ID> --collected-data /path/to/collected_data

One figure per sequence and version pair: the original (_O) and swapped (_S) version of a
sequence side by side, and the inverted pair (_O_inv, _S_inv) in a figure of its own. Each
figure is one column of panels on a shared time axis: pupil O, pupil S, slider O, slider S.
  pupil    pupil diameter (3D, mm) minus that eye's trial baseline (median of the 2 s baseline),
           after removing blinks and artefacts (recordings.usable_mask). Both eyes are drawn; the
           steadier eye over the whole session is solid, the other faint.
  slider   the slider value (-100 to 100) as sampled during the trial.
Shading: grey = trial baseline, light = countdown, purple = swapped chord, with the window used
in the analysis (REACTION_DELAY after the chord's onset to its end) darker. The top panel names
each swapped chord: chord number, original -> swapped chord.

Saved to collected_data/<ID>/plots/sub-<ID>_<sequence>[_inv].png. The practice trial is skipped.
plot_mini_test.py draws the mini test the same way.
"""
import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
import numpy as np

import recordings as rec

BIN_S = 0.05            # pupil samples are averaged into 50 ms bins for a readable line
REACTION_DELAY = 1.0    # s; analysed part of a chord starts this long after its onset (Study 1)
SWAP_TABLE = rec.STUDY_ROOT / "final_stimuli_pairs_manual.csv"

COLORS = {0: "#2b6cb0", 1: "#c05621"}   # eye 0 blue, eye 1 orange
SLIDER_COLOR = "#2d3748"
SWAP_COLOR = "#805ad5"
VERSION_NAMES = {"O": "Original (O)", "S": "Swapped (S)"}


# ─────────────────────────────────────────────
# STIMULI AND SWAPS
# ─────────────────────────────────────────────

def parse_stimulus(file_name):
    """'2_17_C_O_inv.wav' -> ('2_17', 'C', 'O', True): sequence id, key, version, inverted."""
    parts = Path(file_name).stem.split("_")
    inverted = parts[-1] == "inv"
    parts = parts[:-1] if inverted else parts
    return "_".join(parts[:2]), (parts[2] if len(parts) > 2 else ""), (parts[3] if len(parts) > 3 else ""), inverted


def load_swaps(path=SWAP_TABLE):
    """Sequence id -> [(chord number, original chord, swapped chord)], from the chord-by-chord
    table of the final stimuli; a chord is swapped where the two chord symbols differ."""
    if not Path(path).exists():
        print(f"Note: {path} not found; swapped chords are not marked.")
        return {}
    swaps = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["train_batch"] and r["orig_chord_symbol"] != r["swap_chord_symbol"]:
                swaps[f"{r['train_batch']}_{r['seq_i_in_train_batch']}"].append(
                    (int(r["chord_i"]) + 1, r["orig_chord_symbol"], r["swap_chord_symbol"]))
    return dict(swaps)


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
    if len(hits) > 1 and start_time not in (None, "", "None", "NA"):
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


def load_trials(participant_dir, trial_nums=None, mini=False, skip_missing=False):
    """
    Loads trials of one participant's session (trial_nums=None: every trial except the practice).
    Returns (data, timing, best_eye): data has one dict per trial (num, row, pupil, slider,
    recording); timing holds countdown, chord_dur and baseline_dur from the session config;
    best_eye is the eye with the most usable samples over these trials. A trial without a
    recording raises LookupError, or is reported and left out with skip_missing.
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
    if trial_nums is None:
        trial_nums = [int(r["trial_num"]) for r in trials if r.get("block") != "practice"]

    recs = [rec.load_recording(p) for p in rec.find_recordings(participant_dir)]
    if not recs:
        raise FileNotFoundError(f"No Pupil Capture recordings under {participant_dir}")

    data = []
    for n in trial_nums:
        try:
            row = trial_rows.get(str(n))
            if row is None:
                raise LookupError(f"Trial {n} is not in {Path(prefix).name}_trials.csv")
            recording = find_trial_recording(recs, n, row.get("trial_start_annotation_time"))
            data.append({"num": n, "row": row,
                         "pupil": trial_pupil(recording, n, timing["countdown"], timing["baseline_dur"]),
                         "slider": trial_slider(continuous, n), "recording": recording})
        except LookupError as e:
            if not skip_missing:
                raise
            print(f"  skipped trial {n}: {e}")
    if not data:
        raise LookupError(f"No plottable trials in {participant_dir}")

    # the steadier eye over all these trials: most usable samples
    usable = {e: np.mean([d["pupil"]["eyes"][e]["usable"] for d in data if e in d["pupil"]["eyes"]] or [0])
              for e in (0, 1)}
    return data, timing, max(usable, key=usable.get)


# ─────────────────────────────────────────────
# FIGURE
# ─────────────────────────────────────────────

def chord_ticks(ax, n_chords, countdown, chord_dur, always=()):
    """Chord numbers on the x axis (every 1st/2nd/4th), always including the chords in `always`."""
    onsets = countdown + chord_dur * np.arange(n_chords)
    step = 1 if n_chords <= 16 else 2 if n_chords <= 32 else 4
    marked = {c - 1 for c in always if c <= n_chords}
    regular = {i for i in range(0, n_chords, step) if all(abs(i - m) > 1 for m in marked)}
    shown = sorted(regular | marked)
    ax.set_xticks(onsets, minor=True)
    ax.set_xticks(onsets[shown])
    ax.set_xticklabels([str(i + 1) for i in shown])
    for label, i in zip(ax.get_xticklabels(), shown):
        if i + 1 in always:
            label.set_color(SWAP_COLOR)
            label.set_fontweight("bold")


def shade_phases(ax, baseline_start, baseline_dur, countdown):
    ax.axvspan(baseline_start, baseline_start + baseline_dur, color="#a0aec0", alpha=0.35, lw=0)
    ax.axvspan(0, countdown, color="#e2e8f0", alpha=0.6, lw=0)


def shade_swaps(ax, swaps, countdown, chord_dur):
    """Swapped chords: light band over the whole chord, darker over the analysed window."""
    for chord, orig, new in swaps:
        start = countdown + chord_dur * (chord - 1)
        ax.axvspan(start, start + chord_dur, color=SWAP_COLOR, alpha=0.12, lw=0)
        ax.axvspan(start + REACTION_DELAY, start + chord_dur, color=SWAP_COLOR, alpha=0.25, lw=0)


def panel_label(ax, text):
    ax.set_title(text, loc="left", fontsize=9.5, fontweight="bold", color="#1a202c", pad=4)


def draw_figure(participant, title, panels, timing, best, swaps, out):
    """panels: [(label, trial data)], drawn as pupil panels then slider panels in that order."""
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    countdown, chord_dur, baseline_dur = timing["countdown"], timing["chord_dur"], timing["baseline_dur"]
    n = len(panels)
    fig, axes = plt.subplots(2 * n, 1, figsize=(13, 2.35 * 2 * n + 1.4), sharex=True, squeeze=False,
                             gridspec_kw={"height_ratios": [1.25] * n + [1] * n})
    axes = axes[:, 0]
    pupil_axes, slider_axes = axes[:n], axes[n:]
    for ax in pupil_axes[1:]:
        ax.sharey(pupil_axes[0])

    for k, ((label, d), ax_p, ax_s) in enumerate(zip(panels, pupil_axes, slider_axes)):
        p = d["pupil"]
        for ax in (ax_p, ax_s):
            shade_phases(ax, p["baseline_start"], baseline_dur, countdown)
            shade_swaps(ax, swaps, countdown, chord_dur)
            ax.grid(axis="x", which="minor", color="#edf2f7", lw=0.6)
            ax.grid(axis="y", color="#edf2f7", lw=0.6)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        for eye, e in sorted(p["eyes"].items(), key=lambda kv: kv[0] == best):   # best eye drawn on top
            is_best = eye == best
            ax_p.plot(e["t"], e["delta"], color=COLORS[eye], lw=1.5 if is_best else 1.0,
                      alpha=1.0 if is_best else 0.3,
                      label=f"eye {eye} ({rec.EYE_SIDE[eye]}) · {e['usable']:.0%} usable · "
                            f"baseline {e['baseline_mm']:.2f} mm")
        ax_p.axhline(0, color="#4a5568", lw=0.8)
        if p["eyes"]:
            ax_p.legend(loc="lower right", fontsize=7.5, frameon=True, framealpha=0.85, edgecolor="none")
        panel_label(ax_p, f"Pupil  ·  {label}")
        ax_p.set_ylabel("Change from\nbaseline (mm)", fontsize=9)

        t, v = d["slider"]
        ax_s.plot(t, v, color=SLIDER_COLOR, lw=1.3, drawstyle="steps-post")
        ax_s.axhline(0, color="#a0aec0", lw=0.8)
        ax_s.set_ylim(-105, 105)
        panel_label(ax_s, f"Slider  ·  {label}")
        ax_s.set_ylabel("Slider value", fontsize=9)

    max_chords = max(int(d["row"]["n_chords"]) for _, d in panels)
    chord_ticks(axes[-1], max_chords, countdown, chord_dur, always=[c for c, _, _ in swaps])
    axes[-1].set_xlabel("Chord (lines drawn on time from audio onset)")

    fig.suptitle(f"sub-{participant}  ·  {title}", fontsize=13, x=0.012, y=0.995, ha="left",
                 fontweight="bold")
    key = [Patch(color="#a0aec0", alpha=0.35, label="trial baseline"),
           Patch(color="#e2e8f0", alpha=0.9, label="countdown"),
           Patch(color=SWAP_COLOR, alpha=0.12, label="swapped chord"),
           Patch(color=SWAP_COLOR, alpha=0.3, label=f"analysed window ({REACTION_DELAY:g} s after onset to chord end)")]
    fig.legend(handles=key, loc="upper right", ncol=4, fontsize=8, frameon=False,
               bbox_to_anchor=(0.995, 0.997))
    swapped = ",   ".join(f"chord {c}: {o} → {s}" for c, o, s in swaps) or "none found"
    fig.text(0.012, 1 - 0.44 / fig.get_figheight(), f"Swapped   {swapped}", fontsize=9.5,
             color=SWAP_COLOR, ha="left", fontweight="bold")
    fig.text(0.012, 1 - 0.66 / fig.get_figheight(),
             f"solid line = steadier eye over the session (eye {best}, {rec.EYE_SIDE[best]})",
             fontsize=8.5, color="#4a5568", ha="left")
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.78 / fig.get_figheight()), h_pad=1.0)

    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"Saved {out}")


def plot_main(participant, collected_data):
    participant_dir = Path(collected_data) / participant
    try:
        data, timing, best = load_trials(participant_dir, mini=False, skip_missing=True)
    except (FileNotFoundError, LookupError) as e:
        sys.exit(str(e))
    swaps = load_swaps()

    groups = defaultdict(list)   # (sequence id, key, inverted) -> trials
    for d in data:
        seq, key, version, inverted = parse_stimulus(d["row"]["stimulus_file"])
        groups[(seq, key, inverted)].append((version, d))
    order = lambda g: (tuple(int(x) for x in g[0].split("_") if x.isdigit()), g[2])
    for seq, key, inverted in sorted(groups, key=order):
        members = sorted(groups[(seq, key, inverted)], key=lambda vd: vd[0] != "O")
        panels = [(f"{VERSION_NAMES.get(v, v)}  ·  {d['row']['stimulus_file']}  ·  trial {d['num']}", d)
                  for v, d in members]
        title = f"sequence {seq} ({key}){'  ·  inverted' if inverted else ''}"
        out = participant_dir / "plots" / f"sub-{participant}_{seq}{'_inv' if inverted else ''}.png"
        draw_figure(participant, title, panels, timing, best, swaps.get(seq, []), out)


def plot_mini(participant, collected_data):
    participant_dir = Path(collected_data) / participant
    try:
        data, timing, best = load_trials(participant_dir, mini=True, skip_missing=True)
    except (FileNotFoundError, LookupError) as e:
        sys.exit(str(e))
    seq, key, version, inverted = parse_stimulus(data[0]["row"]["stimulus_file"])
    panels = [(f"Trial {d['num']}  ·  {d['row']['stimulus_file']}", d) for d in data]
    title = f"mini test  ·  sequence {seq} ({key}), {VERSION_NAMES.get(version, version)}"
    out = participant_dir / "plots" / f"sub-{participant}_mini_test.png"
    draw_figure(participant, title, panels, timing, best, load_swaps().get(seq, []), out)


def main(mini=False):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("participant", help="participant ID, the folder name inside collected_data (e.g. 001)")
    ap.add_argument("--collected-data", default=rec.COLLECTED_DATA,
                    help=f"collected_data folder (default {rec.COLLECTED_DATA})")
    a = ap.parse_args()
    (plot_mini if mini else plot_main)(a.participant, a.collected_data)


if __name__ == "__main__":
    main()
