# -*- coding: utf-8 -*-
"""
AI 聊天面板组件
==============
传统模式右侧 AI 助手栏。包含：
  - 对话历史（用户提问 / AI 回答 交替渲染）
  - 输入区（回车发送，Shift+Enter 换行）
  - 回答操作按钮（复制、引用到代码）
  - 折叠 / 展开
  - 支持流式输出（append_delta 增量追加）

信号：
  ask_ai(question: str, context: str)   用户发送提问
  insert_to_editor(code: str)           用户点"引用到代码"
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPlainTextEdit, QPushButton, QTextEdit,
                             QFrame, QSizePolicy, QToolButton, QCheckBox,
                             QScrollArea)
from PyQt6.QtGui import QFont, QKeyEvent, QShortcut, QKeySequence


class _Bubble(QFrame):
    """单条消息气泡：左对齐 AI / 右对齐用户。高度自适应，可滚动查看。"""

    def __init__(self, role: str, text: str, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._is_user = (role == "user")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        tag = QLabel("你" if self._is_user else "AI")
        tag.setStyleSheet("color: #888; font-size: 11px; font-weight: bold;")
        layout.addWidget(tag)

        self._body = QTextEdit()
        self._body.setReadOnly(True)
        self._body.setPlainText(text)
        self._body.setFrameShape(QFrame.Shape.NoFrame)
        self._body.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Expanding)
        self._body.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._body.setStyleSheet(
            "QTextEdit {"
            "  background: rgba(255,255,255,0.06);"
            "  border-radius: 8px;"
            "  padding: 6px;"
            "  color: #e8e8e8;"
            "}"
        )
        layout.addWidget(self._body, 1)

        if not self._is_user:
            ops = QHBoxLayout()
            ops.setContentsMargins(0, 0, 0, 0)
            btn_copy = QPushButton("复制")
            btn_copy.setFlat(True)
            btn_copy.setStyleSheet("QPushButton { color: #74b9ff; font-size: 11px; }")
            btn_copy.clicked.connect(lambda: self._copy(self._body.toPlainText()))
            btn_insert = QPushButton("引用到代码")
            btn_insert.setFlat(True)
            btn_insert.setStyleSheet("QPushButton { color: #55efc4; font-size: 11px; }")
            btn_insert.clicked.connect(lambda: self._insert(self._body.toPlainText()))
            ops.addWidget(btn_copy)
            ops.addWidget(btn_insert)
            ops.addStretch(1)
            layout.addLayout(ops)

        self.setStyleSheet(
            "_Bubble {"
            f"  background: {'rgba(116,185,255,0.08);' if self._is_user else 'rgba(255,255,255,0.03);'}"
            "  border-radius: 10px;"
            "}"
        )
        self._fit_height()

    def append_delta(self, delta: str):
        """流式输出：把增量文本追加到末尾。"""
        cur = self._body.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        cur.insertText(delta)
        self._body.ensureCursorVisible()
        self._fit_height()

    def _fit_height(self):
        """根据文档高度自适应气泡（最大 300px，超出后 QTextEdit 自带滚动）。"""
        doc = self._body.document()
        h = int(doc.size().height()) + 40  # padding + tag
        h = max(60, min(h, 300))
        self.setMinimumHeight(h)
        self.setMaximumHeight(16777215)  # 解除上限

    def _copy(self, text: str):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(text)

    def _insert(self, text: str):
        """提取回答中的代码块（markdown 围栏），找不到就整段塞。"""
        code = self._extract_code(text)
        panel = self._find_panel()
        if panel:
            panel.insert_requested.emit(code)

    @staticmethod
    def _extract_code(text: str) -> str:
        """从 AI 回答中提取代码块。"""
        import re
        # 匹配 ```lang ... ```
        m = re.search(r"```[\w]*\n(.*?)```", text, re.DOTALL)
        if m:
            return m.group(1).rstrip()
        # 没有围栏：返回原文
        return text.strip()

    def _find_panel(self):
        """向上找到所属 AIChatPanel 实例。"""
        w = self.parent()
        while w is not None and type(w).__name__ != "AIChatPanel":
            w = w.parent()
        return w


class _HistoryView(QWidget):
    """对话历史滚动区。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(8)
        self._layout.addStretch(1)
        self.setStyleSheet("background: transparent;")

    def add_message(self, role: str, text: str) -> _Bubble:
        bubble = _Bubble(role, text)
        self._layout.insertWidget(self._layout.count() - 1, bubble)
        return bubble


class _AskEdit(QPlainTextEdit):
    """输入框：Enter 发送，Shift+Enter 换行。"""

    submitted = pyqtSignal()

    def keyPressEvent(self, e: QKeyEvent):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = e.modifiers()
            shift_pressed = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            ctrl_pressed = bool(mods & Qt.KeyboardModifier.ControlModifier)
            if shift_pressed or ctrl_pressed:
                # Shift+Enter / Ctrl+Enter → 换行
                super().keyPressEvent(e)
            else:
                # 纯 Enter → 发送
                self.submitted.emit()
            return
        super().keyPressEvent(e)


class AIChatPanel(QWidget):
    """完整 AI 聊天面板。"""

    ask_ai = pyqtSignal(str, str)
    insert_requested = pyqtSignal(str)
    collapsed_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._collapsed = False
        self._context_provider = None
        self._stream_bubble: _Bubble | None = None   # 当前正在流式输出的气泡

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # ---- 顶部标题栏 ----
        header = QHBoxLayout()
        self._title_label = QLabel("AI 助手")
        self._title_label.setStyleSheet("font-weight: bold; color: #74b9ff;")
        header.addWidget(self._title_label)
        header.addStretch(1)
        self.btn_toggle = QToolButton()
        self.btn_toggle.setText("◀")
        self.btn_toggle.setAutoRaise(True)
        self.btn_toggle.setToolTip("折叠/展开 AI 栏")
        self.btn_toggle.clicked.connect(self.toggle_collapsed)
        header.addWidget(self.btn_toggle)
        root.addLayout(header)

        # ---- 对话历史 ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._history = _HistoryView()
        scroll.setWidget(self._history)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        root.addWidget(scroll, 1)

        # ---- 输入区 ----
        input_wrap = QVBoxLayout()
        input_wrap.setSpacing(4)

        self.ask_edit = _AskEdit()
        self.ask_edit.setPlaceholderText("向 AI 提问…（Enter 发送，Shift+Enter 换行）")
        self.ask_edit.setMaximumHeight(100)
        self.ask_edit.setStyleSheet(
            "QPlainTextEdit {"
            "  background: rgba(255,255,255,0.06);"
            "  border: 1px solid rgba(255,255,255,0.1);"
            "  border-radius: 6px;"
            "  padding: 6px;"
            "  color: #e8e8e8;"
            "}"
        )
        self.ask_edit.submitted.connect(self._send)
        input_wrap.addWidget(self.ask_edit)

        opts = QHBoxLayout()
        self.chk_context = QCheckBox("附带上文")
        self.chk_context.setChecked(True)
        self.chk_context.setToolTip("自动把当前选区（若无则整段代码）作为上下文")
        opts.addWidget(self.chk_context)
        opts.addStretch(1)
        self.btn_send = QPushButton("发送")
        self.btn_send.setStyleSheet(
            "QPushButton { background: rgba(116,185,255,0.2); padding: 4px 12px; }"
            "QPushButton:hover { background: rgba(116,185,255,0.35); }"
        )
        self.btn_send.clicked.connect(self._send)
        opts.addWidget(self.btn_send)
        input_wrap.addLayout(opts)
        root.addLayout(input_wrap)

    # ---------------------------------------------------------------- 公共 API
    def set_context_provider(self, fn):
        self._context_provider = fn

    def add_user_message(self, question: str):
        self._history.add_message("user", question)

    def add_ai_message(self, answer: str):
        self._history.add_message("ai", answer)

    def start_stream_bubble(self):
        """开始一条新的流式 AI 消息（先放一个气泡，后续 append_delta）。"""
        self._stream_bubble = self._history.add_message("ai", "")
        return self._stream_bubble

    def append_stream_delta(self, delta: str):
        """追加流式输出。"""
        if self._stream_bubble:
            self._stream_bubble.append_delta(delta)

    def end_stream_bubble(self):
        """结束流式输出。"""
        self._stream_bubble = None

    def toggle_collapsed(self):
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool):
        """收起/展开：
        - 收起：只保留顶部标题栏（窄条），隐藏对话历史 + 输入区
        - 展开：恢复完整面板
        """
        self._collapsed = collapsed

        # 隐藏/显示 对话历史滚动区（index 1）和输入区（index 2）
        root = self.layout()
        for i in range(1, root.count()):
            item = root.itemAt(i)
            w = item.widget()
            if w:
                w.setVisible(not collapsed)
            lay = item.layout()
            if lay:
                # 嵌套 layout（如输入区），递归隐藏其所有子 widget
                self._set_layout_visible(lay, not collapsed)

        # 收起时把按钮文字改成展开提示
        self.btn_toggle.setText("▶" if collapsed else "◀")
        # 收起时隐藏标题文字（窄条只留按钮）
        self._title_label.setVisible(not collapsed)
        self.collapsed_changed.emit(collapsed)

    def _set_layout_visible(self, layout, visible: bool):
        """递归设置 layout 下所有子 widget 的可见性。"""
        for i in range(layout.count()):
            item = layout.itemAt(i)
            w = item.widget()
            if w:
                w.setVisible(visible)
            sub = item.layout()
            if sub:
                self._set_layout_visible(sub, visible)

    # ---------------------------------------------------------------- 内部
    def _send(self):
        text = self.ask_edit.toPlainText().strip()
        if not text:
            return
        context = ""
        if self.chk_context.isChecked() and self._context_provider:
            sel, full = self._context_provider()
            context = sel if sel else full
        self.add_user_message(text)
        self.ask_edit.clear()
        self.ask_ai.emit(text, context)
