# -*- coding: utf-8 -*-
"""
IN-code 入口
==================
运行方式：python main.py

打包（冻结）状态下没有控制台，任何未捕获异常/打印都可能直接静默退出，
因此冻结时把 stdout/stderr 重定向到日志文件，并安装崩溃钩子，
便于定位"运行后软件自动退出"类问题。
"""
import faulthandler
import os
import sys
import threading


# ============================================================
# Wine / Winlator 兼容：PyInstaller 6+ 把 DLL 放在 _internal\
# 并用 LOAD_LIBRARY_SEARCH_* 安全标志加载，Wine 不认这个标志，
# 导致 import PyQt6.QtWidgets 时找不到 Qt6Widgets.dll 的依赖。
# 这里在导入 PyQt6 之前，手动把 _internal 下所有目录加入
# DLL 搜索路径。
# ============================================================
def _wine_compat_dll_path():
    if not getattr(sys, "frozen", False):
        return
    try:
        base = os.path.dirname(sys.executable)
        internal = os.path.join(base, "_internal")
        # 顶层 + PyQt6\Qt6\bin
        for d in (internal,
                  os.path.join(internal, "PyQt6"),
                  os.path.join(internal, "PyQt6", "Qt6"),
                  os.path.join(internal, "PyQt6", "Qt6", "bin")):
            if os.path.isdir(d):
                try:
                    os.add_dll_directory(d)
                except (OSError, AttributeError):
                    pass
                # 同时塞进 PATH 兜底
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


_wine_compat_dll_path()


def _setup_crash_logging():
    """冻结状态下：重定向输出 + 记录未捕获异常到日志文件。"""
    if not getattr(sys, "frozen", False):
        return
    log_dir = os.path.join(os.path.expanduser("~"), ".incode_pro", "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "app.log")
    # stdout/stderr 重定向（无控制台时二者为 None，print/异常会炸掉进程）
    log_file = open(log_path, "a", encoding="utf-8", buffering=1)
    sys.stdout = log_file
    sys.stderr = log_file
    faulthandler.enable(log_file)

    def _excepthook(exc_type, exc, tb):
        import traceback
        sys.stderr.write("=== 未捕获异常 ===\n")
        traceback.print_exception(exc_type, exc, tb, file=sys.stderr)
        sys.stderr.flush()
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _excepthook

    def _thread_hook(args):
        import traceback
        sys.stderr.write("=== 线程未捕获异常 ===\n")
        traceback.print_exception(args.exc_type, args.exc_value,
                                  args.exc_traceback, file=sys.stderr)
        sys.stderr.flush()

    threading.excepthook = _thread_hook


def _project_arg(argv):
    """从命令行参数中找出要打开的文件（双击 / 打开方式传入时系统会把路径作为参数）。"""
    from core.project import PROJECT_EXT, SOURCE_EXTS

    # 包含源码、PyInstaller exe（解包）、项目文件
    suffixes = {PROJECT_EXT.lower(), ".ccproj", ".exe"} | SOURCE_EXTS
    for arg in argv[1:]:
        if arg.startswith("-"):
            continue
        if os.path.splitext(arg)[1].lower() in suffixes and os.path.exists(arg):
            return arg
    return None


def main():
    _setup_crash_logging()
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    from ui.main_window import MainWindow

    # WebEngine 必须在 QApplication 创建之前导入（否则抛
    # ImportError: must be imported or AA_ShareOpenGLContexts must be set）
    try:
        import PyQt6.QtWebEngineWidgets  # noqa: F401
        _webengine_ok = True
    except ImportError:
        _webengine_ok = False
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

    app = QApplication(sys.argv)
    app.setApplicationName("IN-code 工程版")

    # 首次启动：弹模型选择向导
    from ui.first_run_wizard import FirstRunWizard, is_first_run
    if is_first_run():
        wiz = FirstRunWizard()
        wiz.exec()

    # 启动时加载用户已安装的扩展
    try:
        from core.extensions import load_all_extensions
        load_all_extensions()
    except Exception:
        pass

    win = MainWindow()

    # 命令行传入项目文件（双击 .incode / .ccproj 打开）时直接载入
    project_path = _project_arg(sys.argv)
    if project_path:
        win.open_project(project_path)
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "app.ico")
    if os.path.exists(icon_path):
        from PyQt6.QtGui import QIcon
        app.setWindowIcon(QIcon(icon_path))

    # 启动动画：播放期间主窗口已创建但不显示，动画淡出后再亮相；
    # WebEngine 不可用或自测模式下直接显示主窗口
    # 打包后资源在 _MEIPASS（onedir 的 _internal 目录）下
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    html = os.path.join(base, "assets", "splash.html")
    use_splash = _webengine_ok and ("--selftest-run" not in sys.argv) and os.path.exists(html)
    if use_splash:
        try:
            from ui.splash import SplashScreen
            splash = SplashScreen(html, on_finish=win.show)
            splash.show()
        except Exception:
            import traceback
            traceback.print_exc()
            win.show()
    else:
        win.show()

    # 自测模式（排查打包版运行崩溃）：--selftest-run
    if "--selftest-run" in sys.argv:
        from PyQt6.QtCore import QTimer
        def step_run():
            win.stack.setCurrentWidget(win.trad_page)   # 直接切传统模式（跳过动画）
            win.trad_page.set_code("print('hello selftest')\nprint(1+1)")
            win._start_run(win.trad_page.code())
        def step_done():
            print("[selftest] 运行完成，软件仍存活")
            sys.stdout.flush()
            QTimer.singleShot(3000, lambda: app.exit(0))   # 3秒后才退出
        win._run_done_once = False
        orig = win.terminal.append_line
        def watch(text):
            orig(text)
            if "运行结束" in text and not win._run_done_once:
                win._run_done_once = True
                step_done()
        win.terminal.append_line = watch
        QTimer.singleShot(1000, step_run)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
