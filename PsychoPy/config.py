"""
Experiment settings. Edit these before running; every value is snapshotted
into the session's *_session.json so each data set records the settings it used.
"""
import os

# ─────────────────────────────────────────────
# FILES  (relative to this folder)
# ─────────────────────────────────────────────

STIMULI_DIR           = "stimuli_final"  # every *.wav is used, split across the main blocks (BLOCK_SIZES);
                                         # named <batch>_<seq>_<key>_<O|S>[_inv].wav, and two versions of
                                         # the same <batch>_<seq> never play back to back
PRACTICE_STIMULUS     = os.path.join("stimuli_others", "practice.wav")
VOLUME_CHECK_STIMULUS = os.path.join("stimuli_others", "adjustment.wav")
OUTPUT_DIR            = "data"

# ─────────────────────────────────────────────
# MACHINE PROFILE
#   "booth":  lab computer with Pupil Capture; real sessions
#   "laptop": no eye tracker; for debugging and checking the flow
# ─────────────────────────────────────────────

MACHINE = "booth"

FULLSCREEN = True   # False = resizable window (handy for debugging next to the console)

# AUDIO_LIB: the booth's MOTU M4 ("Audio Out") is a 4-output interface. PsychoPy's ptb backend
# opens every output channel but only sends 2-channel audio, so it crashes with "Number of columns
# of audio data matrix doesn't match". The sounddevice backend opens a stereo stream (outs 1-2).
MACHINE_PROFILES = {
    "booth": {
        "USE_PUPIL":    True,
        "AUDIO_DEVICE": "Audio Out",                     # MOTU M4; names: python -c "import sounddevice as sd; print(sd.query_devices())"
        "AUDIO_LIB":    ["sounddevice"],
        "MONITOR_NAME": "testMonitor",                   # must match a profile in PsychoPy Monitor Center
    },
    "laptop": {
        "USE_PUPIL":    False,
        "AUDIO_DEVICE": "iMac Speakers",
        "AUDIO_LIB":    ["ptb", "sounddevice"],
        "MONITOR_NAME": "testMonitor",
    },
}

_profile     = MACHINE_PROFILES[MACHINE]
USE_PUPIL    = _profile["USE_PUPIL"]
AUDIO_DEVICE = _profile["AUDIO_DEVICE"]
MONITOR_NAME = _profile["MONITOR_NAME"]
AUDIO_LIB    = _profile["AUDIO_LIB"]

PUPIL_CAPTURE_IP   = "127.0.0.1"
PUPIL_CAPTURE_PORT = 50020

# ─────────────────────────────────────────────
# TESTING SHORTCUTS
# ─────────────────────────────────────────────

# TODO: change to false for final experiment
ALLOW_SKIP = True   # SKIP_KEY jumps past the current page or trial; skipped answers are logged as NA
SKIP_KEY   = "right"
QUIT_KEY   = "escape"              # always active: ends the session cleanly and saves everything recorded so far

# ─────────────────────────────────────────────
# EXPERIMENTER KEYS  (break screens have no Next button; only the experimenter continues)
# ─────────────────────────────────────────────

BREAK_MIN_DURATION = 30   # seconds before the Next button on a break screen unlocks
EYE_CHECK_MIN_DURATION = 30   # seconds before Start unlocks on the eye tracker check page;
                              # the experimenter resets the 3D eye model from outside meanwhile
EYE_MODEL_KEY = "e"    # on a break or "next sequence" screen: run the look-around routine
                       # (participant follows a dot) so Pupil Capture can re-fit its 3D eye model
EYE_MODEL_POINT_DURATION = 0.8   # seconds the dot rests at each point (routine lasts about 17 s)

# ─────────────────────────────────────────────
# STIMULUS TIMING  (must match how the .wav files were rendered)
# ─────────────────────────────────────────────

CHORD_DURATION     = 2.4    # seconds per chord
N_COUNTDOWN_TICKS  = 4      # ticks embedded at the start of each audio file
COUNTDOWN_DURATION = 4.8    # tonic chord (2.4 s) + one bar of 4 clicks (2.4 s)

# ─────────────────────────────────────────────
# PROCEDURE
# ─────────────────────────────────────────────

TRIAL_BASELINE_DURATION = 2  # seconds of the baseline screen right before each stimulus
INTER_TRIAL_INTERVAL  = 0.5   # seconds of blank screen after each trial
SLIDER_SAMPLING_HZ    = 5     # continuous-rating samples per second
BLOCK_SIZES           = (10, 9, 10, 9)   # trials per main block; must add up to the number of stimuli.
                                         # Demographics + BMRQ follow block 2, Gold-MSI follows block 4,
                                         # and a break screen (experimenter key) precedes blocks 2-4

SLIDER_POS   = (0, 0)   # continuous slider centre (norm units); same on baseline and listening screens
SLIDER_WIDTH = 1.1      # norm units (2.0 = full window width)

CONTINUOUS_SCALE_MIN   = -100
CONTINUOUS_SCALE_MAX   = 100
CONTINUOUS_SCALE_START = 0
OVERALL_SCALE          = (1, 2, 3, 4, 5, 6)

DEBUG_SLIDER = False   # True = print the continuous value every time it changes

# ─────────────────────────────────────────────
# THEME  (pupillometry-safe)
#   Every screen (questionnaires, breaks, baselines, listening) uses the same background,
#   so the screen's mean luminance never jumps and the pupil does not re-adapt between the
#   rating pages, the 2 s baseline and the listening screen. The background is a mid-tone,
#   which keeps the pupil mid-range instead of near maximal dilation on a black screen in a
#   dim booth (Laeng et al., 2016, used a uniform grey, RGB 166). Text is dark on that
#   mid-tone, which avoids the glare of bright text on black over a 60-minute session.
#
#   Keep the colours, the monitor brightness and the booth lighting the same for every
#   participant. Background relative luminance is 0.25 (a slate mid-grey).
# ─────────────────────────────────────────────

FONT = "Helvetica Neue"   # PsychoPy falls back to a default font (with a warning) if it is missing

BACKGROUND_COLOR  = "#848A94"   # window, listening and baseline screens
CARD_COLOR        = BACKGROUND_COLOR   # pages blend into the background, so luminance never jumps
STRIPE_COLOR      = "#7E848E"   # alternate questionnaire rows, text fields
TEXT_COLOR        = "#161A20"
MUTED_COLOR       = "#2A3038"   # secondary text and slider end labels
BORDER_COLOR      = "#464C56"   # radio rings, field borders
SLIDER_COLOR      = "#343A44"   # continuous slider track and centre cross
ACCENT_COLOR      = "#262D37"   # buttons, selected options, progress bar, slider knob ring
ACCENT_TEXT_COLOR = "#F2F5F8"   # text on buttons
DISABLED_COLOR    = "#767C86"   # disabled buttons, progress-bar track
ERROR_COLOR       = "#6A1414"
