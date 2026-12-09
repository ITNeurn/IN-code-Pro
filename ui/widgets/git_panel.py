"""Git 面板：显示变更、写提交信息、提交/推送"""
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QPushButton, QListWidget, QListWidgetItem, QMessageBox,
    QTabWidget,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from core.git_integration import (
    is_git_repo, get_branch, get_remote_url, get_status,
    GitWorker,
)


class GitPanel(QWidget):
    """Git 操作面板（放在右侧 dock 或侧边）"""
    status_changed = pyqtSignal(str)   # 状态栏文本

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root = None
        self._thread = None
        self._worker = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        title = QLabel("Git")
        title.setStyleSheet("font-weight:600; font-size:13px;")
        layout.addWidget(title)

        # 仓库信息
        self.info_label = QLabel("未打开 Git 仓库")
        self.info_label.setStyleSheet("color:#64748b; font-size:12px;")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        # 变更列表
        layout.addWidget(QLabel("变更文件："))
        self.file_list = QListWidget()
        self.file_list.setMaximumHeight(150)
        layout.addWidget(self.file_list)

        # 提交信息
        layout.addWidget(QLabel("提交信息："))
        self.msg_input = QTextEdit()
        self.msg_input.setPlaceholderText("输入提交说明...")
        self.msg_input.setMaximumHeight(60)
        layout.addWidget(self.msg_input)

        # 按钮区
        btn_row = QHBoxLayout()
        self.btn_commit = QPushButton("提交")
        self.btn_push = QPushButton("推送")
        self.btn_commit_push = QPushButton("提交并推送")
        self.btn_refresh = QPushButton("刷新")
        btn_row.addWidget(self.btn_commit)
        btn_row.addWidget(self.btn_push)
        btn_row.addWidget(self.btn_commit_push)
        btn_row.addWidget(self.btn_refresh)
        layout.addLayout(btn_row)

        # 日志
        self.log_label = QLabel("")
        self.log_label.setStyleSheet("color:#10b981; font-size:11px;")
        self.log_label.setWordWrap(True)
        layout.addWidget(self.log_label)

        # 信号
        self.btn_commit.clicked.connect(self._on_commit)
        self.btn_push.clicked.connect(self._on_push)
        self.btn_commit_push.clicked.connect(self._on_commit_push)
        self.btn_refresh.clicked.connect(self.refresh)

    def set_root(self, path):
        self.root = Path(path) if path else None
        self.refresh()

    def refresh(self):
        if not self.root:
            self.info_label.setText("未打开目录")
            self.file_list.clear()
            return
        if not is_git_repo(self.root):
            self.info_label.setText(f"📁 {self.root.name}\n（不是 Git 仓库）")
            self.file_list.clear()
            self.status_changed.emit(f"{self.root.name} (非 Git)")
            return

        branch = get_branch(self.root)
        remote = get_remote_url(self.root)
        files, untracked, ahead, behind = get_status(self.root)

        remote_short = remote.split("@")[-1] if remote else "无"
        self.info_label.setText(
            f"分支: {branch}\n远程: {remote_short}"
            + (f"\n↑{ahead} ↓{behind}" if ahead or behind else "")
        )

        self.file_list.clear()
        for code, fname in files:
            QListWidgetItem(f"  {code}  {fname}", self.file_list)
        for fname in untracked:
            QListWidgetItem(f"  ??  {fname} (新文件)", self.file_list)

        status = f"⎇ {branch}"
        if ahead:
            status += f" ↑{ahead}"
        if behind:
            status += f" ↓{behind}"
        self.status_changed.emit(status)

    def _start_worker(self, setup_fn):
        if self._thread and self._thread.isRunning():
            return
        self._thread = QThread(self)
        self._worker = GitWorker(self.root)
        self._worker.moveToThread(self._thread)
        setup_fn(self._worker)
        self._thread.started.connect(self._worker.run)
        self._worker.log.connect(self.log_label.setText)
        self._worker.finished.connect(self._on_done)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_commit(self):
        msg = self.msg_input.toPlainText().strip()
        if not msg:
            QMessageBox.warning(self, "提示", "请输入提交信息")
            return
        self._start_worker(lambda w: w.do_commit(msg))

    def _on_push(self):
        self._start_worker(lambda w: w.do_push())

    def _on_commit_push(self):
        msg = self.msg_input.toPlainText().strip()
        if not msg:
            QMessageBox.warning(self, "提示", "请输入提交信息")
            return
        self._start_worker(lambda w: w.do_commit_and_push(msg))

    def _on_done(self, ok, out):
        if ok:
            self.log_label.setText("✅ 完成")
            self.msg_input.clear()
        else:
            self.log_label.setText(f"❌ {out[:200]}")
        self.refresh()
