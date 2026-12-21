import dataclasses

import pytest
from PIL import ImageChops

from torgo import face
from torgo.face import State


def blank_screen():
    """A frame with no head: the background and vignette on their own."""
    return face.render(face.Expression())


def lit_box(image):
    """The box around everything the head and its glow add to the background."""
    return ImageChops.difference(image, blank_screen()).getbbox()


def mouth_cells(expression):
    return sum(row.count("M") for row in expression.grid)


@pytest.mark.parametrize("state", list(State))
def test_every_state_has_a_full_size_grid(state):
    grid = face.expression(state, tick=1, level=0.5).grid
    assert len(grid) == face.GRID_ROWS
    assert all(len(row) == face.GRID_COLUMNS for row in grid)


@pytest.mark.parametrize("state", list(State))
def test_every_state_renders_at_the_screens_size(state):
    image = face.render(face.expression(state, tick=1, level=0.5))
    assert image.size == (face.WIDTH, face.HEIGHT)
    assert image.mode == "RGB"


def test_the_states_look_different():
    looks = {
        state: face.render(face.expression(state, tick=3, level=0.5)).tobytes()
        for state in State
    }
    assert len(set(looks.values())) == len(State)


def test_the_head_fills_the_screen():
    # The floating head takes up the majority of the screen (the user, 2026-12-20).
    left, top, right, bottom = lit_box(face.render(face.expression(State.IDLE, tick=0)))
    assert right - left > 0.72 * face.WIDTH
    assert bottom - top > 0.70 * face.HEIGHT


def test_the_head_bobs_gently():
    bobs = [face.expression(State.IDLE, tick).bob for tick in range(face.BOB_TICKS)]
    assert min(bobs) < 0 < max(bobs)  # it floats up and settles
    assert max(abs(bob) for bob in bobs) <= face.BOB_PIXELS + 1e-9


def test_speaking_the_mouth_opens_with_the_voice():
    quiet = face.expression(State.SPEAKING, tick=2, level=0.0)
    loud = face.expression(State.SPEAKING, tick=2, level=1.0)
    assert mouth_cells(loud) > mouth_cells(quiet)
    quiet_image = face.render(quiet).tobytes()
    loud_image = face.render(loud).tobytes()
    assert quiet_image != loud_image


def test_a_blink_shuts_the_eyes():
    assert face.expression(State.IDLE, blinking=True) != face.expression(State.IDLE)


def test_the_eyes_follow_the_gaze_when_listening():
    left = face.expression(State.LISTENING, gaze=(-1.0, 0.0))
    right = face.expression(State.LISTENING, gaze=(1.0, 0.0))
    assert left.grid != right.grid


def test_dizzy_rolls_the_eyes_and_sways():
    sways = [face.expression(State.DIZZY, tick).sway for tick in range(16)]
    assert min(sways) < 0 < max(sways)  # it sways both ways
    assert len({round(sway, 3) for sway in sways}) >= 6


def test_thinking_scans_the_eyes():
    grids = {face.expression(State.THINKING, tick).grid for tick in range(16)}
    assert len(grids) >= 3  # the pupils move to several places as it thinks


def test_sleeping_drifts_a_z():
    assert face.expression(State.SLEEPING, tick=4).glyphs
    assert (
        face.expression(State.SLEEPING, tick=4).glyphs
        != face.expression(State.SLEEPING, tick=10).glyphs
    )


def test_low_battery_and_sleep_are_dim():
    assert face.expression(State.LOW_BATTERY, tick=1).brightness < 1.0
    assert face.expression(State.SLEEPING, tick=1).brightness < 1.0


def test_afterglow_leaves_a_fading_trace():
    lit = face.expression(State.IDLE)
    blank = face.Expression()
    with_glow = face.Screen(face.FaceSettings(afterglow=True))
    without = face.Screen(face.FaceSettings(afterglow=False))
    for screen in (with_glow, without):
        screen.draw(lit)
    assert with_glow.draw(blank).tobytes() != without.draw(blank).tobytes()


def test_the_background_shows_through_behind_the_head():
    image = face.render(face.expression(State.IDLE, tick=0))
    corner = image.getpixel((4, face.HEIGHT - 4))
    # The corner is background, dimmed by the vignette: dark, not black, not lit.
    assert sum(corner) < 120


def test_settings_load_from_yaml(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("face:\n  glow: false\n  afterglow: false\n")
    assert face.load_settings(path) == face.FaceSettings(glow=False, afterglow=False)


def test_an_unknown_state_is_refused():
    with pytest.raises(ValueError):
        face.expression("grumpy")  # type: ignore[arg-type]


def test_screen_caches_frames_without_afterglow():
    screen = face.Screen(face.FaceSettings(afterglow=False))
    frame = face.expression(State.IDLE, 3)
    assert screen.draw(frame) is screen.draw(frame)


def test_screen_cache_keys_on_whole_pixel_offsets():
    screen = face.Screen(face.FaceSettings(afterglow=False))
    frame = face.expression(State.IDLE, 3)
    nudged = dataclasses.replace(frame, bob=round(frame.bob) + 0.2)
    assert screen.draw(nudged) is screen.draw(frame)


def test_screen_cache_is_bounded():
    screen = face.Screen(face.FaceSettings(afterglow=False))
    base = face.expression(State.IDLE)
    first = screen.draw(base)
    # Each sway is a different frame to the cache: enough of them push the first out.
    for sway in range(1, face.Screen.CACHE_FRAMES + 1):
        screen.draw(dataclasses.replace(base, sway=sway))
    assert screen.draw(base) is not first
