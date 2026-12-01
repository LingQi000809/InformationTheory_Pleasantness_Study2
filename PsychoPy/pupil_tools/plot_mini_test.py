"""
Plot a participant's two mini-test trials side by side (pupil on top, slider below).

    python3 plot_mini_test.py <ID>

Same as `python3 plot_trials.py <ID> 1 2 --mini`, saved to <study>/mini_test/sub-<ID>_mini_test.png.
"""
import plot_trials
import recordings as rec

if __name__ == "__main__":
    plot_trials.main(default_mini=True, default_trials=[1, 2], out_dir=rec.STUDY_ROOT / "mini_test")
