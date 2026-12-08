# -*- coding: utf-8 -*-
"""首次启动向导 — 让用户选择 AI 模型并下载。

流程：
1. 默认选中本地模型（无需网络 Key）
2. 列出更多可选模型（小/中/大三档 + 厂商）
3. 云端 API 模式作为备选
"""
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QComboBox, QLineEdit, QRadioButton,
                             QButtonGroup, QWidget, QStackedWidget,
                             QProgressBar, QMessageBox, QGroupBox)
from PyQt6.QtCore import Qt, QThread, pyqtSignal

from config.settings import APP_DATA_DIR, CONFIG_FILE, MODEL_STORAGE_DEFAULT
from ui.widgets.styles import GLOBAL_QSS

# 可选本地模型清单（按大小/用途分类）
LOCAL_MODELS = [
    # ---- 轻量级（1-2 GB）：低配电脑推荐 ----
    {"id": "qwen2.5-coder-1.5b", "cat": "轻量 (~1-2 GB)",
     "name": "Qwen2.5-Coder-1.5B-Instruct (1 GB)",
     "size_mb": 1000,
     "url": "https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"},
    {"id": "qwen2.5-3b", "cat": "轻量 (~1-2 GB)",
     "name": "Qwen2.5-3B-Instruct (2 GB)",
     "size_mb": 2000,
     "url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"},
    {"id": "phi-3.5-mini", "cat": "轻量 (~1-2 GB)",
     "name": "Phi-3.5-Mini-Instruct (2.2 GB)",
     "size_mb": 2200,
     "url": "https://huggingface.co/microsoft/Phi-3.5-mini-instruct-gguf/resolve/main/Phi-3.5-mini-instruct-q4_k_m.gguf"},

    # ---- 推荐档（4-5 GB）：平衡速度/质量 ----
    {"id": "qwen2.5-coder-7b", "cat": "推荐档 (~4-5 GB)",
     "name": "Qwen2.5-Coder-7B-Instruct (4.7 GB) ⭐ 编码推荐",
     "size_mb": 4700,
     "url": "https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf"},
    {"id": "deepseek-coder-6.7b", "cat": "推荐档 (~4-5 GB)",
     "name": "DeepSeek-Coder-6.7B-Instruct (4 GB) ⭐ 编码推荐",
     "size_mb": 4000,
     "url": "https://huggingface.co/TheBloke/deepseek-coder-6.7b-instruct-GGUF/resolve/main/deepseek-coder-6.7b-instruct.q4_k_m.gguf"},
    {"id": "qwen2.5-7b", "cat": "推荐档 (~4-5 GB)",
     "name": "Qwen2.5-7B-Instruct (4.7 GB) ⭐ 通用推荐",
     "size_mb": 4700,
     "url": "https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/main/qwen2.5-7b-instruct-q4_k_m.gguf"},
    {"id": "llama3.1-8b", "cat": "推荐档 (~4-5 GB)",
     "name": "Llama-3.1-8B-Instruct (4.9 GB) ⭐ 通用推荐",
     "size_mb": 4900,
     "url": "https://huggingface.co/lmstudio-community/Meta-Llama-3.1-8B-Instruct-GGUF/resolve/main/Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf"},

    # ---- 高质量档（10+ GB）：高配电脑 ----
    {"id": "qwen2.5-coder-14b", "cat": "高质量 (~10 GB+)",
     "name": "Qwen2.5-Coder-14B-Instruct (9 GB)",
     "size_mb": 9000,
     "url": "https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct-GGUF/resolve/main/qwen2.5-coder-14b-instruct-q4_k_m.gguf"},
    {"id": "qwen2.5-14b", "cat": "高质量 (~10 GB+)",
     "name": "Qwen2.5-14B-Instruct (9 GB)",
     "size_mb": 9000,
     "url": "https://huggingface.co/Qwen/Qwen2.5-14B-Instruct-GGUF/resolve/main/qwen2.5-14b-instruct-q4_k_m.gguf"},
    {"id": "deepseek-r1-7b", "cat": "高质量 (~10 GB+)",
     "name": "DeepSeek-R1-Distill-Qwen-7B (4.7 GB) ⭐ 推理",
     "size_mb": 4700,
     "url": "https://huggingface.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF/resolve/main/DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf"},

    # ---- MoE 大模型（20+ GB）：旗舰质量 ----
    {"id": "qwen2.5-moe-a14b", "cat": "MoE 旗舰 (20+ GB)",
     "name": "Qwen2.5-MoE-A14B (12.5 GB) ⭐ MoE",
     "size_mb": 12500,
     "url": "https://huggingface.co/Qwen/Qwen2.5-MoE-A14B-Instruct-GGUF/resolve/main/qwen2.5-moe-a14b-instruct-q4_k_m.gguf"},
    {"id": "deepseek-v2-lite", "cat": "MoE 旗舰 (20+ GB)",
     "name": "DeepSeek-V2-Lite-Chat (9 GB) ⭐ MoE",
     "size_mb": 9000,
     "url": "https://huggingface.co/deepseek-ai/DeepSeek-V2-Lite-Chat-GGUF/resolve/main/DeepSeek-V2-Lite-Chat-Q4_K_M.gguf"},
    {"id": "mixtral-8x7b", "cat": "MoE 旗舰 (20+ GB)",
     "name": "Mixtral-8x7B-Instruct (25 GB) ⭐ MoE",
     "size_mb": 25000,
     "url": "https://huggingface.co/TheBloke/Mixtral-8x7B-Instruct-v0.1-GGUF/resolve/main/mixtral-8x7b-instruct-v0.1.Q4_K_M.gguf"},
]


def scan_local_models():
    """扫描 MODEL_STORAGE_DEFAULT，返回已下载的 GGUF 模型列表。"""
    found = []
    if MODEL_STORAGE_DEFAULT.exists():
        for p in MODEL_STORAGE_DEFAULT.glob("*.gguf"):
            size_mb = p.stat().st_size / 1024 / 1024
            found.append({
                "id": p.stem,
                "name": f"[已下载] {p.stem} ({size_mb:.0f} MB)",
                "path": str(p),
                "size_mb": int(size_mb),
            })
    return found


class DownloadThread(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, url: str, out_path: str):
        super().__init__()
        self.url = url
        self.out_path = out_path

    def run(self):
        try:
            import requests
            r = requests.get(self.url, stream=True, timeout=30)
            r.raise_for_status()
            total = int(r.headers.get("content-length", 0))
            downloaded = 0
            with open(self.out_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 256):
                    f.write(chunk)
                    downloaded += len(chunk)
                    self.progress.emit(downloaded, total)
            self.done.emit(self.out_path)
        except Exception as e:
            self.failed.emit(str(e))


class FirstRunWizard(QDialog):
    """首次启动向导。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("欢迎使用 IN-code 工程版")
        self.setModal(True)
        self.resize(620, 540)
        self.setStyleSheet(GLOBAL_QSS)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        title = QLabel("第一次使用，请选择 AI 模型")
        title.setProperty("h1", True)
        layout.addWidget(title)

        desc = QLabel("推荐先用本地模型（无需联网 Key），后续可在「设置」切换云端")
        desc.setProperty("hint", True)
        layout.addWidget(desc)

        # 模式选择
        mode_row = QHBoxLayout()
        self.radio_local = QRadioButton("本地模型（下载 GGUF，推荐）")
        self.radio_cloud = QRadioButton("云端 API（需要 API Key）")
        self.radio_local.setChecked(True)   # 默认选中本地
        group = QButtonGroup(self)
        group.addButton(self.radio_local)
        group.addButton(self.radio_cloud)
        mode_row.addWidget(self.radio_local)
        mode_row.addWidget(self.radio_cloud)
        layout.addLayout(mode_row)

        # 堆叠页面
        self.stack = QStackedWidget()

        # === 本地模型页（默认） ===
        local_page = QWidget()
        ll = QVBoxLayout(local_page)
        ll.setSpacing(10)

        # 分类筛选
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("筛选："))
        self.filter_combo = QComboBox()
        cats = sorted({m["cat"] for m in LOCAL_MODELS})
        self.filter_combo.addItem("全部")
        for c in cats:
            self.filter_combo.addItem(c)
        self.filter_combo.currentTextChanged.connect(self._filter_models)
        filter_row.addWidget(self.filter_combo)
        filter_row.addStretch()
        ll.addLayout(filter_row)

        # 模型列表
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(450)
        ll.addWidget(self.model_combo)
        self._fill_models()

        # 大小提示
        self.size_label = QLabel("")
        self.size_label.setProperty("hint", True)
        ll.addWidget(self.size_label)
        self.model_combo.currentIndexChanged.connect(self._update_size)
        self._update_size()

        # 下载进度
        self.dl_progress = QProgressBar()
        self.dl_progress.setVisible(False)
        ll.addWidget(self.dl_progress)
        self.dl_status = QLabel("")
        self.dl_status.setProperty("hint", True)
        ll.addWidget(self.dl_status)
        ll.addStretch()
        self.stack.addWidget(local_page)

        # === 云端页 ===
        cloud_page = QWidget()
        cl = QVBoxLayout(cloud_page)
        cl.setSpacing(8)
        cl.addWidget(QLabel("API 地址（OpenAI 兼容）："))
        self.api_base = QLineEdit("https://api.deepseek.com")
        cl.addWidget(self.api_base)
        cl.addWidget(QLabel("API Key："))
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("sk-…")
        cl.addWidget(self.api_key)
        cl.addWidget(QLabel("模型名称："))
        self.cloud_model = QLineEdit("deepseek-chat")
        cl.addWidget(self.cloud_model)
        cl.addStretch()
        self.stack.addWidget(cloud_page)

        layout.addWidget(self.stack)

        # 按钮
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_cancel = QPushButton("稍后设置")
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)
        self.btn_ok = QPushButton("开始使用")
        self.btn_ok.setProperty("primary", True)
        self.btn_ok.clicked.connect(self._on_ok)
        btn_row.addWidget(self.btn_ok)
        layout.addLayout(btn_row)

        self.radio_local.toggled.connect(self._on_mode_changed)
        self._on_mode_changed()

        self._dl_thread = None

    def _fill_models(self, filter_cat=None):
        self.model_combo.clear()
        self._models = []

        # 1. 已下载的本地模型放最上面
        scanned = scan_local_models()
        for m in scanned:
            self.model_combo.addItem(m["name"])
            self._models.append({**m, "cat": "已下载"})

        # 2. 按分类过滤
        for m in LOCAL_MODELS:
            if filter_cat and filter_cat != "全部" and m["cat"] != filter_cat:
                continue
            self.model_combo.addItem(m["name"])
            self._models.append(m)

        # 自动选中第一个已下载的，否则默认第一个推荐档
        if scanned:
            self.model_combo.setCurrentIndex(0)
        else:
            for i, m in enumerate(self._models):
                if "推荐" in m.get("cat", ""):
                    self.model_combo.setCurrentIndex(i)
                    break

    def _filter_models(self, cat):
        self._fill_models(cat)

    def _update_size(self):
        idx = self.model_combo.currentIndex()
        if 0 <= idx < len(self._models):
            m = self._models[idx]
            self.size_label.setText(f"下载约 {m['size_mb']} MB，存到 ~/.incode_pro/models/")

    def _on_mode_changed(self):
        # radio_local 默认选中 → 显示本地页（index 0）
        self.stack.setCurrentIndex(0 if self.radio_local.isChecked() else 1)

    def _on_ok(self):
        import json
        if self.radio_cloud.isChecked():
            key = self.api_key.text().strip()
            if not key:
                QMessageBox.warning(self, "提示", "请输入 API Key（或点「稍后设置」跳过）")
                return
            cfg = {
                "model_mode": "cloud",
                "api_base": self.api_base.text().strip(),
                "api_key": key,
                "cloud_model": self.cloud_model.text().strip(),
            }
        else:
            idx = self.model_combo.currentIndex()
            if not (0 <= idx < len(self._models)):
                QMessageBox.warning(self, "提示", "请选择模型")
                return
            model = self._models[idx]

            # 已下载的模型（path 字段存在）直接用
            if "path" in model:
                cfg = {"model_mode": "local", "local_backend": "embedded",
                       "local_model": model["path"]}
                self._write_cfg(cfg)
                self.accept()
                return

            MODEL_STORAGE_DEFAULT.mkdir(parents=True, exist_ok=True)
            out = MODEL_STORAGE_DEFAULT / f"{model['id']}.gguf"
            if out.exists():
                cfg = {"model_mode": "local", "local_backend": "embedded",
                       "local_model": str(out)}
            else:
                self.btn_ok.setEnabled(False)
                self.dl_progress.setVisible(True)
                self.dl_status.setText(f"开始下载 {model['name']}…")
                self._dl_thread = DownloadThread(model["url"], str(out))
                self._dl_thread.progress.connect(self._on_dl_progress)
                self._dl_thread.done.connect(lambda p: self._on_dl_done(p))
                self._dl_thread.failed.connect(self._on_dl_failed)
                self._dl_thread.start()
                return
        self._write_cfg(cfg)
        self.accept()

    def _on_dl_progress(self, d, t):
        if t > 0:
            self.dl_progress.setMaximum(t)
            self.dl_status.setText(f"下载中… {d/1024/1024:.0f} / {t/1024/1024:.0f} MB")
        else:
            self.dl_status.setText(f"下载中… {d/1024/1024:.0f} MB")
        self.dl_progress.setValue(d)

    def _on_dl_done(self, path):
        self._write_cfg({"model_mode": "local", "local_backend": "embedded",
                         "local_model": path})
        QMessageBox.information(self, "完成", "模型下载完成，正在启动…")
        self.accept()

    def _on_dl_failed(self, msg):
        self.btn_ok.setEnabled(True)
        self.dl_status.setText(f"下载失败: {msg}\n可点「稍后设置」跳过")

    def _write_cfg(self, cfg):
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        import json
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def is_first_run() -> bool:
    return not CONFIG_FILE.exists()
