"""
Mini test: test-retest reliability, run exactly like the main experiment
------------------------------------------------------------------------
Flow:
  Audio check -> Instructions (3 pages) -> Eye tracker check
  -> Trial 1 -> Break -> Eye tracker check -> Trial 2 -> End
Both trials play the SAME sequence (MINI_STIMULUS).
Each trial has its own 2 s baseline right before the audio, as in the main experiment.

Every screen, the trial itself (page before the sequence, baseline, listening screen,
overall ratings, familiarity) and the data files come from chord_pleasantness_experiment.py
and its modules, so the mini test always looks and logs the same as the main study.
"""
import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import platform
import random
from datetime import datetime

# Importing the main experiment also sets the audio prefs (before psychopy.sound loads)
import chord_pleasantness_experiment as main_exp
import config
import psychopy
import screens
import survey_content as content
import ui
from data_logging import SessionLogs
from psychopy import core, sound, visual
from pupil import PupilCapture

# ─────────────────────────────────────────────
# MINI-TEST SETTINGS
# ─────────────────────────────────────────────
MINI_STIMULUS = os.path.join("stimuli_final", "3_48_D_S.wav")   # played in every trial
N_TRIALS = 2
MINI_BREAK_DURATION = 30   # seconds before Next unlocks on the mid-test break

# Instruction page 3 for the mini test: one break instead of blocks
MINI_DURING_PAGE = {
    "title": content.DURING_PAGE["title"],
    "sections": [
        ("The headset", content.HEADSET_POINTS),
        ("Break", ["You will have a short break after the first sequence.",
                   "If you feel uncomfortable or need a rest, tell the experimenter "
                   "before you click \u201cStart\u201d on a sequence."]),
    ],
}
MINI_BREAK = ("Sequence 1 of 2 complete", "Well done! One more to go.")


def run_mini_session(win, pupil, logs, stimuli):
    listening_screen = screens.ListeningScreen(win)

    def trial(num, path):
        return lambda: main_exp.run_trial(win, listening_screen, pupil, logs, "mini", num, path,
                                          f"Sequence {num} of {len(stimuli)}")

    def rest_break():
        duration = screens.show_break_page(win, *MINI_BREAK, content.BREAK_POINTS,
                                           lambda: screens.run_eye_model_routine(win),
                                           min_duration=MINI_BREAK_DURATION)
        logs.update_session_info(breaks=[{"before_block": "mini_trial_2", "duration": round(duration, 1)}])
        screens.run_eye_check(win, content.EYE_CHECK_STEPS)

    steps = [
        lambda: screens.run_audio_check(win, sound.Sound(config.VOLUME_CHECK_STIMULUS),
                                        content.AUDIO_CHECK_TEXT),
        lambda: screens.show_task_page(win, content.TASK_PAGE, len(stimuli), content.PLEASANT_DEFINITION),
        lambda: screens.show_slider_page(win, content.SLIDER_PAGE),
        lambda: screens.show_during_page(win, MINI_DURING_PAGE),
        lambda: screens.run_eye_check(win, content.EYE_CHECK_STEPS),
        trial(1, stimuli[0]),
        rest_break,
        trial(2, stimuli[1]),
    ]
    ui.session_progress.total = len(steps)
    for step in steps:
        step()
        ui.session_progress.step()

    visual.TextStim(win, text="The mini test is complete.\nThank you!", pos=(0, 0), height=0.07,
                    color=config.TEXT_COLOR, font=config.FONT).draw()
    win.flip()
    core.wait(3)
    return "completed"


def main():
    participant_id, session = main_exp.get_participant_info()
    random_seed = random.randrange(2 ** 32)   # unused (no randomisation); logged for consistency
    for path in (config.VOLUME_CHECK_STIMULUS, MINI_STIMULUS):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Stimulus not found: '{os.path.abspath(path)}'")
    stimuli = [MINI_STIMULUS] * N_TRIALS
    started = datetime.now()

    logs = SessionLogs(config.OUTPUT_DIR, f"sub-{participant_id}_ses-{session}_{started:%Y%m%d_%H%M%S}_mini",
                       participant_id, session)
    pupil = PupilCapture(config.USE_PUPIL, config.PUPIL_CAPTURE_IP, config.PUPIL_CAPTURE_PORT)
    win = main_exp.open_window()
    logs.update_session_info(
        participant_id=participant_id, session=session, status="running", mini_test=True,
        start_wallclock=started.isoformat(timespec="seconds"),
        machine=config.MACHINE, pupil_connected=pupil.connected,
        psychopy_version=psychopy.__version__, python_version=platform.python_version(),
        platform=platform.platform(), window_size=[int(px) for px in win.size],
        frame_rate=main_exp.measure_frame_rate(win), random_seed=random_seed,
        stimulus_order={"mini": [os.path.basename(p) for p in stimuli]},
        config=main_exp.config_snapshot(),
    )

    status = "error"
    try:
        status = run_mini_session(win, pupil, logs, stimuli)
    except ui.ExperimentAborted:
        status = "aborted"
        print("Session aborted with the quit key; recorded data is saved.")
    finally:
        pupil.close()
        logs.update_session_info(status=status, end_wallclock=datetime.now().isoformat(timespec="seconds"))
        logs.close()
        win.close()
    core.quit()


if __name__ == "__main__":
    main()
