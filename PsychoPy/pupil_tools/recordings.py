"""
Loading Pupil Capture recordings and PsychoPy session files, shared by the scripts in this folder.

A Pupil Capture recording folder holds the raw data as msgpack streams:
    pupil.pldata        one entry per pupil datum (both eyes, 2D and 3D detector)
    annotation.pldata   the markers PsychoPy sent (trial_N_start, trial_N_baseline, trial_N_chord_K)
These are read directly, so Pupil Player is not needed. If a folder has no pupil.pldata but
does have a Pupil Player export (exports/<NNN>/pupil_positions.csv), that is read instead.

Folder layout (one folder per participant, filled by export_pupil.py):
    collected_data/<ID>/sub-<ID>_ses-...      PsychoPy's _trials.csv, _continuous.csv, _session.json, ...
    collected_data/<ID>/sub-<ID>_trial-<N>/   one Pupil Capture recording per trial
"""
import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import msgpack
import numpy as np

STUDY_ROOT = Path(__file__).resolve().parents[2]   # .../InformationTheory_pleasantness_Study2
COLLECTED_DATA = STUDY_ROOT / "collected_data"

MIN_CONFIDENCE = 0.6   # Pupil Labs' usual cut-off for a usable sample
EYE_SIDE = {0: "right", 1: "left"}   # Pupil Core: eye 0 = participant's right eye


# ─────────────────────────────────────────────
# PLDATA (raw Pupil Capture files)
# ─────────────────────────────────────────────

def _unpack(payload):
    """Pupil Capture nests serialized dicts as msgpack ext types; unpack those recursively."""
    return msgpack.unpackb(payload, raw=False, use_list=False, strict_map_key=False,
                           ext_hook=lambda code, data: _unpack(data))


def read_pldata(path):
    """Yields (topic, datum dict) for every entry of a .pldata file."""
    with open(path, "rb") as f:
        for topic, payload in msgpack.Unpacker(f, raw=False, use_list=False, strict_map_key=False):
            yield topic, (_unpack(payload) if isinstance(payload, (bytes, bytearray)) else payload)


# ─────────────────────────────────────────────
# ONE RECORDING
# ─────────────────────────────────────────────

PUPIL_COLUMNS = ["pupil_timestamp", "eye_id", "confidence", "norm_pos_x", "norm_pos_y",
                 "diameter", "method", "diameter_3d", "model_confidence", "theta", "phi"]


@dataclass
class Recording:
    path: Path
    pupil_rows: list            # dicts with PUPIL_COLUMNS (same names as Pupil Player's export)
    annotations: list           # dicts with timestamp, label, duration
    source: str                 # "pldata" or "player export"
    _arrays: dict = field(default=None, repr=False)

    @property
    def labels(self):
        return [a["label"] for a in self.annotations]

    def annotation_time(self, label):
        """Timestamp of the first annotation with this label, or None."""
        return next((a["timestamp"] for a in self.annotations if a["label"] == label), None)

    def trial_nums(self):
        return sorted({int(m.group(1)) for l in self.labels if (m := re.match(r"trial_(\d+)_start$", l))})

    def eye_3d(self, eye):
        """(time, diameter_3d, confidence) arrays for one eye's 3D-detector samples, sorted by time."""
        if self._arrays is None:
            self._arrays = {}
        if eye not in self._arrays:
            rows = [r for r in self.pupil_rows
                    if int(r["eye_id"]) == eye and "3d" in str(r["method"]) and r["diameter_3d"] not in ("", None)]
            rows.sort(key=lambda r: float(r["pupil_timestamp"]))
            self._arrays[eye] = tuple(np.array([float(r[k]) for r in rows])
                                      for k in ("pupil_timestamp", "diameter_3d", "confidence"))
        return self._arrays[eye]


def _flatten_pupil(d):
    norm = d.get("norm_pos") or (None, None)
    return {
        "pupil_timestamp": d.get("timestamp"), "eye_id": d.get("id"), "confidence": d.get("confidence"),
        "norm_pos_x": norm[0], "norm_pos_y": norm[1], "diameter": d.get("diameter"),
        "method": d.get("method"), "diameter_3d": d.get("diameter_3d", ""),
        "model_confidence": d.get("model_confidence", ""), "theta": d.get("theta", ""), "phi": d.get("phi", ""),
    }


def _latest_player_export(rec_dir):
    exports = sorted(p.parent for p in Path(rec_dir).glob("exports/*/pupil_positions.csv"))
    return exports[-1] if exports else None


def load_recording(rec_dir):
    rec_dir = Path(rec_dir)
    if (rec_dir / "pupil.pldata").exists():
        pupil = [_flatten_pupil(d) for _, d in read_pldata(rec_dir / "pupil.pldata")]
        ann_path = rec_dir / "annotation.pldata"
        annotations = []
        if ann_path.exists():
            for _, d in read_pldata(ann_path):
                annotations.append({"timestamp": d.get("timestamp"), "label": d.get("label"),
                                    "duration": d.get("duration", 0.0),
                                    **{k: v for k, v in d.items() if k not in ("topic", "timestamp", "label", "duration")}})
        annotations.sort(key=lambda a: a["timestamp"])
        return Recording(rec_dir, pupil, annotations, "pldata")

    export = _latest_player_export(rec_dir)
    if export is None:
        raise FileNotFoundError(f"{rec_dir}: no pupil.pldata and no Pupil Player export")
    with open(export / "pupil_positions.csv", newline="") as f:
        pupil = list(csv.DictReader(f))
    annotations = []
    if (export / "annotations.csv").exists():
        with open(export / "annotations.csv", newline="") as f:
            annotations = [{**r, "timestamp": float(r["timestamp"]), "duration": float(r.get("duration") or 0)}
                           for r in csv.DictReader(f)]
    return Recording(rec_dir, pupil, annotations, "player export")


def find_recordings(folder):
    """Every recording folder under `folder`: those holding pupil.pldata or a Pupil Player export."""
    folder = Path(folder)
    found = {p.parent for p in folder.rglob("pupil.pldata")}
    found |= {p.parents[2] for p in folder.rglob("exports/*/pupil_positions.csv")}
    return sorted(found)


# ─────────────────────────────────────────────
# CLEANING
# ─────────────────────────────────────────────

SPEED_MAD_FACTOR = 10            # dilation-speed outliers: > median + 10 * MAD (Kret & Sjak-Shie, 2019)
PAD_S = 0.05                     # also drop samples this close to a rejected one (blink edges)


def usable_mask(t, d, conf):
    """
    True for samples kept for analysis: confidence >= MIN_CONFIDENCE, a positive diameter,
    no abnormally fast change from a neighbour (blinks, partial lid occlusion), and not
    within PAD_S of a rejected sample.
    """
    ok = (conf >= MIN_CONFIDENCE) & np.isfinite(d) & (d > 0)
    idx = np.flatnonzero(ok)
    if idx.size > 2:
        dt = np.maximum(np.diff(t[idx]), 1e-3)
        speed = np.abs(np.diff(d[idx])) / dt
        both = np.maximum(np.r_[speed[0], speed], np.r_[speed, speed[-1]])   # max of back/forward speed
        mad = np.median(np.abs(both - np.median(both)))
        ok[idx[both > np.median(both) + SPEED_MAD_FACTOR * mad]] = False
    bad_t = t[~ok]
    if bad_t.size:   # pad: drop samples within PAD_S of any rejected sample
        pos = np.searchsorted(bad_t, t)
        near = np.minimum(np.abs(t - bad_t[np.clip(pos, 0, bad_t.size - 1)]),
                          np.abs(t - bad_t[np.clip(pos - 1, 0, bad_t.size - 1)]))
        ok &= near > PAD_S
    return ok


# ─────────────────────────────────────────────
# PSYCHOPY FILES
# ─────────────────────────────────────────────

def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def find_session(participant_dir, mini=None):
    """
    Path prefix of one PsychoPy session (".../sub-<ID>_ses-<S>_<date>_<time>[_mini]").
    mini=True / False restricts to mini-test / main sessions; the newest match is used.
    """
    sessions = sorted(Path(participant_dir).rglob("*_session.json"))
    if mini is not None:
        sessions = [s for s in sessions if s.name.endswith("_mini_session.json") == mini]
    if not sessions:
        kind = {True: "mini-test ", False: "main "}.get(mini, "")
        raise FileNotFoundError(f"No {kind}*_session.json under {participant_dir}")
    if len(sessions) > 1:
        print(f"Note: {len(sessions)} matching sessions, using the newest: {sessions[-1].name}")
    return str(sessions[-1])[:-len("_session.json")]


def load_session(prefix):
    with open(prefix + "_session.json", encoding="utf-8") as f:
        info = json.load(f)
    return info, read_csv(prefix + "_trials.csv"), read_csv(prefix + "_continuous.csv")
