import threading

import pytest


def _load_app_class():
    for dependency in ("PIL", "pystray", "customtkinter", "pypixelcolor"):
        pytest.importorskip(dependency)
    module = pytest.importorskip("ipixel_twitch.gui.app")
    return module.GuiApp


class FakeEngine:
    def __init__(self):
        self.config_store = self
        self.calls = []
        self.status = type("Status", (), {"running": False})()

    async def stop(self):
        self.calls.append(("stop", threading.get_ident()))

    async def close(self):
        self.calls.append(("close", threading.get_ident()))


class FakeTray:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeWindow:
    def __init__(self):
        self.destroyed = False
        self.scheduled = None

    def after(self, delay, callback):
        self.scheduled = callback

    def destroy(self):
        self.destroyed = True


def test_quit_closes_store_on_engine_loop():
    app_class = _load_app_class()
    engine = FakeEngine()
    app = app_class(engine)
    loop = app._start_async_loop()
    thread = app._loop_thread
    tray = FakeTray()
    window = FakeWindow()
    app._tray = tray
    app._window = window

    app._quit()

    assert [name for name, thread_id in engine.calls] == ["stop", "close"]
    assert all(thread_id == thread.ident for name, thread_id in engine.calls)
    assert all(thread_id != threading.get_ident() for name, thread_id in engine.calls)
    assert thread.is_alive() is False
    assert loop.is_closed() is True
    assert tray.stopped is True
    assert window.destroyed is True


def test_tray_quit_is_marshalled_to_window_thread():
    app_class = _load_app_class()
    app = app_class(FakeEngine())
    window = FakeWindow()
    app._window = window
    calls = []
    app._quit = lambda: calls.append(threading.get_ident())
    tray_thread = threading.Thread(target=app._on_quit)

    tray_thread.start()
    tray_thread.join()

    assert calls == []
    assert window.scheduled is not None
    window.scheduled()
    assert calls == [threading.get_ident()]
