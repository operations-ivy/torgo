import pytest
from PIL import ImageFont

import terminus_gfxfont as converter

HAVE_FONTS = all(spec.path.is_file() for spec in converter.FONTS)
needs_fonts = pytest.mark.skipif(not HAVE_FONTS, reason="the Terminus fonts aren't installed here (docs/theme.md)")


def unpack(data: bytes, count: int) -> tuple[bool, ...]:
    return tuple(bool(code >> (7 - place) & 1) for code in data for place in range(8))[:count]


def test_bits_pack_without_padding_rows():
    bits = (True, False, True) * 5  # 15 bits: two bytes, the last one short
    data = converter.pack(bits)
    assert data == bytes([0b10110110, 0b11011010])
    assert unpack(data, len(bits)) == bits


@needs_fonts
@pytest.mark.parametrize("spec", converter.FONTS, ids=lambda spec: spec.name)
def test_a_space_has_no_ink(spec):
    space = converter.render(ImageFont.truetype(spec.path, spec.size), " ")
    assert (space.width, space.height, space.bits) == (0, 0, ())
    assert space.advance == spec.size // 2


@needs_fonts
@pytest.mark.parametrize("spec", converter.FONTS, ids=lambda spec: spec.name)
def test_every_glyph_sits_in_its_cell(spec):
    font = converter.load(spec)
    assert len(font.glyphs) == converter.LAST - converter.FIRST + 1
    for code, glyph in enumerate(font.glyphs, converter.FIRST):
        assert glyph.advance == spec.size // 2, chr(code)  # monospace: wrapping counts characters
        if glyph.width:
            assert 0 <= glyph.x_offset and glyph.x_offset + glyph.width <= glyph.advance, chr(code)
            assert -font.ascent <= glyph.y_offset and glyph.y_offset + glyph.height <= font.line_height - font.ascent, chr(code)
            assert len(glyph.bits) == glyph.width * glyph.height


@needs_fonts
def test_the_committed_header_is_up_to_date():
    expected = converter.header(converter.load(spec) for spec in converter.FONTS)
    assert converter.OUT.read_text() == expected, "run tools/terminus_gfxfont.py"
