import pytest

from torgo_gateway.speaking import sentences


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Everest. Obviously.", ["Everest.", "Obviously."], id="two sentences"),
        pytest.param('He said "no." Then left!', ['He said "no."', "Then left!"], id="closing quote kept"),
        pytest.param("It's 8.8 kilometres tall", ["It's 8.8 kilometres tall"], id="decimal point"),
        pytest.param("  ", [], id="blank"),
    ],
)
def test_sentences(text, expected):
    assert sentences(text) == expected
