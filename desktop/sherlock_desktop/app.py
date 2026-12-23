"""Application entry point for Sherlock Desktop."""
from __future__ import annotations

import argparse
import os
import sys

from . import resources


def _ensure_import_path() -> None:
    """Allow ``python desktop/sherlock_desktop`` style launches from a checkout."""
    if resources.is_frozen():
        return
    repo_root = str(resources.bundle_dir())
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _ensure_streams() -> None:
    """Windowed (no-console) builds have ``sys.stdout``/``sys.stderr`` set to None.

    Library code such as ``sites.py`` uses ``print`` for warnings, and the
    self-test prints its results, so route those streams to a log file.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        stream = open(resources.data_dir() / "desktop.log", "a", buffering=1, encoding="utf-8", errors="replace")
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream


def main(argv: list[str] | None = None) -> int:
    _ensure_streams()
    _ensure_import_path()
    parser = argparse.ArgumentParser(
        prog="sherlock-desktop",
        description="Sherlock Desktop — hunt down accounts by username across the web.",
    )
    parser.add_argument("--version", action="store_true", help="Print the app version and exit")
    parser.add_argument("--selftest", action="store_true", help="Run the offline engine self-test and exit")
    parser.add_argument("--smoke", action="store_true", help="Run the offscreen GUI smoke test and exit")
    parser.add_argument("--reset", action="store_true", help="Forget the downloaded site list and search history")
    args, _unknown = parser.parse_known_args(argv)

    if args.version:
        print(f"Sherlock Desktop {resources.VERSION}")
        return 0
    if args.reset:
        for path in (resources.user_sites_path(), resources.history_path()):
            try:
                path.unlink(missing_ok=True)
                print(f"removed {path}")
            except OSError as exc:
                print(f"could not remove {path}: {exc}")
        return 0
    if args.selftest:
        from .selftest import run_selftest

        return run_selftest()
    if args.smoke:
        from .selftest import run_smoke

        return run_smoke()

    if os.name == "nt":
        try:
            import ctypes

            setter = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
            setter.argtypes = [ctypes.c_wchar_p]
            setter.restype = ctypes.c_long
            setter("chasewyrick.Sherlock.Desktop.1")
        except Exception:
            pass

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import theme
    from .mainwindow import MainWindow

    resources.data_dir()  # make sure the per-user folder exists
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(resources.APP_NAME)
    app.setOrganizationName(resources.ORG_NAME)
    app.setApplicationVersion(resources.VERSION)
    app.setStyle("Fusion")
    app.setFont(QFont(theme.available_family(["Segoe UI Variable Text", "Segoe UI", "Inter", "Arial"]), 10))
    app.setStyleSheet(theme.stylesheet())
    icon_path = resources.asset("sherlock.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    try:
        from .engine import load_site_data

        site_data = load_site_data()
        if len(site_data) < 10:
            raise ValueError(f"only {len(site_data)} sites could be loaded")
    except Exception as exc:  # pragma: no cover - broken install
        QMessageBox.critical(None, "Sherlock", f"Could not load the site list.\n\n{exc}")
        return 1

    window = MainWindow(site_data)
    window.show()
    window.username_edit.setFocus()
    code = app.exec()
    # In-flight HTTP worker threads from a cancelled hunt (or a worker that was still
    # blocked in a request when the window closed) would otherwise delay interpreter
    # shutdown until their per-request timeout expires. All state is already persisted,
    # so leave the process as soon as the GUI loop has finished.
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
