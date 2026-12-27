import pytest


def _load_tray_module():
    pytest.importorskip("PIL")
    pytest.importorskip("pystray")
    pytest.importorskip("customtkinter")
    pytest.importorskip("pypixelcolor")
    return pytest.importorskip("ipixel_twitch.gui.tray")


def test_icon_uses_requested_color():
    tray = _load_tray_module()

    image = tray._create_icon_image("#123456")

    assert image.getpixel((11, 11)) == (18, 52, 86, 255)


def test_status_icons_have_distinct_colors():
    tray = _load_tray_module()

    connected = tray._create_status_icon("connected: 32x32 panel")
    failed = tray._create_status_icon("connection failed")
    disconnected = tray._create_status_icon("disconnected")

    assert connected.getpixel((11, 11)) == (0, 204, 102, 255)
    assert failed.getpixel((11, 11)) == (255, 68, 68, 255)
    assert disconnected.getpixel((11, 11)) == (145, 70, 255, 255)
