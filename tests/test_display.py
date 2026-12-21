from PIL import Image

from torgo.display import changed_box


def test_whole_screen_with_no_previous_frame():
    image = Image.new("RGB", (240, 280))
    assert changed_box(None, image) == (0, 0, 240, 280)


def test_nothing_when_unchanged():
    image = Image.new("RGB", (240, 280), "navy")
    assert changed_box(image, image.copy()) is None


def test_only_the_changed_rectangle():
    previous = Image.new("RGB", (240, 280))
    image = previous.copy()
    image.putpixel((10, 20), (255, 0, 0))
    image.putpixel((30, 25), (0, 255, 0))
    assert changed_box(previous, image) == (10, 20, 31, 26)
