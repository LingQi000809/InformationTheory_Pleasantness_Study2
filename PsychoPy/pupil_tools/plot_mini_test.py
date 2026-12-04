"""
Plot a participant's mini test: both trials (the same sequence), pupil panels on top and slider
panels below, with the swapped chords and their analysed window shaded as in plot_trials.py.

    python3 plot_mini_test.py <ID>

Saved to collected_data/<ID>/plots/sub-<ID>_mini_test.png.
"""
import plot_trials

if __name__ == "__main__":
    plot_trials.main(mini=True)
