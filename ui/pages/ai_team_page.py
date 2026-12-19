# -*- coding: utf-8 -*-
"""设置 - AI 团队协同页（工程版）
================================
让用户配置多个 AI API，让它们协同完成任务：
- 启用协同模式 / 模式选择（协调员 / 故障转移 / 并行选优）
- API 端点列表管理（增删改，预设模板一键填）
- 频率限制（每分钟次数 / 每日 token 预算 / 单任务轮数）
"""
import uuid

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QComboBox, QCheckBox, QSlider, QGroupBox,
                             QPushButton, QListWidget, QListWidgetItem,
                             QDialog, QFormLayout, QLineEdit, QSpinBox,
                             QMessageBox, QDialogButtonBox)

from core.ai_orchestrator import (API_PRESETS, ApiEndpoint,
                                  OrchestratorConfig, load_config, save_config)


# ---------------------------------------------------------------- 端点编辑对话框
class EndpointDialog(QDialog):
    """新增 / 编辑一个 API 端点。"""

    def __init__(self, ep: ApiEndpoint | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑 API 端点" if ep else "新增 API 端点")
        self.resize(560, 380)
        self.result_ep: ApiEndpoint | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        # 预设模板下拉
        row_preset = QHBoxLayout()
        row_preset.addWidget(QLabel("预设模板"))
        self.cb_preset = QComboBox()
        self.cb_preset.addItem("（自定义）", "")
        for key, p in API_PRESETS.items():
            self.cb_preset.addItem(p["label"], key)
        self.cb_preset.currentIndexChanged.connect(self._apply_preset)
        row_preset.addWidget(self.cb_preset, 1)
        lay.addLayout(row_preset)

        form = QFormLayout()
        form.setSpacing(8)

        self.edit_name = QLineEdit(ep.name if ep else "")
        self.edit_name.setPlaceholderText("例如：DeepSeek 主力")
        form.addRow("名称", self.edit_name)

        self.edit_base = QLineEdit(ep.base_url if ep else "")
        self.edit_base.setPlaceholderText("https://api.example.com")
        form.addRow("接口地址", self.edit_base)

        self.edit_key = QLineEdit(ep.api_key if ep else "")
        self.edit_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_key.setPlaceholderText("sk-...")
        form.addRow("API 密钥", self.edit_key)

        self.edit_model = QLineEdit(ep.model if ep else "")
        self.edit_model.setPlaceholderText("模型名，例如 deepseek-chat")
        form.addRow("模型名", self.edit_model)

        self.cb_role = QComboBox()
        self.cb_role.addItem("执行员（worker）", "worker")
        self.cb_role.addItem("协调员（coordinator，全组唯一）", "coordinator")
        self.cb_role.addItem("备用（standby，只在故障转移时用）", "standby")
        if ep:
            idx = self.cb_role.findData(ep.role)
            if idx >= 0:
                self.cb_role.setCurrentIndex(idx)
        form.addRow("角色", self.cb_role)

        lay.addLayout(form)

        # 帮助链接
        self.lbl_doc = QLabel("")
        self.lbl_doc.setStyleSheet("color: #888; font-size: 11px;")
        self.lbl_doc.setWordWrap(True)
        lay.addWidget(self.lbl_doc)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

        self._ep = ep

    def _apply_preset(self, _idx):
        key = self.cb_preset.currentData()
        if not key:
            self.lbl_doc.setText("")
            return
        p = API_PRESETS[key]
        self.edit_base.setText(p["base_url"])
        self.edit_model.setText(p["model"])
        if not self.edit_name.text():
            self.edit_name.setText(p["label"])
        self.lbl_doc.setText(f"获取密钥：{p['docs']}")

    def _accept(self):
        name = self.edit_name.text().strip()
        base = self.edit_base.text().strip()
        model = self.edit_model.text().strip()
        if not name or not base or not model:
            QMessageBox.warning(self, "提示", "名称 / 接口地址 / 模型名 不能为空")
            return
        if self._ep:
            self.result_ep = ApiEndpoint(
                id=self._ep.id, name=name, base_url=base,
                api_key=self.edit_key.text().strip(),
                model=model, role=self.cb_role.currentData())
        else:
            self.result_ep = ApiEndpoint(
                id=uuid.uuid4().hex[:8], name=name, base_url=base,
                api_key=self.edit_key.text().strip(),
                model=model, role=self.cb_role.currentData())
        self.accept()


# ---------------------------------------------------------------- 设置主页面
class AiTeamPage(QWidget):
    """AI 团队协同设置页。"""

    changed = pyqtSignal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._cfg: OrchestratorConfig = load_config(settings)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(14)

        title = QLabel("AI 团队协同")
        title.setStyleSheet("font-size: 20px; font-weight: 600; color: #e8eaed;")
        lay.addWidget(title)

        desc = QLabel("配置多个 AI API，让它们协调工作、并发执行、故障自动切换。\n"
                      "💡 先在下方「API 端点列表」添加模型，再勾选上方开关启用协同。")
        desc.setStyleSheet("color: #888; font-size: 12px;")
        lay.addWidget(desc)

        # ---------- 启用与模式 ----------
        g1 = QGroupBox("协同模式")
        g1.setStyleSheet("QGroupBox { color: #e8eaed; font-weight: 600; }")
        g1_lay = QVBoxLayout(g1)
        g1_lay.setSpacing(10)

        self.cb_enable = QCheckBox("启用多 API 协同（关闭则使用原来的单 API）")
        self.cb_enable.setChecked(self._cfg.enabled)
        self.cb_enable.toggled.connect(self._on_enable_toggled)
        g1_lay.addWidget(self.cb_enable)

        row_mode = QHBoxLayout()
        row_mode.addWidget(QLabel("工作模式"))
        self.cb_mode = QComboBox()
        self.cb_mode.addItem("协调员模式（一个 AI 拆解任务 → 多个 AI 并发执行 → 汇总）", "coordinator")
        self.cb_mode.addItem("故障转移（主 API 失败自动切备用）", "failover")
        self.cb_mode.addItem("并行选优（多个 API 同时生成，选最完整的）", "parallel")
        idx = self.cb_mode.findData(self._cfg.mode)
        if idx >= 0:
            self.cb_mode.setCurrentIndex(idx)
        row_mode.addWidget(self.cb_mode, 1)
        g1_lay.addLayout(row_mode)

        row_workers = QHBoxLayout()
        row_workers.addWidget(QLabel("最多并发执行员"))
        self.spin_workers = QSpinBox()
        self.spin_workers.setRange(1, 5)
        self.spin_workers.setValue(self._cfg.max_workers)
        row_workers.addWidget(self.spin_workers)
        row_workers.addStretch(1)
        g1_lay.addLayout(row_workers)

        lay.addWidget(g1)

        # ---------- API 列表 ----------
        g2 = QGroupBox("API 端点列表")
        g2.setStyleSheet("QGroupBox { color: #e8eaed; font-weight: 600; }")
        g2_lay = QVBoxLayout(g2)
        g2_lay.setSpacing(8)

        self.list = QListWidget()
        self.list.setStyleSheet("QListWidget { background: #1a1c20; color: #e8eaed; "
                                "border: 1px solid #2a2d33; border-radius: 6px; padding: 4px; }"
                                "QListWidget::item { padding: 6px; }")
        g2_lay.addWidget(self.list)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("＋ 新增端点")
        btn_detect = QPushButton("🔍 探测本地 Ollama 模型")
        btn_edit = QPushButton("编辑")
        btn_del = QPushButton("删除")
        btn_add.clicked.connect(self._add_endpoint)
        btn_detect.clicked.connect(self._detect_ollama)
        btn_edit.clicked.connect(self._edit_endpoint)
        btn_del.clicked.connect(self._del_endpoint)
        for b in (btn_add, btn_detect, btn_edit, btn_del):
            b.setStyleSheet("QPushButton { background: #2a2d33; color: #e8eaed; "
                            "padding: 6px 12px; border-radius: 4px; }"
                            "QPushButton:hover { background: #3a3d43; }")
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        g2_lay.addLayout(btn_row)

        lay.addWidget(g2)

        # ---------- 频率限制 ----------
        g3 = QGroupBox("频率限制（防止烧钱）")
        g3.setStyleSheet("QGroupBox { color: #e8eaed; font-weight: 600; }")
        g3_lay = QVBoxLayout(g3)
        g3_lay.setSpacing(8)

        row_rpm = QHBoxLayout()
        row_rpm.addWidget(QLabel("每分钟最多调用"))
        self.spin_rpm = QSpinBox()
        self.spin_rpm.setRange(1, 60)
        self.spin_rpm.setSuffix(" 次")
        self.spin_rpm.setValue(self._cfg.rpm_limit)
        row_rpm.addWidget(self.spin_rpm)
        row_rpm.addStretch(1)
        g3_lay.addLayout(row_rpm)

        row_token = QHBoxLayout()
        row_token.addWidget(QLabel("每日 token 预算"))
        self.spin_token = QSpinBox()
        self.spin_token.setRange(10_000, 10_000_000)
        self.spin_token.setSingleStep(10_000)
        self.spin_token.setSuffix(" tokens")
        self.spin_token.setValue(self._cfg.daily_token_budget)
        row_token.addWidget(self.spin_token)
        row_token.addStretch(1)
        g3_lay.addLayout(row_token)

        row_rounds = QHBoxLayout()
        row_rounds.addWidget(QLabel("单任务最大轮数"))
        self.spin_rounds = QSpinBox()
        self.spin_rounds.setRange(1, 10)
        self.spin_rounds.setValue(self._cfg.max_rounds_per_task)
        row_rounds.addWidget(self.spin_rounds)
        row_rounds.addStretch(1)
        g3_lay.addLayout(row_rounds)

        lay.addWidget(g3)
        lay.addStretch(1)

        self._reload_list()
        self._on_enable_toggled(self._cfg.enabled)

        # 任何改动都写回
        for w in (self.cb_mode, self.spin_workers, self.spin_rpm,
                  self.spin_token, self.spin_rounds):
            w.valueChanged if hasattr(w, "valueChanged") else w.currentIndexChanged
            try:
                w.valueChanged.connect(self._save)
            except AttributeError:
                w.currentIndexChanged.connect(self._save)

    # ------------------------------------------------------------ UI 状态
    def _on_enable_toggled(self, on: bool):
        """端点列表和增删改按钮永远可点（用户需要先配置才能启用）；
        运行时参数（工作模式 / 并发数 / 频率限制）跟随启用开关。"""
        for w in (self.cb_mode, self.spin_workers,
                  self.spin_rpm, self.spin_token, self.spin_rounds):
            w.setEnabled(on)

    def _reload_list(self):
        self.list.clear()
        for ep in self._cfg.endpoints:
            role_label = {"coordinator": "协调员", "worker": "执行员",
                          "standby": "备用"}.get(ep.role, ep.role)
            item = QListWidgetItem(f"[{role_label}] {ep.name}  ·  {ep.model}")
            item.setData(Qt.ItemDataRole.UserRole, ep.id)
            self.list.addItem(item)

    # ------------------------------------------------------------ 端点操作
    def _add_endpoint(self):
        dlg = EndpointDialog(parent=self)
        if dlg.exec() and dlg.result_ep:
            self._cfg.endpoints.append(dlg.result_ep)
            self._reload_list()
            self._save()

    def _edit_endpoint(self):
        cur = self.list.currentItem()
        if not cur:
            return
        ep_id = cur.data(Qt.ItemDataRole.UserRole)
        ep = next((e for e in self._cfg.endpoints if e.id == ep_id), None)
        if not ep:
            return
        dlg = EndpointDialog(ep, parent=self)
        if dlg.exec() and dlg.result_ep:
            for i, e in enumerate(self._cfg.endpoints):
                if e.id == ep_id:
                    self._cfg.endpoints[i] = dlg.result_ep
            self._reload_list()
            self._save()

    def _del_endpoint(self):
        cur = self.list.currentItem()
        if not cur:
            return
        ep_id = cur.data(Qt.ItemDataRole.UserRole)
        self._cfg.endpoints = [e for e in self._cfg.endpoints if e.id != ep_id]
        self._reload_list()
        self._save()

    def _detect_ollama(self):
        """探测本机 Ollama 服务已安装的模型，自动批量添加为端点。"""
        import requests
        host = "http://localhost:11434"
        try:
            resp = requests.get(f"{host}/api/tags", timeout=3)
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
        except requests.ConnectionError:
            QMessageBox.warning(self, "探测失败",
                                "无法连接到本机 Ollama 服务。\n"
                                "请先启动 Ollama（安装后默认在后台运行）。")
            return
        except Exception as e:
            QMessageBox.warning(self, "探测失败", f"Ollama 接口返回错误：{e}")
            return

        if not models:
            QMessageBox.information(self, "探测完成",
                                    "Ollama 服务已连接，但还没有安装任何模型。\n"
                                    "可以先运行 `ollama pull deepseek-r1:7b` 下载模型。")
            return

        # 弹出多选框让用户勾选要添加的模型
        from PyQt6.QtWidgets import QDialog, QCheckBox, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle(f"发现 {len(models)} 个本地模型")
        dlg.resize(420, 360)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("勾选要加入协同团队的本地模型："))
        checks = []
        for m in models:
            chk = QCheckBox(m)
            chk.setChecked(True)
            lay.addWidget(chk)
            checks.append((m, chk))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay.addWidget(box)
        if not dlg.exec():
            return

        added = 0
        existing_models = {e.model for e in self._cfg.endpoints
                           if "localhost:11434" in e.base_url}
        for model, chk in checks:
            if not chk.isChecked():
                continue
            if model in existing_models:
                continue    # 已存在，跳过
            self._cfg.endpoints.append(ApiEndpoint(
                id=uuid.uuid4().hex[:8],
                name=f"本地 Ollama · {model}",
                base_url=f"{host}/v1",
                api_key="",                       # 本地无需 key
                model=model,
                role="worker",
            ))
            added += 1
        self._reload_list()
        self._save()
        QMessageBox.information(self, "完成",
                                f"已添加 {added} 个本地模型端点。\n"
                                f"（跳过已存在 / 未勾选的模型）")

    # ------------------------------------------------------------ 持久化
    def _save(self):
        self._cfg.enabled = self.cb_enable.isChecked()
        self._cfg.mode = self.cb_mode.currentData()
        self._cfg.max_workers = self.spin_workers.value()
        self._cfg.rpm_limit = self.spin_rpm.value()
        self._cfg.daily_token_budget = self.spin_token.value()
        self._cfg.max_rounds_per_task = self.spin_rounds.value()
        save_config(self.settings, self._cfg)
        self.changed.emit()
