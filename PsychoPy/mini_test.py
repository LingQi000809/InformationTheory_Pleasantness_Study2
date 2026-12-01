"""
Mini test: test-retest reliability, run exactly like the main experiment
------------------------------------------------------------------------
Flow:
  Audio check -> Instructions -> Eye tracker check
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

MINI_INSTRUCTIONS = (
    "You will hear 2 musical sequences, each about 1.5 minutes long.\n\n"

    "**Each sequence goes like this**\n\n"

    "1.  First, you will hear a countdown of one chord followed by four clicks. "
    "Be ready to start rating as soon as it ends.\n"
    "2.  Use the slider to continuously rate how pleasant the chords sound as they play. "
    + content.PLEASANT_DEFINITION.strip("*") + "\n"
    "3.  When the music ends, answer a few questions about the whole sequence.\n\n"

    "**Using the slider**\n\n"

    "1.  Click on the slider and keep the mouse button pressed until the music ends.\n"
    "2.  Keep your gaze on the cross in the middle of the slider (under the small triangle). "
    "Use your peripheral vision to follow the slider.\n"
    "3.  Drag right for more pleasant. Drag left for less pleasant.\n"
    "4.  Keep your head still and do not touch the headset.\n\n"

    "**Break**\n\n"

    "After the first sequence, there will be a short break and then a short eye tracker check. "
    "If the headset moves or you feel uncomfortable, tell the experimenter "
    "before you click \u201cStart\u201d on a sequence."
)

MINI_BREAK_TEXT = "**Well done! Sequence 1 of 2 is complete.**\n\n" + content._BREAK_WAIT


def run_mini_session(win, pupil, logs, stimuli):
    listening_screen = screens.ListeningScreen(win)

    def trial(num, path):
        return lambda: main_exp.run_trial(win, listening_screen, pupil, logs, "mini", num, path,
                                          f"Sequence {num} of {len(stimuli)}")

    def rest_break():
        duration = screens.show_break_page(win, MINI_BREAK_TEXT, lambda: screens.run_eye_model_routine(win),
                                           min_duration=MINI_BREAK_DURATION)
        logs.update_session_info(breaks=[{"before_block": "mini_trial_2", "duration": round(duration, 1)}])
        screens.run_eye_check(win, content.EYE_CHECK_TEXT)

    steps = [
        lambda: screens.run_audio_check(win, sound.Sound(config.VOLUME_CHECK_STIMULUS),
                                        content.AUDIO_CHECK_TEXT),
        lambda: screens.show_text_page(win, "Instructions", MINI_INSTRUCTIONS),
        lambda: screens.run_eye_check(win, content.EYE_CHECK_TEXT),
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
