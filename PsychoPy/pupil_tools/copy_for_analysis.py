"""
Copy collected_data/ (every participant, pilot and main) to another place, without the large files.

    python3 copy_for_analysis.py <copy_path>       e.g.  python3 copy_for_analysis.py /Volumes/USB/collected_data

Copies the PsychoPy files (sub-*_ses-*.csv / .json) and each recording's exported pupil_positions.csv
and annotations.csv, in the same folders. Everything else (videos, raw Pupil Capture files, gaze,
plots) and the practice recording (trial-0) is ignored. The originals are not changed.
"""
import shutil
import sys
from pathlib import Path

COLLECTED_DATA = Path(__file__).resolve().parents[2] / "collected_data"


def needed(path):
    if any(part.endswith("_trial-0") for part in path.parts):
        return False
    return (path.name in ("pupil_positions.csv", "annotations.csv")
            or ("_ses-" in path.name and path.suffix in (".csv", ".json")))


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    if not COLLECTED_DATA.is_dir():
        sys.exit(f"Folder not found: {COLLECTED_DATA}")
    dest = Path(sys.argv[1]).expanduser()
    for folder in sorted(p for p in COLLECTED_DATA.iterdir() if p.is_dir()):
        files = [f for f in folder.rglob("*") if f.is_file() and needed(f.relative_to(COLLECTED_DATA))]
        for f in files:
            target = dest / f.relative_to(COLLECTED_DATA)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
        n_pupil = sum(f.name == "pupil_positions.csv" for f in files)
        n_psychopy = sum("_ses-" in f.name for f in files)
        print(f"{folder.name}: {n_psychopy} PsychoPy files, {n_pupil} pupil recordings, "
              f"{sum(f.stat().st_size for f in files) / 1e6:.0f} MB")
    print(f"Copied to {dest}")


if __name__ == "__main__":
    main()
