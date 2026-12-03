"""
Every participant-facing screen, built from the widgets in ui.py.

Positions are derived from ui.Layout (window aspect ratio) and measured text
heights, and questionnaire items are paginated by how many fit on screen.
Questionnaire screens return ItemResponse rows ready for SessionLogs.write_responses();
an unanswered (skipped) item has response = None, which is logged as NA.
"""
import math
import random

from psychopy import visual, event, core

import config
import ui
from data_logging import ItemResponse

ROW_PADDING   = 0.03    # vertical padding inside a matrix row
SECTION_GAP   = 0.03
READING_WIDTH = 1.0     # max line width on text pages (height units; about 62% of a 16:10 screen)
PROMPT_WIDTH  = 1.0     # column for rating prompts
WIDE_WIDTH    = 1.12    # one-line definitions and the reminder box may use a little more
ITEM_GAP      = 0.018   # between numbered points
BOX_PAD       = 0.034   # padding inside shaded boxes


def _choice_response(item_id, item_text, options, index, page_rt):
    if index is None:
        return ItemResponse(item_id, item_text, None, None, page_rt)
    return ItemResponse(item_id, item_text, index + 1, options[index], page_rt)


def _title(win, text):
    return ui.make_text(win, text, (0, ui.layout_for(win).title_y), height=ui.TITLE_HEIGHT, bold=True)


def _header(win, title):
    """([title stim] or [], y where content starts); with no title, content moves up into its space."""
    layout = ui.layout_for(win)
    if title is None:
        return [], layout.title_y + ui.TITLE_HEIGHT / 2
    return [_title(win, title)], layout.top


def _paragraph(win, text, y, anchor="top", **kwargs):
    return ui.make_text(win, text, (ui.layout_for(win).left, y), align="left",
                        anchorVert=anchor, line_spacing=ui.LINE_SPACING, **kwargs)


def _paragraphs(win, text, top):
    """Left-aligned body text, one stim per paragraph (see ui.stack_paragraphs)."""
    return ui.stack_paragraphs(lambda p, y, bold: _paragraph(win, p, y, bold=bold),
                               text, top, ui.PARAGRAPH_GAP)


def _all_answered(widgets):
    return lambda: all(w.value is not None for w in widgets)


def _paginate(heights, available):
    """Greedily groups item indices into pages whose summed heights fit `available`."""
    pages, current, used = [], [], 0.0
    for i, h in enumerate(heights):
        if current and used + h > available:
            pages.append(current)
            current, used = [], 0.0
        current.append(i)
        used += h
    if current:
        pages.append(current)
    return pages


def _page_label(page, n_pages):
    return f"Page {page + 1} of {n_pages}" if n_pages > 1 else ""

# ─────────────────────────────────────────────
# COLUMN LAYOUT  (structured instruction pages)
# ─────────────────────────────────────────────

class _Column:
    """
    Builds a page top-down in a centred column `width` wide, starting at y = 0; centre() then
    moves the whole group to the middle of the card. Every add_* method returns nothing and
    advances self.y (the next element's top edge).
    """

    def __init__(self, win, width=READING_WIDTH):
        self.win, self.width = win, min(width, ui.layout_for(win).width)
        self.left = -self.width / 2
        self.stims, self.y = [], 0.0

    def text(self, s, x=None, width=None, align="left", height=ui.BODY_HEIGHT, advance=True, **kwargs):
        """One wrapped paragraph with its top edge at self.y; returns the stim."""
        x = (0 if align == "center" else self.left) if x is None else x
        stim = ui.make_text(self.win, s, (x, self.y), height=height, align=align, anchorVert="top",
                            wrap=width or self.width, line_spacing=ui.LINE_SPACING, **kwargs)
        self.stims.append(stim)
        if advance:
            self.y -= ui.text_height(stim)
        return stim

    def gap(self, h):
        self.y -= h

    def title(self, s):
        self.text(s, align="center", height=ui.TITLE_HEIGHT, bold=True)
        self.gap(SECTION_GAP)

    def lead_space(self, height=ui.BODY_HEIGHT):
        """Extra line spacing that sits above the first line of a wrapped paragraph."""
        spaced = ui.text_height(ui.make_text(self.win, "Ag", (0, 0), height=height, line_spacing=ui.LINE_SPACING))
        return spaced - ui.text_height(ui.make_text(self.win, "Ag", (0, 0), height=height))

    def line_centre(self, height=ui.BODY_HEIGHT):
        """y of the visual middle (x-height) of the first text line starting at self.y."""
        natural = ui.text_height(ui.make_text(self.win, "Ag", (0, 0), height=height))
        return self.y - self.lead_space(height) - natural * 0.56 - 0.005

    def numbered(self, items, left=None, width=None, start=1):
        """Numbered points: items are text or (bold lead or None, text) pairs."""
        left = self.left if left is None else left
        width = self.width if width is None else width
        indent = ui.BADGE_RADIUS * 2 + 0.016
        for k, item in enumerate(items):
            lead, body = item if isinstance(item, tuple) else (None, item)
            self.stims += ui.number_badge(self.win, start + k, (left + ui.BADGE_RADIUS, self.line_centre()))
            if lead:
                self.text(lead, x=left + indent, width=width - indent, bold=True)
            if body:
                self.text(body, x=left + indent, width=width - indent)
            self.gap(ITEM_GAP)
        self.gap(-ITEM_GAP)

    def boxed(self, build, left=None, width=None, pad=BOX_PAD):
        """Runs build(left, width) for content inside a panel; the panel is drawn behind it."""
        left = self.left if left is None else left
        width = self.width if width is None else width
        top, first = self.y, len(self.stims)
        self.gap(pad - self.lead_space() - 0.006)   # equal visible padding above and below the text
        build(left + pad, width - 2 * pad)
        self.gap(pad)
        self.stims.insert(first, ui.panel(self.win, left, top, width, top - self.y))

    def centre(self, below=0.0, top=None):
        """Centres the group (plus `below` reserved underneath) between the title area and the footer."""
        layout = ui.layout_for(self.win)
        top = layout.title_y + ui.TITLE_HEIGHT / 2 if top is None else top
        shift = min((top + layout.bottom - self.y + below) / 2, top)
        ui.shift_y(self.stims, shift)
        return self.y + shift


# ─────────────────────────────────────────────
# GENERAL PAGES
# ─────────────────────────────────────────────

def _centered_block(win, title, body, below=0.0):
    """
    Title and left-aligned paragraphs as one block centred on the card, with `below` height
    units reserved underneath for a widget. The text column is as wide as its longest line
    (at most READING_WIDTH), so short text is centred too. Top-aligned if the block is too tall.
    Returns (stims, y of the reserved space's top edge).
    """
    layout = ui.layout_for(win)
    width = min(layout.width, READING_WIDTH)
    stims, y = [], 0.0
    if title is not None:
        title_stim = ui.make_text(win, title, (0, y), height=ui.TITLE_HEIGHT, bold=True,
                                  anchorVert="top")
        stims.append(title_stim)
        y -= ui.text_height(title_stim) + SECTION_GAP
    if body is not None:
        body_stims, y = ui.stack_paragraphs(
            lambda p, py, bold: ui.make_text(win, p, (-width / 2, py), align="left",
                                             anchorVert="top", wrap=width, bold=bold,
                                             line_spacing=ui.LINE_SPACING),
            body, y, ui.PARAGRAPH_GAP)
        indent = (width - max(ui.text_width(s) for s in body_stims)) / 2
        for stim in body_stims:
            stim.pos = (stim.pos[0] + indent, stim.pos[1])
        stims += body_stims
    top = layout.title_y + ui.TITLE_HEIGHT / 2
    shift = min((top + layout.bottom - y + below) / 2, top)   # y - below = -(block height)
    ui.shift_y(stims, shift)
    return stims, y + shift


def show_text_page(win, title, body, next_label="Next", progress_text="", key_actions=None):
    """Text-only page, laid out by _centered_block. See ui.run_page for key_actions."""
    stims, _ = _centered_block(win, title, body)
    return ui.run_page(win, next_label=next_label, decorations=stims,
                       progress_text=progress_text, key_actions=key_actions)


def _unlock_after(win, seconds, label):
    """(label_fn, is_complete) for a button that stays greyed out with a countdown
    ("Next in 0:24") for `seconds`, counted from the page's first flip."""
    clock = core.Clock()
    win.callOnFlip(clock.reset)

    def remaining():
        return math.ceil(max(0.0, seconds - clock.getTime()))

    def label_fn():
        left = remaining()
        return f"{label} in {left // 60}:{left % 60:02d}" if left else label

    return label_fn, lambda: remaining() == 0


def show_break_page(win, title, line, points, run_eye_model_routine, min_duration=None):
    """
    Break between blocks. The Next button is greyed out and counts down ("Next in 0:42")
    for `min_duration` seconds (default BREAK_MIN_DURATION), then unlocks. Meanwhile the experimenter watches Pupil
    Capture outside and only comes in if the headset needs re-fitting. EYE_MODEL_KEY runs
    the look-around routine and returns here.
    Returns the break's duration in seconds.
    """
    min_duration = config.BREAK_MIN_DURATION if min_duration is None else min_duration
    print(f"\n*** BREAK: Next unlocks for the participant in {min_duration} s. "
          f"Go in only if the tracking looks poor. '{config.EYE_MODEL_KEY}' = look-around routine. ***\n")
    col = _Column(win)
    col.title(title)
    col.text(line, align="center")
    col.gap(SECTION_GAP)
    col.boxed(lambda left, width: col.numbered(points, left, width))
    col.centre()
    stims = col.stims
    label, is_complete = _unlock_after(win, min_duration, "Next")
    duration, _ = ui.run_page(win, next_label=label, decorations=stims, is_complete=is_complete,
                              key_actions={config.EYE_MODEL_KEY: run_eye_model_routine})
    return duration


# dot positions for the look-around routine (norm units): the 4 corners and 4 edge midpoints.
# Every run visits all 8 in a new random order, starting and ending at the centre, so the
# path is not predictable. Looking in many directions lets Pupil Capture's 3D eye model
# re-fit after the headset has been moved.
EYE_MODEL_CENTRE = (0, 0)
EYE_MODEL_EDGE_POINTS = [(-0.8, 0.75), (0, 0.75), (0.8, 0.75), (0.8, 0), (0.8, -0.75),
                         (0, -0.75), (-0.8, -0.75), (-0.8, 0)]


def run_eye_check(win, steps):
    """Intro page, then the look-around routine. Start unlocks after EYE_CHECK_MIN_DURATION so the
    experimenter can reset the 3D model from outside first. Runs after the practice and each break."""
    print(f"\n*** EYE CHECK: reset the 3D model in both eye windows now. "
          f"Start unlocks for the participant in {config.EYE_CHECK_MIN_DURATION} s. ***\n")
    col = _Column(win)
    col.title("Eye Tracker Check")
    col.numbered(steps)
    col.centre()
    stims = col.stims
    label, is_complete = _unlock_after(win, config.EYE_CHECK_MIN_DURATION, "Start")
    ui.run_page(win, next_label=label, decorations=stims, is_complete=is_complete)
    run_eye_model_routine(win)


def run_eye_model_routine(win, glide=0.9, lead_in=1.5):
    """Participant follows a dot around the screen (about 17 s). The dot first rests at the
    centre for `lead_in` seconds so the participant can find it, then visits the 8 edge points
    in a random order and returns to the centre."""
    print("Look-around routine running...")
    dot = visual.Circle(win, radius=0.012, edges=48, units="height", lineColor=None,
                        fillColor=config.TEXT_COLOR)
    centre = visual.Circle(win, radius=0.003, edges=24, units="height", lineColor=None,
                           fillColor=config.BACKGROUND_COLOR)
    aspect = win.size[0] / win.size[1]

    def show(norm_pos):   # norm -> height units, as the dot uses height units to stay round
        pos = (norm_pos[0] * aspect / 2, norm_pos[1] / 2)
        dot.pos = centre.pos = pos
        dot.draw()
        centre.draw()

    clock = core.Clock()
    points = [EYE_MODEL_CENTRE, *random.sample(EYE_MODEL_EDGE_POINTS, k=len(EYE_MODEL_EDGE_POINTS)),
              EYE_MODEL_CENTRE]
    while clock.getTime() < lead_in:
        show(EYE_MODEL_CENTRE)
        win.flip()
        if ui.poll_control_keys():
            return
    for start, end in zip(points, points[1:]):
        clock.reset()
        while (t := clock.getTime()) < glide + config.EYE_MODEL_POINT_DURATION:
            f = min(t / glide, 1.0)
            f = f * f * (3 - 2 * f)   # ease in and out, easier to follow than constant speed
            show((start[0] + (end[0] - start[0]) * f, start[1] + (end[1] - start[1]) * f))
            win.flip()
            if ui.poll_control_keys():
                return
    print("Look-around routine done.")


def show_task_page(win, page, n_sequences, definition):
    """Instruction page 1: lead line, three step boxes joined by arrows, the pleasantness definition."""
    col = _Column(win)
    col.title(page["title"])
    col.text(page["lead"].format(n=n_sequences), align="center")
    col.gap(SECTION_GAP)

    width = min(1.28, ui.layout_for(win).width)
    left, arrow_w, pad = -width / 2, 0.045, 0.026
    box_w = (width - 2 * arrow_w) / 3
    col.text(page["steps_label"], x=left, width=width)
    col.gap(0.012)
    top, indent = col.y, ui.BADGE_RADIUS * 2 + 0.012
    bottoms, first = [], len(col.stims)
    for k, (name, desc) in enumerate(page["steps"]):
        x = left + k * (box_w + arrow_w) + pad
        col.y = top - pad + col.lead_space()
        col.stims += ui.number_badge(win, k + 1, (x + ui.BADGE_RADIUS, col.line_centre()))
        col.text(name, x=x + indent, width=box_w - 2 * pad - indent, bold=True)
        col.gap(0.006)
        col.text(desc, x=x + indent, width=box_w - 2 * pad - indent, height=ui.SMALL_HEIGHT)
        bottoms.append(col.y - pad)
    col.y = min(bottoms)
    for k in range(3):   # equal-height boxes behind the text, arrows between them
        col.stims.insert(first, ui.panel(win, left + k * (box_w + arrow_w), top, box_w, top - col.y))
        if k:   # small right-pointing triangle between boxes
            x, y, a = left + k * (box_w + arrow_w) - arrow_w / 2, (top + col.y) / 2, 0.009
            col.stims.append(visual.ShapeStim(win, vertices=[(-a * 0.8, a), (-a * 0.8, -a), (a * 0.8, 0)],
                                              pos=(x, y), units="height", lineColor=None,
                                              fillColor=config.SLIDER_COLOR))
    col.gap(SECTION_GAP)
    col.text(definition, align="center", width=width, bold=True)
    col.centre()
    return ui.run_page(win, decorations=col.stims)


def show_slider_page(win, page):
    """Instruction page 2: point 1 above a working slider (at the listening screen's position,
    nothing recorded), point 2 and the tip below it."""
    width = min(1.18, ui.layout_for(win).width)
    col = _Column(win, width)
    col.y = 0.31
    col.text(page["title"], align="center", height=ui.TITLE_HEIGHT, bold=True)
    col.y = 0.19
    col.numbered([(page["point_1"], None)])
    col.y = -0.10
    lead, body = page["point_2"]
    col.numbered([(lead, body)], start=2)
    indent = ui.BADGE_RADIUS * 2 + 0.016
    col.gap(0.016)
    tip_head, tip_text = page["tip"]

    def tip(left, w):
        col.text(tip_head, x=left, width=w, bold=True)
        col.text(tip_text, x=left, width=w)
    col.boxed(tip, left=col.left + indent, width=width - indent, pad=0.018)
    slider = ui.TrySlider(win, focus_label=page["focus_label"])
    return ui.run_page(win, [slider], decorations=col.stims)


def show_during_page(win, page):
    """Instruction page 3: headed sections of numbered points, a thin rule between them."""
    col = _Column(win)
    col.title(page["title"])
    for k, (heading, points) in enumerate(page["sections"]):
        if k:
            col.gap(SECTION_GAP * 0.8)
            col.stims.append(visual.Rect(win, width=col.width, height=0.002, units="height",
                                         pos=(0, col.y), fillColor=config.DISABLED_COLOR, lineColor=None))
            col.gap(SECTION_GAP * 0.8)
        col.text(heading, bold=True, height=ui.BODY_HEIGHT * 1.12)
        col.gap(0.012)
        col.numbered(points)
    col.centre()
    return ui.run_page(win, decorations=col.stims)


def show_pre_trial_page(win, title, reminder, key_actions=None):
    """Page before every sequence: title and a short reminder box. Returns (wait, skipped)."""
    heading, points = reminder
    col = _Column(win, WIDE_WIDTH)
    col.title(title)

    def box(left, width):
        col.text(heading, x=left, width=width, bold=True, height=ui.BODY_HEIGHT * 1.12)
        col.gap(0.012)
        col.numbered(points, left, width)
    col.boxed(box)
    col.centre()
    return ui.run_page(win, next_label="Start", decorations=col.stims, key_actions=key_actions)


def run_consent(win, consent_text, agreement_text):
    """Returns (consented, [ItemResponse]). Skipping counts as consent (testing only)."""
    layout = ui.layout_for(win)
    options = ["I consent", "I do not consent"]
    choice = ui.RadioGroup.vertical(win, (layout.left + 0.02, layout.bottom + 0.075), options)
    agreement = _paragraph(win, agreement_text, layout.bottom + 0.11, anchor="bottom")
    body, body_bottom = _paragraphs(win, consent_text, layout.top)
    viewport_bottom = layout.bottom + 0.11 + ui.text_height(agreement) + SECTION_GAP
    scroll = ui.ScrollArea(win, body, layout.top, viewport_bottom, body_bottom)
    page_rt, skipped = ui.run_page(win, [choice], _all_answered([choice]),
                                   decorations=[scroll, _title(win, "Consent Form"), agreement],
                                   progress_text="Scroll to read the full form" if scroll.scrollable else "")
    consented = skipped or choice.value == 0
    return consented, [_choice_response("consent", agreement_text, options, choice.value, page_rt)]


def run_audio_check(win, audio, body):
    stims, body_bottom = _centered_block(win, "Volume Adjustment", body, below=0.13)
    play_button = ui.AudioPlayButton(win, audio, pos=(0, body_bottom - 0.08))
    ui.run_page(win, [play_button], lambda: play_button.played, decorations=stims)
    audio.stop()


def show_baseline_screen(win, duration, message, on_first_flip=None):
    """`message` (may be empty) above a non-interactive copy of the listening screen's slider
    (labels and marker at the start value included), so the baseline is visually identical to
    the listening screen and audio onset is the only change.
    `on_first_flip` runs when the screen first appears (e.g. to send a pupil annotation)."""
    slider = ui.ContinuousSlider(win, event.Mouse(win=win))
    message_stim = visual.TextStim(win, text=message, pos=(0, 0.55), height=0.05, font=config.FONT,
                                   color=config.TEXT_COLOR, wrapWidth=1.7, alignText="center")
    clock = core.Clock()
    win.callOnFlip(clock.reset)
    if on_first_flip:
        win.callOnFlip(on_first_flip)
    while clock.getTime() < duration:
        message_stim.draw()
        slider.draw()
        win.flip()
        if ui.poll_control_keys():
            return

# ─────────────────────────────────────────────
# QUESTIONNAIRES
# ─────────────────────────────────────────────

def run_demographics(win, gender_options, min_age=18, max_age=120):
    layout = ui.layout_for(win)
    age_question, gender_question = "What is your age?", "What is your gender?"
    age_label = _paragraph(win, age_question, layout.top - 0.03)
    age_y = layout.top - 0.03 - ui.text_height(age_label) - 0.045
    age_entry = ui.TextEntry(win, pos=(layout.left + 0.15, age_y), width=0.3)
    gender_label = _paragraph(win, gender_question, age_y - 0.1)
    gender_choice = ui.RadioGroup.vertical(
        win, (layout.left + 0.02, age_y - 0.1 - ui.text_height(gender_label) - 0.045), gender_options)

    def age_is_valid():
        return age_entry.value.isdigit() and min_age <= int(age_entry.value) <= max_age

    age_error = ui.make_text(win, f"Please enter a whole number between {min_age} and {max_age}.",
                             (layout.left + 0.33, age_y), height=ui.SMALL_HEIGHT,
                             color=config.ERROR_COLOR, align="left")
    decorations = [_title(win, "About You"), age_label, gender_label,
                   ui.Conditional(age_error, lambda: age_entry.value and not age_is_valid())]
    page_rt, _ = ui.run_page(win, [age_entry, gender_choice],
                             lambda: age_is_valid() and gender_choice.value is not None,
                             decorations=decorations)
    age = int(age_entry.value) if age_is_valid() else None
    return [
        ItemResponse("age", age_question, age, age, page_rt),
        _choice_response("gender", gender_question, gender_options, gender_choice.value, page_rt),
    ]


def _paginate_in_order(heights, available, order):
    """_paginate over items shown in `order` (indices into heights; None = as listed)."""
    order = list(range(len(heights))) if order is None else order
    return [[order[p] for p in page] for page in _paginate([heights[i] for i in order], available)]


def run_choice_questions(win, id_prefix, title, questions, first_item_num=1, order=None):
    """
    Single-choice questions stacked vertically, each with its own horizontal options
    (Qualtrics "multiple choice"), paginated to fit. questions: [(text, [options])].
    order: display order as indices into questions; item IDs always follow the listed order.
    """
    layout = ui.layout_for(win)
    title_stims, top = _header(win, title)
    question_stims = [_paragraph(win, text, 0) for text, _ in questions]
    option_block = ui.RADIO_RADIUS * 2 + 0.05       # radio row + its labels underneath
    block_heights = [ui.text_height(stim) + 0.02 + option_block + SECTION_GAP
                     for stim in question_stims]
    pages = _paginate_in_order(block_heights, top - layout.bottom, order)

    responses = []
    for page, indices in enumerate(pages):
        decorations, widgets, y = list(title_stims), [], top
        for i in indices:
            text, options = questions[i]
            question_stims[i].pos = (layout.left, y)
            decorations.append(question_stims[i])
            radio_y = y - ui.text_height(question_stims[i]) - 0.02 - ui.RADIO_RADIUS
            spacing = layout.width / len(options)
            xs = [layout.left + spacing * (k + 0.5) for k in range(len(options))]
            widgets.append(ui.RadioGroup(win, [(x, radio_y) for x in xs], labels=options,
                                         label_wrap=spacing - 0.01,
                                         hit_half_size=(spacing / 2, 0.035)))
            y -= block_heights[i]
        page_rt, _ = ui.run_page(win, widgets, _all_answered(widgets), decorations=decorations,
                                 progress_text=_page_label(page, len(pages)))
        responses += [_choice_response(f"{id_prefix}_{first_item_num + i:02d}", questions[i][0],
                                       questions[i][1], w.value, page_rt)
                      for i, w in zip(indices, widgets)]
    return responses


def run_matrix_questionnaire(win, id_prefix, title, instruction, items, scale_labels, order=None):
    """
    Qualtrics "matrix table": statements as rows, one shared agreement scale as
    columns, paginated to fit the screen. Every item must be answered (force response).
    order: display order as indices into items; item IDs always follow the listed order.
    """
    layout = ui.layout_for(win)
    text_width = layout.width * 0.42
    scale_left = layout.left + text_width + 0.03
    col_width = (layout.right - scale_left) / len(scale_labels)
    col_xs = [scale_left + col_width * (i + 0.5) for i in range(len(scale_labels))]

    title_stims, top = _header(win, title)
    instruction_stim = ui.make_text(win, instruction.strip(), (layout.left, top),
                                    height=ui.SMALL_HEIGHT, color=config.MUTED_COLOR,
                                    align="left", anchorVert="top", line_spacing=ui.LINE_SPACING)
    labels_top = top - ui.text_height(instruction_stim) - SECTION_GAP
    label_stims = [ui.make_text(win, label, (x, labels_top), height=ui.SMALL_HEIGHT,
                                color=config.MUTED_COLOR, wrap=col_width - 0.01, anchorVert="top")
                   for x, label in zip(col_xs, scale_labels)]
    rows_top = labels_top - max(ui.text_height(s) for s in label_stims) - 0.02
    header = title_stims + [instruction_stim] + label_stims

    item_stims = [ui.make_text(win, item, (layout.left + 0.02, 0), align="left", wrap=text_width)
                  for item in items]
    row_heights = [max(0.06, ui.text_height(stim) + ROW_PADDING) for stim in item_stims]
    pages = _paginate_in_order(row_heights, rows_top - layout.bottom, order)

    responses = []
    for page, indices in enumerate(pages):
        decorations, widgets, y = list(header), [], rows_top
        for row, i in enumerate(indices):
            center_y = y - row_heights[i] / 2
            if row % 2 == 0:
                decorations.append(visual.Rect(win, width=layout.card_width - 0.04,
                                               height=row_heights[i], pos=(0, center_y),
                                               units="height", fillColor=config.STRIPE_COLOR,
                                               lineColor=None))
            item_stims[i].pos = (layout.left + 0.02, center_y)
            decorations.append(item_stims[i])
            widgets.append(ui.RadioGroup(win, [(x, center_y) for x in col_xs],
                                         hit_half_size=(col_width / 2, row_heights[i] / 2)))
            y -= row_heights[i]
        page_rt, _ = ui.run_page(win, widgets, _all_answered(widgets), decorations=decorations,
                                 progress_text=_page_label(page, len(pages)))
        responses += [_choice_response(f"{id_prefix}_{i + 1:02d}", items[i], scale_labels,
                                       w.value, page_rt)
                      for i, w in zip(indices, widgets)]
    return responses

# ─────────────────────────────────────────────
# TRIAL SCREENS
# ─────────────────────────────────────────────

class ListeningScreen:
    """Shown while a stimulus plays: only the slider with its two end labels, in the same
    place as on the baseline screen. The instructions are on the page before each trial."""

    def __init__(self, win):
        self.slider = ui.ContinuousSlider(win, event.Mouse(win=win))

    def reset(self):
        self.slider.reset()

    def update_and_draw(self):
        """Draws one frame; returns the current rating (None until touched)."""
        self.slider.update()
        self.slider.draw()
        return self.slider.getRating()


def run_overall_rating(win, spec):
    """Title, question, definition, then the 1-6 rating with end labels under 1 and 6.
    Submit stays disabled until a value is chosen. Returns (rating, rt)."""
    col = _Column(win, PROMPT_WIDTH)
    col.title(spec["title"])
    col.text(spec["question"])
    col.gap(ui.PARAGRAPH_GAP)
    col.text(spec["definition"], bold=True)
    col.gap(0.05)
    scale_w = 0.72
    scale_y = col.y - 0.011
    col.y = scale_y - 0.052     # below the tick numbers
    for x, end in zip((-scale_w / 2, scale_w / 2), spec["ends"]):
        col.text(end, x=x, width=0.4, align="center", advance=False)
    col.gap(ui.BODY_HEIGHT * 1.4)
    scale_y += col.centre() - col.y   # the rating slider is not in col.stims; move it the same way
    rating = ui.RatingSlider(win, config.OVERALL_SCALE, pos=(0, scale_y), width=scale_w)
    page_rt, _ = ui.run_page(win, [rating], lambda: rating.value is not None,
                             next_label="Submit", decorations=col.stims)
    return rating.value, page_rt


def run_familiarity(win, spec):
    """Familiarity check (exclusion criterion). Returns (recognized "yes"/"no", song name)."""
    col = _Column(win, PROMPT_WIDTH)
    col.title(spec["title"])
    col.text(spec["question"])
    col.gap(0.012)
    col.text(spec["note"], color=config.MUTED_COLOR)
    col.gap(0.045)
    radio_y = col.y - ui.RADIO_RADIUS
    col.gap(ui.RADIO_RADIUS * 2 + 0.06)
    name_prompt = col.text(spec["name_prompt"])
    col.gap(0.045)
    entry_y = col.y
    col.gap(0.05)
    shift = col.centre() - col.y
    left = col.left

    name_entry = ui.TextEntry(win, pos=(0, entry_y + shift), width=col.width)
    radio_x = left + ui.RADIO_RADIUS
    choice = ui.RadioGroup(win, [(radio_x, radio_y + shift), (radio_x + 0.2, radio_y + shift)],
                           labels=["Yes", "No"], label_offset=(0.03, 0), label_align="left",
                           label_wrap=0.2, hit_half_size=(0.1, 0.03), label_height=ui.BODY_HEIGHT,
                           on_change=lambda i: name_entry.focus(i == 0))
    recognized_yes = lambda: choice.value == 0
    col.stims.remove(name_prompt)
    decorations = col.stims + [ui.Conditional(name_prompt, recognized_yes)]
    # "Yes" needs a non-empty answer before Submit is enabled
    is_complete = lambda: choice.value is not None and (not recognized_yes() or name_entry.value.strip())
    ui.run_page(win, [choice, ui.Conditional(name_entry, recognized_yes)],
                is_complete, next_label="Submit", decorations=decorations)
    name_entry.focus(False)
    if choice.value is None:
        return None, None
    return ("yes", name_entry.value) if recognized_yes() else ("no", "")
