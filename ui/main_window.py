# -*- coding: utf-8 -*-
"""
主窗口
======
- 顶部导航栏（两种模式共用）：
  退出AI模式/进入AI模式｜库安装｜文件｜终端｜AI设置｜编程语言｜导出｜模型管理｜Github｜运行｜设置
- 中部：QStackedWidget 承载 AI 模式页 / 传统模式页，一键互相切换。
- 底部：共享终端停靠面板（显示程序运行输出日志）。
"""
import os
import webbrowser
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
                             QPushButton, QComboBox, QStackedWidget, QMenu,
                             QFileDialog, QMessageBox, QInputDialog, QDialog,
                             QLabel, QLineEdit, QRadioButton,
                             QDialogButtonBox, QFormLayout, QDockWidget)

from config.settings import Settings, APP_NAME, APP_VERSION
from core.project import Project, PROJECT_EXT, LANG_EXT, LANG_NAMES, EXT_LANG, SOURCE_EXTS
from core.ai_client import AIWorker, ChatWorker
from core.compiler import RunWorker
from core.library_installer import LibraryInstallWorker
from core.exporter import export_source, export_exe
from core.android_exporter import ApkBuildWorker, wsl_installed, install_wsl
from core.harmony_exporter import (detect_harmony_env, generate_stage_project,
                                   HarmonyBuildWorker)
from .ai_mode import AIModePage
from .traditional_mode import TraditionalModePage
from .settings_dialog import SettingsDialog
from .widgets.terminal import TerminalPanel
from .widgets.styles import GLOBAL_QSS, GLOW_QSS
from .widgets.light_stage import LightStage
from .widgets.particle_transition import ParticleTransition
from .widgets.git_panel import GitPanel
from core.git_integration import init_settings as _init_git_settings
from .dialogs.status_dialogs import (CompileDialog, LibraryInstallDialog,
                                     UnderstandFailureDialog)


# ================================================================ 模型管理对话框
class ModelDialog(QDialog):
    """模型管理 / 模型接口编辑：切换云端API模式 / 本地Ollama模式，编辑接口与模型名。"""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("模型管理")
        self.resize(480, 260)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QDialog{background:transparent;}")

        lay = QVBoxLayout(self)
        form = QFormLayout()

        # 模式切换
        row = QHBoxLayout()
        self.rb_cloud = QRadioButton("云端 DeepSeek API")
        self.rb_local = QRadioButton("本地 Ollama 模型")
        self.rb_cloud.setChecked(settings.get("model_mode") != "local")
        self.rb_local.setChecked(settings.get("model_mode") == "local")
        row.addWidget(self.rb_cloud)
        row.addWidget(self.rb_local)
        row.addStretch(1)
        form.addRow("模型模式", row)

        self.edit_base = QLineEdit(settings.get("api_base"))
        self.edit_cloud = QLineEdit(settings.get("cloud_model"))
        self.edit_host = QLineEdit(settings.get("ollama_host"))
        self.edit_local = QLineEdit(settings.get("local_model"))
        form.addRow("云端接口地址", self.edit_base)
        form.addRow("云端模型名", self.edit_cloud)
        form.addRow("Ollama 服务地址", self.edit_host)
        form.addRow("本地模型名", self.edit_local)
        lay.addLayout(form)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._save)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def _save(self):
        s = self.settings
        s.set("model_mode", "local" if self.rb_local.isChecked() else "cloud")
        s.set("api_base", self.edit_base.text().strip())
        s.set("cloud_model", self.edit_cloud.text().strip())
        s.set("ollama_host", self.edit_host.text().strip())
        s.set("local_model", self.edit_local.text().strip())
        self.accept()

    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QColor, QPainterPath
        from PyQt6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        p.fillPath(path, QColor(20, 22, 26, 235))
        p.setPen(QColor(126, 231, 135, 60))
        p.drawPath(path)
        p.end()


# ================================================================ 主窗口
class PycdcDownloadWorker(QThread):
    """后台下载 pycdc.exe，避免阻塞界面。"""

    progress = pyqtSignal(int, int, str)   # 已下载, 总大小, 提示文本
    done = pyqtSignal(str)                 # 安装路径
    failed = pyqtSignal(str)

    def run(self):
        try:
            from core.decompiler import download_pycdc
            path = download_pycdc(
                progress_cb=lambda d, t, m="": self.progress.emit(d, t, m))
            self.done.emit(str(path))
        except Exception as e:
            self.failed.emit(str(e))


class DecompileTargetDialog(QDialog):
    """选择批量反编译目标的对话框：自动列出可反编译的目录，避免手动翻文件夹。"""

    def __init__(self, candidates: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QListWidget, QDialogButtonBox, QLabel
        self.setWindowTitle("批量反编译")
        self.resize(620, 380)
        self._chosen: str | None = None

        lay = QVBoxLayout(self)
        tip = QLabel("自动识别到以下可反编译的目录（选一个直接开始）：\n"
                     "提示：也可以选程序安装根目录，会自动进入 _internal 等子目录。")
        tip.setStyleSheet("color: #888; font-size: 12px;")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.list = QListWidget()
        for label, path in candidates:
            self.list.addItem(f"{label}\n    {path}")
        self.list.setCurrentRow(0)
        lay.addWidget(self.list, 1)

        box = QDialogButtonBox()
        self.btn_browse = box.addButton("浏览其它目录…",
                                        QDialogButtonBox.ButtonRole.ActionRole)
        box.addButton("开始反编译", QDialogButtonBox.ButtonRole.AcceptRole)
        box.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_browse.clicked.connect(self._browse)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

        self._paths = [p for _label, p in candidates]

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "选择目录（安装根目录也可以）")
        if d:
            self._chosen = d
            self.accept()

    def selected_path(self) -> str | None:
        if self._chosen:
            return self._chosen
        row = self.list.currentRow()
        if 0 <= row < len(self._paths):
            return self._paths[row]
        return None


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = Settings()
        self.project = Project(language=self.settings.get("language", "python"))
        _init_git_settings(self.settings)   # 注入 settings 到 git_integration

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(1180, 760)
        self.setStyleSheet(GLOBAL_QSS)

        # ---------------- 工作线程引用（防止被回收）
        self._ai_worker: AIWorker | None = None
        self._run_worker: RunWorker | None = None
        self._lib_worker: LibraryInstallWorker | None = None
        self._chat_worker: ChatWorker | None = None
        self._apk_worker: ApkBuildWorker | None = None
        self._animating = False   # 模式切换动画进行中标志（防连点）
        self._lib_retry = 0       # AI 请求装库后自动重试翻译的轮数（防死循环）
        self._ai_hint = ""        # 装库完成后追加给 AI 的补充提示

        # ---------------- 页面
        self.ai_page = AIModePage()
        self.trad_page = TraditionalModePage()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.ai_page)
        self.stack.addWidget(self.trad_page)
        # 粒子转场层：覆盖在页面栈上，模式切换时做消散/拼接
        self._transition = ParticleTransition(self.stack)

        # ---------------- 中央区域 = 光场背景 + 导航栏 + 页面栈
        self.stage = LightStage()
        cl = QVBoxLayout(self.stage)
        cl.setContentsMargins(8, 6, 8, 4)
        cl.setSpacing(4)
        cl.addLayout(self._build_navbar())
        cl.addWidget(self.stack, 1)

        # ---------------- 底部终端面板（位于光场画布内，背景光可延续到底部）
        self.terminal = TerminalPanel()
        self.terminal.setFixedHeight(170)
        self.terminal.setVisible(False)   # 默认处于 AI 模式：不显示终端
        cl.addWidget(self.terminal)
        self.terminal_dock = self.terminal   # 兼容旧调用：show/hide/isVisible

        self.setCentralWidget(self.stage)

        # ---------------- 状态栏 ----------------
        self.status_label = QLabel("就绪")
        self.statusBar().addPermanentWidget(self.status_label)

        # ---------------- Git 面板（右侧 dock，默认隐藏） ----------------
        self.git_panel = GitPanel()
        self.git_dock = QDockWidget("Git", self)
        self.git_dock.setWidget(self.git_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.git_dock)
        self.git_dock.setVisible(False)
        self.git_panel.status_changed.connect(
            lambda s: self.status_label.setText(s)
        )

        # ---------------- 页面信号 ----------------
        self.trad_page.ask_ai.connect(self._on_ask_ai)
        self.trad_page.edit_api.connect(self._open_model_dialog)
        self.trad_page.model_changed.connect(
            lambda m: self.settings.set("local_model", m))
        self.trad_page.insert_to_editor.connect(self._on_insert_ai_code)
        # 文件树的反编译入口
        self.trad_page.decompile_requested.connect(self._decompile_file)
        self.trad_page.decompile_dir_requested.connect(self._decompile_dir)
        # 文件树打开文件：状态栏提示 + 语言跟随
        self.trad_page.file_opened.connect(self._on_tree_file_opened)

        self._sync_language(self.project.language)

        # ---------------- 主题（工程版：仅强调色，无沉浸光感） ----------------
        self._apply_accent_color(self.settings.get("accent_color", "#6366f1"))

    # ================================================================ 主题
    def _apply_accent_color(self, hex_color: str):
        """应用强调色到全局样式。"""
        self.setStyleSheet(GLOBAL_QSS)

    # ================================================================ 导航栏
    def _nav_btn(self, text, handler, checkable=False) -> QPushButton:
        b = QPushButton(text)
        b.setProperty("nav", True)
        b.setCheckable(checkable)
        b.clicked.connect(handler)
        return b

    def _build_navbar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(6)

        # 模式切换按钮（AI模式显示"退出AI模式"，传统模式显示"进入AI模式"）
        self.btn_mode = self._nav_btn("退出AI模式", self._toggle_mode)
        bar.addWidget(self.btn_mode)

        bar.addWidget(self._nav_btn("库安装", self._install_library))

        # 文件菜单
        self.btn_file = self._nav_btn("文件", lambda: None)
        m = QMenu(self)
        m.addAction("新建", self._file_new)
        m.addAction("打开…", self._file_open)
        m.addAction("保存", self._file_save)
        m.addAction("另存为…", lambda: self._file_save(save_as=True))
        m.addSeparator()
        m.addAction("解包程序（exe / asar）…", self._unpack_pick)
        m.addAction("反编译 .pyc…", self._decompile_file_pick)
        m.addAction("反编译程序目录（自动识别）…", self._decompile_dir_pick)
        m.addAction("打开 pycdc 工具目录", self._open_pycdc_dir)
        self.btn_file.setMenu(m)
        bar.addWidget(self.btn_file)

        bar.addWidget(self._nav_btn("终端", self._toggle_terminal))
        bar.addWidget(self._nav_btn("AI设置", self._open_ai_settings))

        # 编程语言切换
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["Python", "C", "C++", "Java", "H5", "HarmonyOS"])
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        bar.addWidget(self.lang_combo)

        # 导出菜单
        self.btn_export = self._nav_btn("导出", lambda: None)
        em = QMenu(self)
        em.addAction("导出源码…", self._export_source)
        em.addAction("打包为 exe…", self._export_exe)
        em.addAction("打包为 dll…", self._export_dll)
        em.addAction("打包为 APK…", self._export_apk)
        em.addAction("生成鸿蒙项目…", self._export_harmony_project)
        em.addAction("构建鸿蒙 .hap…", self._build_harmony_hap)
        self.btn_export.setMenu(em)
        bar.addWidget(self.btn_export)

        bar.addWidget(self._nav_btn("模型管理", self._open_model_dialog))
        bar.addWidget(self._nav_btn("Git", self._toggle_git_panel, checkable=True))

        bar.addStretch(1)

        self.btn_run = QPushButton("运行 ▶")
        self.btn_run.setProperty("primary", True)
        self.btn_run.clicked.connect(self._run)
        bar.addWidget(self.btn_run)

        bar.addWidget(self._nav_btn("设置", self._open_settings))
        return bar

    # ================================================================ Git 面板
    def _toggle_git_panel(self, checked):
        """切换 Git dock 显示"""
        self.git_dock.setVisible(checked)
        if checked:
            # 尝试从当前编辑器文件推断项目根
            page = self.stack.currentWidget()
            if hasattr(page, "current_file") and page.current_file:
                root = Path(page.current_file).parent
                # 向上找 .git
                while root != root.parent:
                    if (root / ".git").exists():
                        self.git_panel.set_root(root)
                        break
                    root = root.parent
            else:
                self.git_panel.set_root(None)

    # ================================================================ 模式切换
    def _toggle_mode(self):
        """AI 模式 <-> 传统模式：粒子消散旧页 → 切换 → 粒子拼接新页。"""
        if self._animating:
            return
        # 防呆：页面未初始化时不切换
        if not hasattr(self, 'ai_page') or not hasattr(self, 'trad_page'):
            return
        going_to_trad = self.stack.currentWidget() is self.ai_page
        old_page, new_page = ((self.ai_page, self.trad_page) if going_to_trad
                              else (self.trad_page, self.ai_page))
        new_page.set_code(old_page.code())

        self._animating = True
        self.btn_mode.setEnabled(False)

        from PyQt6.QtWidgets import QApplication

        # 1) 快照旧页 → 粒子向外消散
        old_pix = old_page.grab()
        old_page.hide()              # 隐藏旧页，粒子飞散后露出光场背景

        def _after_dissolve():
            old_page.show()          # 恢复旧页可见性
            self.stack.setCurrentWidget(new_page)
            if going_to_trad:
                self.btn_mode.setText("进入AI模式")
                self.terminal_dock.show()
            else:
                self.btn_mode.setText("退出AI模式")
                self.terminal_dock.hide()
            QApplication.processEvents()
            new_pix = new_page.grab()
            # 2) 新页粒子从四周汇聚拼接
            self._transition.assemble(new_pix, self._anim_done)

        self._transition.dissolve(old_pix, _after_dissolve)

    def _anim_done(self):
        """转场结束：清理并恢复按钮。"""
        self._animating = False
        self.btn_mode.setEnabled(True)

    # ================================================================ 文件
    def _file_new(self):
        self.project = Project(language=self._current_lang())
        self.ai_page.set_description("")
        self.ai_page.set_code("")
        self.trad_page.set_code("")

    def open_project(self, path: str) -> bool:
        """打开指定文件并回填界面（菜单与命令行共用）。
        .incode/.ccproj 走项目格式；.py/.c/.cpp/.java/.html 直接当源码载入；.exe 走 PyInstaller 解包。"""
        ext = Path(path).suffix.lower()
        # exe 走解包路径（跳过翻译、跳过源码载入）
        if ext == ".exe":
            return self._open_exe(path)
        try:
            if ext in SOURCE_EXTS:
                project = Project.load_source(path)
            else:
                project = Project.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "打开失败", str(e))
            return False
        self.project = project
        self.ai_page.set_description(project.description)
        self.ai_page.set_code(project.generated_code)
        self.trad_page.set_code(project.generated_code)
        self._sync_language(project.language)
        # 只有代码、没有自然语言描述时，AI 模式是空白页，切到传统模式才能看到内容
        if not project.description.strip() and project.generated_code.strip() \
                and self.stack.currentWidget() is self.ai_page:
            self.stack.setCurrentWidget(self.trad_page)
            self.btn_mode.setText("进入AI模式")
            self.terminal_dock.show()
        self._update_title()
        # 「代码导入自动翻译」开关开启 + 是源码文件 + 还没有自然语言描述 → 后台调 AI 生成描述
        if (self.settings.get("code_import_translate", False)
                and ext in SOURCE_EXTS
                and not project.description.strip()
                and project.generated_code.strip()):
            self._translate_code_to_description(project.generated_code)
        return True

    def _open_exe(self, path: str) -> bool:
        """解包可执行程序 / Electron 应用到工作目录（支持多种打包格式）。"""
        from core.exe_extractor import extract_any, find_python_main
        exe_path = Path(path)
        # 解包到 ~/.incode_pro/extracted/<exe 名>/
        out_dir = Path.home() / ".incode_pro" / "extracted" / exe_path.stem
        self.terminal_dock.show()
        self.terminal.append(f"[解包] {exe_path.name} → {out_dir}")

        res = extract_any(exe_path, out_dir,
                          progress_cb=lambda s: self.terminal.append(f"[解包] {s}"))
        for line in res.logs:
            self.terminal.append(f"[解包] {line}")
        for w in res.warnings:
            self.terminal.append(f"[解包][警告] {w}")

        if not res.ok:
            msg = f"识别为：{res.packer}\n\n{res.error or '解包失败'}"
            if res.packer in ("Nuitka", "PyOxidizer", "PE", "未知"):
                msg += ("\n\n可选做法：\n"
                        "· 用同目录下的 .pyc / library.zip 做反编译\n"
                        "· 用 strings 提取字符串常量\n"
                        "· 用 Ghidra / IDA 逆向机器码")
            QMessageBox.warning(self, "解包未成功", msg)
            return False

        # 找用户入口 .pyc（PyInstaller）
        if res.packer == "PyInstaller":
            main_pyc = find_python_main(res.files)
            if main_pyc:
                self.terminal.append(f"[解包] 疑似入口：{main_pyc.name}")

        # 清空代码区（让用户从文件树点开看）
        self.project = Project(language="python", description="", generated_code="")
        self.ai_page.set_description("")
        self.ai_page.set_code("")
        self.trad_page.set_code("")
        try:
            self.trad_page.file_tree.set_root(out_dir)
        except Exception:
            pass
        self.stack.setCurrentWidget(self.trad_page)
        self.btn_mode.setText("进入AI模式")
        self._update_title()
        self.terminal.append(
            f"[解包] 完成：{res.packer}，共 {len(res.files) if res.files else '若干'} 个文件。"
            " 单击文件树里的文件即可打开/反编译。")
        if res.packer == "PyInstaller":
            self.terminal.append(
                "[解包] 提示：右键目录选「反编译此目录」可一次性还原全部 .pyc（含 PYZ 内模块）")
        return True

    # ================================================================ 反编译
    def _open_pycdc_dir(self):
        """pycdc 管理：未安装时可一键下载，已安装时可查看目录。"""
        from core.decompiler import pycdc_available, pycdc_dir
        d = pycdc_dir()
        if pycdc_available():
            QMessageBox.information(
                self, "pycdc 反编译器",
                f"已启用 pycdc。\n\n目录：{d}\n\n"
                "之后的 .pyc 反编译会自动使用 pycdc，输出接近原始的 Python 源码。")
            try:
                os.startfile(str(d))
            except Exception:
                pass
            return

        ret = QMessageBox.question(
            self, "pycdc 反编译器",
            "当前未检测到 pycdc。\n\n"
            "pycdc（Decompyle++）能把 .pyc 还原成接近原始的 Python 源码，"
            "比内置字节码还原更易读。\n\n"
            "是否现在自动下载安装？（约 3.6 MB，来自开源项目 "
            f"{'extremecoders-re/decompyle-builds'}）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            try:
                os.startfile(str(d))
            except Exception:
                pass
            return

        self.terminal_dock.show()
        self.terminal.append("[pycdc] 开始下载…")
        self._pycdc_worker = PycdcDownloadWorker(self)
        self._pycdc_worker.progress.connect(self._on_pycdc_progress)
        self._pycdc_worker.done.connect(self._on_pycdc_done)
        self._pycdc_worker.failed.connect(self._on_pycdc_failed)
        self._pycdc_worker.start()

    def _on_pycdc_progress(self, done: int, total: int, msg: str):
        if msg:
            self.terminal.append(f"[pycdc] {msg}")
        elif total > 0:
            pct = done * 100 // total
            if pct % 20 == 0:
                self.terminal.append(f"[pycdc] 下载中 {pct}%")

    def _on_pycdc_done(self, path: str):
        self.terminal.append(f"[pycdc] 安装完成：{path}")
        QMessageBox.information(
            self, "安装成功",
            "pycdc 已安装并启用。\n\n现在反编译 .pyc 会输出接近原始的 Python 源码。")

    def _on_pycdc_failed(self, err: str):
        self.terminal.append(f"[pycdc] 安装失败：{err}")
        QMessageBox.warning(self, "安装失败", err)

    def _unpack_pick(self):
        """选择 exe / asar 进行解包。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择要解包的文件", "",
            "可执行/归档 (*.exe *.asar);;所有文件 (*.*)")
        if path:
            self._open_exe(path)

    def _decompile_file_pick(self):
        """从对话框选一个 .pyc 反编译。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择要反编译的文件", "",
            "Python 字节码 (*.pyc);;所有文件 (*.*)")
        if path:
            self._decompile_file(path)

    def _decompile_dir_pick(self):
        """自动识别可反编译目录，让用户直接选，不用手动翻文件夹。"""
        from core.decompiler import list_extract_dirs, count_targets

        candidates: list[tuple[str, str]] = []
        seen: set[str] = set()

        # 1) 本软件解包过的程序
        for d in list_extract_dirs():
            n = count_targets(d)
            candidates.append((f"已解包程序（{n} 个目标）", str(d)))
            seen.add(str(d).lower())

        # 2) 当前文件树根目录
        root = getattr(self.trad_page.file_tree, "_root", None)
        if root and str(root).lower() not in seen:
            n = count_targets(root)
            if n:
                candidates.append((f"当前文件树（{n} 个目标）", str(root)))
                seen.add(str(root).lower())

        # 3) 上次使用的目录
        last = self.settings.get("last_decompile_dir", "")
        if last and Path(last).is_dir() and last.lower() not in seen:
            n = count_targets(last)
            candidates.append((f"上次使用（{n} 个目标）", last))
            seen.add(last.lower())

        if not candidates:
            # 没有任何候选就直接让用户选目录（自动定位逻辑会兜底）
            d = QFileDialog.getExistingDirectory(
                self, "选择目录（安装根目录也可以，会自动进入 _internal 等子目录）")
            if d:
                self._decompile_dir(d)
            return

        dlg = DecompileTargetDialog(candidates, self)
        if dlg.exec() and dlg.selected_path():
            self._decompile_dir(dlg.selected_path())

    def _decompile_file(self, pyc_path: str):
        """反编译单个 .pyc 并在编辑器中打开结果。"""
        from core.decompiler import decompile_pyc
        p = Path(pyc_path)
        self.terminal_dock.show()
        self.terminal.append(f"[反编译] {p.name} …")
        res = decompile_pyc(p)
        self.trad_page.open_text_tab(res.text, p.stem + ".py(反编译)", "python")
        self.terminal.append(f"[反编译] 完成（方式：{res.method}"
                             f"{'，Python ' + res.py_version if res.py_version else ''}）")
        if not res.ok:
            self.terminal.append(f"[反编译] 未能还原源码：{res.note}")

    def _decompile_dir(self, dir_path: str):
        """批量反编译整个目录（自动定位 + 解 PYZ + 全部 .pyc），输出到 _decompiled/。"""
        from core.decompiler import decompile_dir, find_compile_root
        d = Path(dir_path)
        self.settings.set("last_decompile_dir", str(d))
        self.terminal_dock.show()
        self.terminal.append(f"[反编译] 目录：{d}")

        root, n = find_compile_root(d)
        if n and root != d:
            self.terminal.append(f"[反编译] 自动定位到：{root}（{n} 个可反编译目标）")

        try:
            ok_cnt, fail_cnt, logs = decompile_dir(d)
        except Exception as e:
            QMessageBox.critical(self, "反编译失败", str(e))
            return
        for line in logs:
            self.terminal.append(line)
        out = root / "_decompiled"
        # 把结果目录挂到文件树，用户可以直接点开看
        try:
            self.trad_page.file_tree.set_root(out)
        except Exception:
            pass
        if ok_cnt == 0 and fail_cnt == 0:
            QMessageBox.warning(
                self, "没有可反编译的文件",
                f"{d}\n\n该目录下没有 .pyc / .pyz。\n"
                "如果这是安装目录，请确认程序是 Python 打包的（PyInstaller / cx_Freeze 等）。")
            return
        QMessageBox.information(
            self, "反编译完成",
            f"成功 {ok_cnt} 个，失败 {fail_cnt} 个。\n\n"
            f"输出目录：{out}\n"
            f"文件树已切换到该目录，点击 .py 即可查看还原的源码。")

    def _on_tree_file_opened(self, path: str):
        """文件树打开文件的旁路处理：只做状态栏提示，打开动作已由页面完成。"""
        try:
            self.status_label.setText(f"已打开：{Path(path).name}")
        except Exception:
            pass

    def _translate_code_to_description(self, code: str, filename: str = ""):
        """后台调用 AI，把代码翻译成结构化中文功能说明，回填到 AI 模式。"""
        from core.ai_client import ChatWorker
        prompt = (
            "请仔细阅读下面的代码，写一份**详细、具体、结构化**的中文功能说明，"
            "让没看过代码的人能完整理解这个程序。\n\n"
            "必须包含（按此顺序，每点 1-3 句话）：\n"
            "1. **程序是做什么的**：一句话概括。\n"
            "2. **界面长什么样**：窗口大小、标题、有哪些按钮/输入框/显示区。\n"
            "3. **启动时做了什么**：初始化了哪些数据、加载了哪些资源。\n"
            "4. **核心交互流程**：用户能做哪些操作，点了之后会发生什么。\n"
            "5. **用到的重要技术点**：哪些库、哪些数据结构、哪些算法（代码里真出现的）。\n"
            "6. **边界和限制**：能做什么 / 不能做什么。\n\n"
            "严格要求：\n"
            "- 只描述代码里真实出现的内容，不要脑补、不要推测代码里没有的功能。\n"
            "- 不要输出代码、不要解释语法。\n"
            "- 总长度 150-400 字，不要太短也不要太长。\n\n"
            f"代码：\n{code[:12000]}"
        )
        # 显示终端并打提示，让用户知道后台在翻译
        self.terminal_dock.show()
        name = filename or (self.project.path.name if self.project.path else "代码")
        self.terminal.append(f"[代码导入翻译] 正在用 AI 翻译 {name}，请稍候…")
        self._translate_worker = ChatWorker(self.settings, prompt)
        self._translate_worker.done.connect(self._on_translate_done)
        self._translate_worker.error.connect(self._on_translate_error)
        self._translate_worker.start()

    def _on_translate_done(self, desc: str):
        """AI 翻译完成：回填到 AI 模式描述框。"""
        desc = desc.strip()
        if not desc:
            self.terminal.append("[代码导入翻译] AI 未返回内容")
            return
        existing = self.ai_page.description()
        new_text = f"{existing}\n\n{desc}".strip() if existing else desc
        self.ai_page.set_description(new_text)
        self.project.description = new_text
        self.terminal.append(f"[代码导入翻译] 完成（{len(desc)} 字），已填入 AI 模式描述框")

    def _on_translate_error(self, err: str):
        """翻译失败：在终端打一行。"""
        try:
            self.terminal.append(f"[代码导入翻译] 失败：{err}")
        except Exception:
            pass

    def _update_title(self):
        """标题栏显示当前项目文件名，便于确认文件已载入。"""
        name = self.project.path.name if self.project.path else ""
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} - {name}" if name
                            else f"{APP_NAME} v{APP_VERSION}")

    def _file_open(self):
        src_filter = " ".join(f"*{e}" for e in sorted(SOURCE_EXTS))
        path, _ = QFileDialog.getOpenFileName(
            self, "打开", "",
            f"IN-code 项目 (*{PROJECT_EXT} *.ccproj);;"
            f"源码文件 ({src_filter});;所有文件 (*.*)")
        if not path:
            return
        self.open_project(path)

    def _file_save(self, save_as=False):
        self._collect_project()
        if save_as or self.project.path is None:
            path, _ = QFileDialog.getSaveFileName(
                self, "保存项目", f"untitled{PROJECT_EXT}",
                f"IN-code 项目 (*{PROJECT_EXT});;所有文件 (*.*)")
            if not path:
                return
            self.project.path = Path(path)
        try:
            self.project.save()
        except PermissionError:
            QMessageBox.critical(self, "保存失败", "没有写入权限，请更换保存位置")
        except OSError as e:
            QMessageBox.critical(self, "保存失败", str(e))
        self._update_title()

    def _collect_project(self):
        """把界面内容收集进项目对象。"""
        self.project.language = self._current_lang()
        self.project.description = self.ai_page.description()
        code = (self.trad_page.code() if self.stack.currentWidget() is self.trad_page
                else self.ai_page.code())
        self.project.generated_code = code

    # ================================================================ 语言
    def _current_lang(self) -> str:
        return ["python", "c", "cpp", "java", "h5", "harmony"][self.lang_combo.currentIndex()]

    def _on_lang_changed(self, idx):
        lang = ["python", "c", "cpp", "java", "h5", "harmony"][idx]
        self._sync_language(lang)
        if lang == "java":
            self._maybe_setup_java()

    def _maybe_setup_java(self):
        """切到 Java 语言时，若环境缺失则自动下载安装 JDK。"""
        from core.java_setup import is_java_ready, ensure_java_async
        if is_java_ready():
            return
        self.terminal_dock.show()
        self.terminal.append_line("[Java] 检测到未安装 JDK，自动安装中（约 190MB）…")

        def _on_log(msg: str):
            from PyQt6.QtCore import QMetaObject, Qt
            # 终端是主线程对象，直接 append 即可（QPlainTextEdit 线程安全有限，
            # 但我们只 append_line 单行文本，实测稳定）
            try:
                self.terminal.append_line("[Java] " + msg)
            except Exception:
                pass

        def _on_done(ok: bool):
            from PyQt6.QtCore import QTimer
            def _show():
                if ok:
                    self.terminal.append_line("[Java] ✅ 环境就绪，可以运行 Java 代码了。")
                else:
                    self.terminal.append_line("[Java] ❌ 自动安装失败，请手动安装 JDK 17+。")
            QTimer.singleShot(0, _show)

        ensure_java_async(on_log=_on_log, on_done=_on_done)

    def _sync_language(self, lang: str):
        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentIndex(["python", "c", "cpp", "java", "h5"].index(lang))
        self.lang_combo.blockSignals(False)
        self.ai_page.set_language(lang)
        self.trad_page.set_language(lang)
        self.settings.set("language", lang)
        self.project.language = lang

    # ================================================================ 终端
    def _toggle_terminal(self):
        self.terminal_dock.setVisible(not self.terminal_dock.isVisible())

    # ================================================================ 库安装
    def _install_library(self):
        name, ok = QInputDialog.getText(self, "库安装", "输入要安装的第三方库名：")
        if not ok or not name.strip():
            return
        pkg = name.strip()
        dlg = LibraryInstallDialog(self)
        dlg.set_package(pkg)
        dlg.show()   # 非模态显示，后台安装
        self._lib_worker = LibraryInstallWorker([pkg], self)
        self._lib_worker.progress.connect(dlg.set_package)
        self._lib_worker.one_done.connect(
            lambda p, ok: (dlg.close(),
                           self.terminal.append_line(
                               f"[库安装] {p} {'成功' if ok else '失败'}"),
                           None if ok else QMessageBox.critical(
                               self, "库安装失败",
                               f"库 {p} 下载/安装失败，请检查网络或库名")))
        self._lib_worker.finished_all.connect(lambda _: dlg.close())
        self._lib_worker.start()

    # ================================================================ 设置入口
    def _open_settings(self):
        SettingsDialog(self.settings, self,
                       on_theme_change=self._apply_accent_color).exec()

    def _open_ai_settings(self):
        SettingsDialog(self.settings, self, initial="API接口管理",
                       on_theme_change=self._apply_accent_color).exec()

    def _open_model_dialog(self):
        ModelDialog(self.settings, self).exec()

    # ================================================================ 导出
    def _export_source(self):
        self._collect_project()
        lang = self.project.language
        path, _ = QFileDialog.getSaveFileName(
            self, "导出源码", f"main{LANG_EXT[lang]}",
            f"{LANG_NAMES[lang]} 源码 (*{LANG_EXT[lang]})")
        if not path:
            return
        try:
            export_source(self.project.generated_code, lang, path)
            self.terminal.append_line(f"[导出] 源码已导出到 {path}")
        except PermissionError:
            QMessageBox.critical(self, "导出失败", "没有写入权限，请更换导出位置")
        except OSError as e:
            QMessageBox.critical(self, "导出失败", str(e))

    def _export_exe(self):
        self._collect_project()
        if self.project.language != "python":
            QMessageBox.information(self, "提示", "只有 Python 项目支持打包为 exe")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择 exe 输出目录")
        if not out_dir:
            return
        self.terminal.append_line("[导出] 正在打包 exe（首次需安装 PyInstaller，请稍候）…")
        # 简单起见在后台线程打包
        from PyQt6.QtCore import QThread, pyqtSignal

        class _ExeWorker(QThread):
            done = pyqtSignal(str)
            error = pyqtSignal(str)

            def __init__(self, code, out):
                super().__init__()
                self.code, self.out = code, out

            def run(self):
                try:
                    exe = export_exe(self.code, self.out)
                    self.done.emit(str(exe))
                except Exception as e:
                    self.error.emit(str(e))

        self._exe_worker = _ExeWorker(self.project.generated_code, out_dir)
        self._exe_worker.done.connect(
            lambda p: self.terminal.append_line(f"[导出] exe 已生成：{p}"))
        self._exe_worker.error.connect(
            lambda m: QMessageBox.critical(self, "打包失败", m))
        self._exe_worker.start()

    def _export_dll(self):
        """把 C/C++ 代码打包成 Windows dll（gcc -shared）。"""
        lang = self._current_lang()
        if lang not in ("c", "cpp"):
            QMessageBox.information(self, "不支持", "打包为 dll 仅支持 C / C++ 代码")
            return
        code = self.trad_page.code()
        if not code.strip():
            QMessageBox.information(self, "没有代码", "当前没有可打包的 C/C++ 代码")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择 dll 输出目录")
        if not out_dir:
            return
        self.terminal.append_line("[导出] 正在编译 dll（gcc -shared）…")
        from PyQt6.QtCore import QThread, pyqtSignal

        class _DllWorker(QThread):
            done = pyqtSignal(str)
            error = pyqtSignal(str)

            def __init__(self, code, lang, out):
                super().__init__()
                self.code, self.lang, self.out = code, lang, out

            def run(self):
                try:
                    from core.compiler import build_dll
                    dll = build_dll(self.code, self.lang, "main")
                    import shutil, os
                    target = os.path.join(self.out, "main.dll")
                    shutil.copy2(dll, target)
                    self.done.emit(target)
                except Exception as e:
                    self.error.emit(str(e))

        self._dll_worker = _DllWorker(code, lang, out_dir)
        self._dll_worker.done.connect(
            lambda p: self.terminal.append_line(f"[导出] dll 已生成：{p}"))
        self._dll_worker.error.connect(
            lambda m: QMessageBox.critical(self, "打包失败", m))
        self._dll_worker.start()

    def _export_apk(self):
        """导出 Android APK（WSL2 + buildozer）；首次使用会引导安装 WSL2。"""
        self._collect_project()
        if self.project.language != "python":
            QMessageBox.information(self, "提示", "只有 Python 项目支持打包为 APK")
            return
        code = self.project.generated_code
        if not code.strip():
            QMessageBox.information(self, "提示", "当前没有可导出的代码")
            return

        # 前置条件：WSL2（Windows 没有 Android 构建工具链）
        if not wsl_installed():
            ret = QMessageBox.question(
                self, "需要安装 WSL2",
                "打包 APK 需要 WSL2（Windows 的 Linux 子系统）。\n\n"
                "安装将下载约 1~2 GB 的 Linux 发行版，可能需要重启电脑。\n"
                "确认后会弹出管理员权限请求。\n\n现在开始安装吗？")
            if ret != QMessageBox.StandardButton.Yes:
                return
            self.terminal_dock.show()
            self.terminal.append_line("[APK] 正在启动 WSL2 安装…")
            ok, msg = install_wsl()
            self.terminal.append_line(f"[APK] {msg}")
            if ok:
                QMessageBox.information(
                    self, "WSL2 安装已启动",
                    "WSL2 安装已开始，可能需要重启电脑。\n"
                    "重启并完成初始化后，回到此菜单再次点击「打包为 APK…」即可继续。")
            else:
                QMessageBox.critical(self, "WSL2 安装失败", msg)
            return

        # Android 界面必须用 Kivy，PyQt6 桌面代码打包后无法显示界面
        if "kivy" not in code.lower():
            ret = QMessageBox.question(
                self, "Android 界面提示",
                "Android 应用界面需要用 Kivy 编写，当前代码中未检测到 Kivy。\n"
                "打包出的 APK 可能无法显示界面或启动后闪退。\n\n仍要继续打包吗？")
            if ret != QMessageBox.StandardButton.Yes:
                return

        out_dir = QFileDialog.getExistingDirectory(self, "选择 APK 输出目录")
        if not out_dir:
            return

        self.terminal_dock.show()
        self.terminal.append_line("[APK] 开始构建（首次需下载 Android SDK，耗时较长）…")
        self._apk_worker = ApkBuildWorker(code, out_dir, "incodeapp", self)
        self._apk_worker.log.connect(self.terminal.append_line)
        self._apk_worker.stage.connect(lambda s: self.terminal.append_line(f"[APK] {s}"))
        self._apk_worker.done.connect(
            lambda p: QMessageBox.information(self, "打包成功", f"APK 已生成：\n{p}"))
        self._apk_worker.error.connect(
            lambda m: QMessageBox.critical(self, "APK 打包失败", m))
        self._apk_worker.start()

    # ================================================================ 鸿蒙导出
    def _get_current_harmony_code(self) -> str:
        """从当前页面取 ArkTS 代码（要求语言为 harmony）。"""
        self._collect_project()
        if self.project.language != "harmony":
            QMessageBox.information(self, "提示",
                                    "请先把编程语言切换为 HarmonyOS，让 AI 生成 ArkTS 代码")
            return ""
        code = self.project.generated_code
        if not code.strip():
            QMessageBox.information(self, "提示", "当前没有可导出的 ArkTS 代码")
            return ""
        return code

    def _export_harmony_project(self):
        """生成鸿蒙 stage 模型项目骨架（不构建 .hap）。"""
        code = self._get_current_harmony_code()
        if not code:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择鸿蒙项目输出目录")
        if not out_dir:
            return
        proj = generate_stage_project(Path(out_dir), code, app_name="IN-code 鸿蒙应用")
        QMessageBox.information(
            self, "鸿蒙项目已生成",
            f"项目骨架已生成到：\n{proj}\n\n"
            f"下一步：用 DevEco Studio 打开该目录，或继续点「构建鸿蒙 .hap…」")

    def _build_harmony_hap(self):
        """检测环境 → 生成项目 → hvigorw assembleHap。"""
        code = self._get_current_harmony_code()
        if not code:
            return

        ready, notes, deveco_path = detect_harmony_env()
        if not ready:
            QMessageBox.warning(
                self, "鸿蒙开发环境未就绪",
                f"当前环境检测结果：\n{notes}\n\n"
                f"请先安装 DevEco Studio（含 HarmonyOS SDK），"
                f"然后重新执行此操作。")
            return

        out_dir = QFileDialog.getExistingDirectory(self, "选择鸿蒙项目输出目录")
        if not out_dir:
            return
        proj = generate_stage_project(Path(out_dir), code, app_name="IN-code 鸿蒙应用")

        self.terminal_dock.show()
        self.terminal.append_line(f"[鸿蒙] 环境就绪：\n{notes}")
        self.terminal.append_line(f"[鸿蒙] 项目目录：{proj}")
        self.terminal.append_line("[鸿蒙] 开始构建 .hap（hvigorw assembleHap）…")

        self._harmony_worker = HarmonyBuildWorker(proj, deveco_path, self)
        self._harmony_worker.progress.connect(
            lambda s: self.terminal.append_line(f"[鸿蒙] {s}"))
        self._harmony_worker.log.connect(self.terminal.append_line)
        self._harmony_worker.finished_ok.connect(
            lambda p: QMessageBox.information(self, "构建成功", f".hap 已生成：\n{p}"))
        self._harmony_worker.failed.connect(
            lambda m: QMessageBox.critical(self, "构建失败", m))
        self._harmony_worker.start()

    # ================================================================ 运行（编译流程）
    def _run(self):
        """
        AI 模式：已有代码且描述未变 → 直接运行；否则 → AI 翻译 → 写入 → 运行。
        传统模式：直接编译/运行编辑器中的代码。
        """
        if self.stack.currentWidget() is self.ai_page:
            desc = self.ai_page.description()
            if not desc:
                QMessageBox.information(self, "提示", "请先在分区1书写自然语言流程描述")
                return
            # 已有生成代码且描述没变 → 直接运行，不重新生成
            existing_code = self.ai_page.code()
            if existing_code.strip() and desc == getattr(self, "_last_gen_desc", None):
                self.terminal_dock.show()
                self.terminal.append_line("—— 使用已生成的代码运行 ——")
                self._start_run(existing_code)
                return
            # 首次生成或描述已修改 → 重新调 AI
            self._last_gen_desc = desc
            self._compile_dlg = CompileDialog(self)
            self._compile_dlg.set_stage("开始理解并编写、编译（AI解析中…）")
            self._compile_dlg.show()
            self._ai_worker = AIWorker(self.settings, desc, self._current_lang(), self,
                                       extra_hint=self._ai_hint)
            self._ai_hint = ""
            self._ai_worker.finished_ok.connect(self._on_ai_done)
            self._ai_worker.start()
        else:
            code = self.trad_page.code()
            if not code.strip():
                QMessageBox.information(self, "提示", "编辑器中没有代码")
                return
            self._start_run(code)

    def _on_ai_done(self, result):
        self._compile_dlg.close()
        if result.error:
            QMessageBox.critical(self, "调用失败", result.error)
            return
        if result.retry_hint:
            # 模型只给了库标记没给代码（常见幻觉）：不安装，带提示重新翻译
            if self._lib_retry >= 3:
                self._lib_retry = 0
                QMessageBox.warning(
                    self, "AI 未给出代码",
                    "AI 只请求安装库、没有输出代码，已停止自动重试。\n"
                    "请重新描述要实现的功能，或改用云端模型。")
                return
            self._lib_retry += 1
            self._ai_hint = result.retry_hint
            self.terminal_dock.show()
            self.terminal.append_line("[AI] 未输出代码，带提示重新翻译…")
            self._run()
            return
        if result.packages:
            # AI 通过 {UNX}…{UNY} 请求安装第三方库：装完直接运行已生成的代码
            self._auto_install_and_retry(result.packages, result.code)
            return
        if not result.ok:
            # 理解故障模板页面（{INX}…{INY} 协议）
            UnderstandFailureDialog(result.fail_reason, self).exec()
            return
        self._lib_retry = 0
        self._apply_and_run(result.code)

    def _apply_and_run(self, code: str):
        """把代码写入 AI 分区2 + 同步传统编辑器，然后编译运行。"""
        self.ai_page.set_code(code)
        self.trad_page.set_code(code)
        self.project.generated_code = code
        self._start_run(code)

    def _auto_install_and_retry(self, packages: list[str], code: str = ""):
        """AI 请求安装第三方库：装完优先直接运行已有代码，否则重新翻译（最多 3 轮）。"""
        if self._lib_retry >= 3:
            self._lib_retry = 0
            QMessageBox.warning(self, "库安装",
                                "AI 连续多次要求安装库，已停止自动重试，请检查描述后手动安装。")
            return
        self._lib_retry += 1

        names = "、".join(packages)
        self.terminal_dock.show()
        self.terminal.append_line(f"[库安装] AI 请求安装：{names}")
        dlg = LibraryInstallDialog(self)
        dlg.set_package(names)
        dlg.show()

        def _finished(all_ok: bool):
            dlg.close()
            if not all_ok:
                self._lib_retry = 0
                QMessageBox.critical(self, "库安装失败",
                                     f"部分库安装失败（{names}），请检查网络或库名后重试")
                return
            if code:
                # 本次已经拿到可用代码：装完库直接运行，不再重新翻译
                self._lib_retry = 0
                self.terminal.append_line("[库安装] 安装完成，直接运行本次生成的代码")
                self._apply_and_run(code)
                return
            self.terminal.append_line("[库安装] 安装完成，正在重新翻译…")
            self._ai_hint = (f"注意：以下库已经安装完成，可以直接 import 使用：{names}。"
                             "不要再为它们输出库安装标记，请直接输出完整可运行的代码。")
            self._run()

        self._lib_worker = LibraryInstallWorker(packages, self)
        self._lib_worker.progress.connect(dlg.set_package)
        self._lib_worker.finished_all.connect(_finished)
        self._lib_worker.start()

    def _start_run(self, code: str):
        # 运行前剥离误粘贴的 markdown 围栏（```python 等），避免 SyntaxError
        from core.ai_client import strip_code_fence
        code = strip_code_fence(code)
        if code != getattr(self, "_last_run_code", None):
            # 剥掉了围栏：同步回编辑器，保持显示与运行一致
            self.trad_page.set_code(code)
        # H5 运行目录：用户打开的 .html 所在目录（让相对资源路径生效），文件名固定 _incode_preview.html
        h5_dir = None
        if self._current_lang() == "h5" and self.project.path:
            if self.project.path.suffix.lower() == ".html":
                h5_dir = str(self.project.path.parent)
        # 运行后自动弹出终端显示输出（两种模式都弹出）
        self.terminal_dock.show()
        self.terminal.append_line("—— 开始运行 ——")
        self._last_run_code = code          # 供诊断参考
        self._run_worker = RunWorker(code, self._current_lang(), self, src_dir=h5_dir)
        self._run_worker.output.connect(self.terminal.append)
        self._run_worker.line_changed.connect(self._on_line_changed)
        self._run_worker.done.connect(self._on_run_done)
        self._run_worker.failed.connect(self._on_run_failed)
        self._run_worker.start()

    def _on_run_done(self, exit_code: int):
        """运行结束：打印退出码。失败时只提示，不自动重新生成。"""
        self.terminal.append_line(f"—— 运行结束（退出码 {exit_code}）——")
        if exit_code == 0:
            return
        # 失败只提示，不自动调 AI 重新生成（用户可手动在 AI 栏提问）
        self.terminal.append_line(
            f"[运行失败] 退出码 {exit_code}。如需 AI 修复，请在右侧 AI 栏描述问题。")

    def _diagnose_run_error(self):
        """把代码 + 终端输出交给 AI，请它判断是缺库（装库后重跑）还是代码错误（修代码后重跑）。
        缺库类报错（ModuleNotFoundError / ImportError / No module named）先本地直接匹配装库，
        不依赖 AI——这类错误是确定性的，问 AI 反而慢且可能失败。"""
        code = getattr(self, "_last_run_code", "")
        if not code.strip():
            return
        term = self.terminal.text()

        # 1) 本地直接识别缺库错误（优先，不走 AI）
        pkg = self._detect_missing_package(term, code)
        if pkg:
            self.terminal.append_line(f"[诊断] 检测到缺少库：{pkg}，自动安装…")
            self._auto_install_and_retry([pkg], code)
            return

        # 2) 其他错误（语法/逻辑/缩进/类型）才请 AI 分析
        term_tail = term[-3000:]
        hint = (
            "这是一段已运行过的代码，运行失败（退出码非 0）。"
            "请根据【终端输出】判断问题原因并处理：\n"
            "1) 如果是缺少第三方模块（ModuleNotFoundError / ImportError），"
            "按 {UNX}text：（pip 包名）{UNY} 协议请求安装，安装后会自动重跑；\n"
            "2) 如果是代码本身错误（语法、逻辑、缩进等），直接输出修正后的完整可运行代码；\n"
            "3) 不要重复输出已修复正常的部分，直接给最终版。"
        )
        self.terminal.append_line("[诊断] 正在请 AI 分析报错…")
        self._diag_worker = AIWorker(
            self.settings,
            f"【代码】\n{code}\n\n【终端输出】\n{term_tail}",
            self._current_lang(), self, extra_hint=hint)
        self._diag_worker.finished_ok.connect(self._on_diag_done)
        self._diag_worker.start()

    @staticmethod
    def _detect_missing_package(terminal_text: str, code: str) -> str | None:
        """从终端报错文本里直接识别缺失的第三方库，返回 pip 包名（无法识别返回 None）。
        匹配的典型行：
          ModuleNotFoundError: No module named 'pygame'
          ImportError: No module named 'cv2'
          ImportError: DLL load failed while importing _ssl
        只有当代码里真的 import 了这个模块时才认定为缺库（避免误判）。
        """
        import re as _re
        from core.ai_client import MODULE_TO_PIP, _code_imports

        m = _re.search(
            r"(?:ModuleNotFoundError|ImportError)[^\n]*?No module named ['\"]([A-Za-z_][\w.]*)['\"]",
            terminal_text)
        if not m:
            return None
        mod = m.group(1).split(".")[0].lower()
        imports = _code_imports(code)
        if mod not in imports:
            return None        # 报错提到的模块代码里没用到，可能是间接依赖，先不自动装
        return MODULE_TO_PIP.get(mod, mod)   # pygame→pygame, cv2→opencv-python, 等

    def _on_diag_done(self, result):
        if result.error:
            self.terminal.append_line(f"[诊断] AI 调用失败：{result.error}")
            return
        if result.packages:
            # AI 判断为缺库：装库后重跑原代码
            self.terminal.append_line(f"[诊断] 判定缺少库：{'、'.join(result.packages)}，自动安装…")
            self._auto_install_and_retry(result.packages, getattr(self, "_last_run_code", ""))
            return
        if result.code.strip():
            # AI 给出修正后的代码：写回编辑器并重跑
            self.terminal.append_line("[诊断] AI 已修正代码，自动重新运行…")
            self._apply_and_run(result.code)
            return
        self.terminal.append_line("[诊断] AI 未能定位问题，请人工查看终端输出。")

    def _on_run_failed(self, msg):
        self.terminal.append_line(f"[错误] {msg}")
        QMessageBox.critical(self, "运行失败", msg)

    def _on_line_changed(self, line: int):
        """运行时代码行高亮：同步到传统模式编辑器（AI 模式无代码区）。"""
        self.trad_page.highlight_line(line)

    # ================================================================ 传统模式：向AI提问
    def _on_ask_ai(self, question: str, context: str = ""):
        """向 AI 提问：把上下文拼到问题前面，回答流式推到右侧 AI 聊天栏。"""
        full_prompt = question
        if context:
            full_prompt = f"上下文代码：\n```\n{context}\n```\n\n我的问题：{question}"
        self.terminal.append_line(f"[提问] {question[:80]}{'...' if len(question) > 80 else ''}")
        # 立刻开一个流式气泡
        self.trad_page.chat_panel.start_stream_bubble()
        self._chat_worker = ChatWorker(self.settings, full_prompt, self)
        self._chat_worker.stream_delta.connect(
            lambda d: self.trad_page.chat_panel.append_stream_delta(d))
        self._chat_worker.done.connect(
            lambda r: (self.trad_page.chat_panel.end_stream_bubble(),
                       self.terminal.append_line(f"[AI] 完成（{len(r)} 字）\n")))
        self._chat_worker.error.connect(
            lambda e: (self.trad_page.chat_panel.append_stream_delta(f"\n⚠️ 提问失败：{e}"),
                       self.trad_page.chat_panel.end_stream_bubble()))
        self._chat_worker.start()

    def _on_insert_ai_code(self, code: str):
        """用户在 AI 聊天栏点"引用到代码"——剥离 markdown 围栏后插入编辑器。"""
        # 简单剥离 ```lang ... ``` 围栏
        snippet = code.strip()
        if snippet.startswith("```"):
            lines = snippet.split("\n")
            # 去掉首行 ```xxx 和末行 ```
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            snippet = "\n".join(lines)
        self.trad_page.insert_code(snippet)

    # ================================================================ 关闭
    def closeEvent(self, event):
        if self._run_worker:
            self._run_worker.stop()
        self.settings.save()
        super().closeEvent(event)
