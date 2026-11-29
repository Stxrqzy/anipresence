from src.ui.controller_navigation import ButtonRepeater, direction_buttons


def test_controller_dead_zone_and_safe_repeat_behavior():
    assert direction_buttons(0, 10000, -10000) == 0
    assert direction_buttons(0, 25000, 17000) == 8
    assert direction_buttons(0, -17000, 25000) == 1
    repeater = ButtonRepeater()
    assert repeater.sample(1 | 0x1000, 0) == [1, 0x1000]
    assert repeater.sample(1 | 0x1000, .2) == []
    assert repeater.sample(1 | 0x1000, .5) == [1]
    assert repeater.sample(1 | 0x1000, .55) == []
    repeater.sample(0, 1)
    assert repeater.sample(0x1000, 2) == [0x1000]
