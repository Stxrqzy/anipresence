"""Shared timing for transitions in the desktop."""


def duration(cfg, milliseconds):
    speed = getattr(cfg, "animation_speed", 100)
    return round(milliseconds * 100 / (speed if speed in (50, 75, 100, 125, 150, 200) else 100))
