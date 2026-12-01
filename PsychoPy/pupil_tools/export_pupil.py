"""
Export every Pupil Capture recording of one participant to CSV, without Pupil Player.

    python3 export_pupil.py <ID>
    python3 export_pupil.py <ID> --collected-data /path/to/collected_data --overwrite

For each recording folder under collected_data/<ID>/ (any folder holding pupil.pldata), writes
    <recording>/exports/script/pupil_positions.csv   same column names as Pupil Player's export
    <recording>/exports/script/annotations.csv       timestamp, label, duration
and prints a one-line summary per recording: trial, share of usable samples per eye, markers.
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np

import recordings as rec

EXPORT_SUBDIR = Path("exports") / "script"


def export_recording(rec_dir, overwrite=False):
    out = Path(rec_dir) / EXPORT_SUBDIR
    if (out / "pupil_positions.csv").exists() and not overwrite:
        return None, out
    r = rec.load_recording(rec_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "pupil_positions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rec.PUPIL_COLUMNS)
        w.writeheader()
        w.writerows(sorted(r.pupil_rows, key=lambda row: row["pupil_timestamp"]))
    extra = sorted({k for a in r.annotations for k in a} - {"timestamp", "label", "duration"})
    with open(out / "annotations.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp", "label", "duration", *extra])
        w.writeheader()
        w.writerows(r.annotations)
    return r, out


def summary(r):
    parts = []
    for eye in (0, 1):
        t, d, conf = r.eye_3d(eye)
        share = np.mean(conf >= rec.MIN_CONFIDENCE) if t.size else 0
        parts.append(f"eye {eye} {share:4.0%}")
    trials = ",".join(map(str, r.trial_nums())) or "-"
    chords = sum(1 for l in r.labels if "_chord_" in l)
    return f"trial {trials:>3}  {'  '.join(parts)}  {chords:2d} chord markers"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("participant", help="participant ID, the folder name inside collected_data (e.g. 001)")
    ap.add_argument("--collected-data", default=rec.COLLECTED_DATA, help=f"collected_data folder (default {rec.COLLECTED_DATA})")
    ap.add_argument("--overwrite", action="store_true", help="redo recordings that were already exported")
    a = ap.parse_args()

    folder = Path(a.collected_data) / a.participant
    if not folder.is_dir():
        sys.exit(f"Participant folder not found: {folder}")
    rec_dirs = sorted({p.parent for p in folder.rglob("pupil.pldata")})
    if not rec_dirs:
        sys.exit(f"No Pupil Capture recordings (pupil.pldata) under {folder}")

    print(f"Exporting {len(rec_dirs)} recordings under {folder}\n"
          f"(usable = confidence >= {rec.MIN_CONFIDENCE}; eye 0 = right, eye 1 = left)")
    failed = 0
    for d in rec_dirs:
        name = d.relative_to(folder)
        try:
            r, out = export_recording(d, a.overwrite)
        except Exception as e:   # keep going; one broken recording should not stop the rest
            failed += 1
            print(f"  FAILED   {name}: {e}")
            continue
        print(f"  skipped  {name} (already exported; --overwrite to redo)" if r is None
              else f"  ok       {name}: {summary(r)}")
    print(f"\nDone. {len(rec_dirs) - failed} of {len(rec_dirs)} recordings exported to */{EXPORT_SUBDIR}/")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
