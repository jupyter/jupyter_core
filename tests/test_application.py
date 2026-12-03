from __future__ import annotations

import asyncio
import os
import shutil
import sys
from tempfile import mkdtemp
from unittest.mock import patch

import pytest
from traitlets import Integer, TraitError

from jupyter_core import paths
from jupyter_core.application import JupyterApp, JupyterAsyncApp, NoStart
from jupyter_core.utils import ensure_event_loop

pjoin = os.path.join


def test_basic():
    JupyterApp()


def test_default_traits():
    app = JupyterApp()
    for trait_name in app.traits():
        getattr(app, trait_name)


class DummyApp(JupyterApp):
    name = "dummy-app"
    m = Integer(0, config=True)
    n = Integer(0, config=True)


_dummy_config = """
c.DummyApp.n = 10
"""


def test_custom_config():
    app = DummyApp()
    td = mkdtemp()
    fname = pjoin(td, "config.py")
    with open(fname, "w", encoding="utf-8") as f:
        f.write(_dummy_config)
    app.initialize(["--config", fname])
    shutil.rmtree(td)
    assert app.config_file == fname
    assert app.n == 10


def test_cli_override():
    app = DummyApp()
    td = mkdtemp()
    fname = pjoin(td, "config.py")
    with open(fname, "w", encoding="utf-8") as f:
        f.write(_dummy_config)
    app.initialize(["--config", fname, "--DummyApp.n=20"])
    shutil.rmtree(td)
    assert app.n == 20


def test_generate_config():
    td = mkdtemp()
    app = DummyApp(config_dir=td)
    app.initialize(["--generate-config"])
    assert app.generate_config

    with pytest.raises(NoStart):
        app.start()

    assert os.path.exists(os.path.join(td, "dummy_app_config.py"))


def test_load_config():
    config_dir = mkdtemp()
    os.environ["JUPYTER_CONFIG_PATH"] = str(config_dir)
    with open(pjoin(config_dir, "dummy_app_config.py"), "w", encoding="utf-8") as f:
        f.write("c.DummyApp.m = 1\n")
        f.write("c.DummyApp.n = 1")

    app = DummyApp(config_dir=config_dir)
    app.initialize([])

    assert app.n == 1, "Loaded config from config dir"
    assert app.m == 1, "Loaded config from config dir"

    shutil.rmtree(config_dir)
    del os.environ["JUPYTER_CONFIG_PATH"]


def test_load_config_no_cwd():
    config_dir = mkdtemp()
    wd = mkdtemp()
    with open(pjoin(wd, "dummy_app_config.py"), "w", encoding="utf-8") as f:
        f.write("c.DummyApp.m = 1\n")
        f.write("c.DummyApp.n = 1")
    with patch.object(os, "getcwd", lambda: wd):
        app = DummyApp(config_dir=config_dir)
        app.initialize([])

    assert app.n == 0
    assert app.m == 0

    shutil.rmtree(config_dir)
    shutil.rmtree(wd)


@pytest.mark.parametrize(
    "config_source",
    [
        "default",
        "constructor",
        "assignment",
        "same-value-assignment",
        "cached-default",
        "rolled-back-assignment",
        "config-path",
        "file",
    ],
)
def test_load_config_without_user_paths(monkeypatch, tmp_path, config_source):
    user_dir = tmp_path / "user"
    user_dir.mkdir()
    (user_dir / "jupyter_config.py").write_text("c.DummyApp.m = 1", encoding="utf-8")
    app_config = user_dir / "dummy_app_config.py"
    app_config.write_text("c.DummyApp.n = 2", encoding="utf-8")
    monkeypatch.delenv("JUPYTER_NO_CONFIG", raising=False)
    monkeypatch.delenv("JUPYTER_CONFIG_PATH", raising=False)
    monkeypatch.setenv("JUPYTER_CONFIG_DIR", str(user_dir))
    monkeypatch.setattr(paths, "ENABLE_USER_PATHS", False)

    if config_source == "constructor":
        app = DummyApp(config_dir=str(user_dir))
        assert app.trait_defaults("config_dir") == str(user_dir)
    elif config_source == "file":
        app = DummyApp(config_file=str(app_config))
    elif config_source == "config-path":
        monkeypatch.setenv("JUPYTER_CONFIG_PATH", str(user_dir))
        app = DummyApp()
    else:
        app = DummyApp()
        assert app.config_dir == str(user_dir)
        if config_source == "assignment":
            with app.hold_trait_notifications():
                app.config_dir = str(tmp_path / "other")
                app.config_dir = str(user_dir)
        elif config_source == "same-value-assignment":
            app.config_dir = str(user_dir)
        elif config_source == "cached-default":
            monkeypatch.setenv("JUPYTER_CONFIG_DIR", str(tmp_path / "other"))
        elif config_source == "rolled-back-assignment":
            with pytest.raises(TraitError, match="an int"), app.hold_trait_notifications():  # noqa: PT012
                app.config_dir = str(tmp_path / "other")
                app.m = "invalid"

    app.load_config_file(suppress_errors=False)
    if config_source in {"constructor", "assignment", "config-path"}:
        assert (app.m, app.n) == (1, 2)
    elif config_source == "file":
        assert (app.m, app.n) == (0, 2)
    else:
        assert (app.m, app.n) == (0, 0)

    if config_source == "rolled-back-assignment":
        with app.hold_trait_notifications():
            app.config_dir = str(tmp_path / "other")
            app.config_dir = str(user_dir)
        app.load_config_file(suppress_errors=False)
        assert (app.m, app.n) == (1, 2)


def test_load_bad_config():
    config_dir = mkdtemp()
    os.environ["JUPYTER_CONFIG_PATH"] = str(config_dir)
    with open(pjoin(config_dir, "dummy_app_config.py"), "w", encoding="utf-8") as f:
        f.write('c.DummyApp.m = "a\n')  # Syntax error

    with pytest.raises(SyntaxError):  # noqa: PT012
        app = DummyApp(config_dir=config_dir)
        app.raise_config_file_errors = True
        app.initialize([])

    shutil.rmtree(config_dir)
    del os.environ["JUPYTER_CONFIG_PATH"]


def test_runtime_dir_changed():
    app = DummyApp()
    td = mkdtemp()
    shutil.rmtree(td)
    app.runtime_dir = td
    assert os.path.isdir(td)
    shutil.rmtree(td)


class AsyncioRunApp(JupyterApp):
    async def _inner(self):
        pass

    def start(self):
        asyncio.run(self._inner())


def test_asyncio_run():
    AsyncioRunApp.launch_instance([])
    AsyncioRunApp.clear_instance()


class SyncTornadoApp(JupyterApp):
    async def _inner(self):
        self.running_loop = asyncio.get_running_loop()

    def start(self):
        self.starting_loop = ensure_event_loop()
        loop = asyncio.get_event_loop()
        loop.run_until_complete(self._inner())
        loop.close()


def test_sync_tornado_run():
    SyncTornadoApp.launch_instance([])
    app = SyncTornadoApp.instance()
    assert app.running_loop == app.starting_loop
    SyncTornadoApp.clear_instance()


class AsyncApp(JupyterAsyncApp):
    async def initialize_async(self, argv):
        self.value = 10

    async def start_async(self):
        assert self.value == 10


def test_async_app():
    AsyncApp.launch_instance([])
    app = AsyncApp.instance()
    assert app.value == 10
    AsyncApp.clear_instance()


class AsyncTornadoApp(AsyncApp):
    _prefer_selector_loop = True


@pytest.mark.skipif(sys.platform == "win32", reason="does not run on windows")
def test_async_tornado_app():
    AsyncTornadoApp.launch_instance([])
    app = AsyncApp.instance()
    assert app._prefer_selector_loop is True
    AsyncTornadoApp.clear_instance()
