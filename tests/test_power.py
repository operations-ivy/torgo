from torgo.power import CANCEL, IDLE_CLOSES, Action, PowerMenu


class Bubble:
    def __init__(self) -> None:
        self.menus: list[list[str]] = []
        self.done: list[Action] = []

    def menu(self) -> PowerMenu:
        return PowerMenu(show=self.menus.append, act=self.done.append)


def tap(menu: PowerMenu, at: float, held: float = 0.1) -> bool:
    menu.press(True, at)
    return menu.press(False, at + held)


def opened(bubble: Bubble) -> PowerMenu:
    menu = bubble.menu()
    tap(menu, 0.0)
    tap(menu, 0.3)
    assert tap(menu, 0.6)
    return menu


def test_three_quick_taps_open_it():
    bubble = Bubble()
    menu = opened(bubble)
    assert menu.open
    assert bubble.menus == [["POWER OFF", "RESTART"]]


def test_two_taps_dont():
    bubble = Bubble()
    menu = bubble.menu()
    assert not tap(menu, 0.0)
    assert not tap(menu, 0.3)
    assert not menu.open


def test_slow_taps_dont():
    bubble = Bubble()
    menu = bubble.menu()
    for at in (0.0, 1.0, 2.0):
        assert not tap(menu, at)


def test_a_hold_breaks_the_run():
    bubble = Bubble()
    menu = bubble.menu()
    tap(menu, 0.0)
    tap(menu, 0.3)
    assert not tap(menu, 0.6, held=1.0)  # the talk button
    assert not tap(menu, 1.8)


def test_powering_off_takes_a_second_tap():
    bubble = Bubble()
    menu = opened(bubble)
    menu.choose(0, 1.0)
    assert bubble.menus[-1] == ["TAP: POWER OFF", CANCEL]
    assert bubble.done == []
    menu.choose(0, 1.5)
    assert bubble.done == [Action.POWER_OFF]
    assert menu.done is Action.POWER_OFF


def test_restart():
    bubble = Bubble()
    menu = opened(bubble)
    menu.choose(1, 1.0)
    assert bubble.menus[-1] == ["TAP: RESTART", CANCEL]
    menu.choose(0, 1.5)
    assert bubble.done == [Action.RESTART]


def test_cancel_closes_it_and_does_nothing():
    bubble = Bubble()
    menu = opened(bubble)
    menu.choose(0, 1.0)
    menu.choose(1, 1.5)
    assert bubble.done == []
    assert not menu.open
    assert bubble.menus[-1] == []


def test_it_closes_itself_when_left_alone():
    bubble = Bubble()
    menu = opened(bubble)
    menu.choose(0, 1.0)
    menu.tick(1.0 + IDLE_CLOSES - 0.1)
    assert menu.open
    menu.tick(1.0 + IDLE_CLOSES)
    assert not menu.open
    assert bubble.done == []
