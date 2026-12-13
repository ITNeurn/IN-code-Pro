# -*- coding: utf-8 -*-
"""
全局配置管理
============
使用 JSON 文件持久化用户配置，存储于用户目录下的 .incode_pro 文件夹。
敏感字段（api_key、github_token）使用 Fernet 加密存储。
"""
import json
import os
from pathlib import Path

# ---------------------------------------------------------------- 全局路径
APP_ROOT = Path(__file__).resolve().parent.parent          # 软件根目录
ASSETS_DIR = APP_ROOT / "assets"                            # 内置资源（视频等）
APP_DATA_DIR = Path.home() / ".incode_pro"                  # 用户数据目录

RUNTIME_DIR = APP_DATA_DIR / "runtime"                      # 隔离运行环境目录
VENV_DIR = RUNTIME_DIR / "venv"                             # 内置 Python 虚拟环境
CONFIG_FILE = APP_DATA_DIR / "config.json"                  # 配置文件
MODEL_STORAGE_DEFAULT = APP_DATA_DIR / "models"             # 本地 GGUF 模型目录
KEY_FILE = APP_DATA_DIR / ".secret_key"                     # Fernet 密钥文件

# 软件版本
APP_VERSION = "3.1.10"
APP_NAME = "IN-code 工程版"

# 敏感字段（加密存储）
SENSITIVE_KEYS = ("api_key", "github_token")

# 默认配置
DEFAULT_CONFIG = {
    # API 接口管理
    "api_key": "",                                  # DeepSeek API 密钥
    "api_base": "https://api.deepseek.com",         # OpenAI 兼容接口地址
    "cloud_model": "deepseek-chat",                 # 云端模型名
    # 模型模式：cloud = 云端 DeepSeek API；local = 本地模型
    "model_mode": "cloud",
    # 本地后端：embedded = 内嵌引擎；ollama = 本机 Ollama
    "local_backend": "embedded",
    # 本地模型管理
    "local_model": "deepseek-r1:7b",                # 当前选中本地模型
    "ollama_host": "http://localhost:11434",        # Ollama 服务地址
    # 默认存储位置
    "model_storage": str(Path.home() / ".incode" / "models"),
    # 超能模式
    "super_mode": False,
    "super_lib_dir": "",
    "super_moe": False,
    # 语言
    "language": "python",
    # 主题
    "accent_color": "#6366f1",
    # GitHub
    "github_url": "https://github.com",
    "github_token": "",                             # GitHub Personal Access Token
}


# ---------------------------------------------------------------- 加密工具
def _load_or_create_key() -> bytes:
    """从磁盘加载 Fernet key，不存在则生成新的。"""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return b""   # 没装 cryptography 就不加密
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes().strip()
    key = Fernet.generate_key()
    KEY_FILE.write_bytes(key)
    try:
        os.chmod(KEY_FILE, 0o600)   # 仅所有者可读
    except OSError:
        pass
    return key


def _encrypt(plaintext: str, key: bytes) -> str:
    if not plaintext or not key:
        return plaintext
    try:
        from cryptography.fernet import Fernet
        return Fernet(key).encrypt(plaintext.encode("utf-8")).decode("ascii")
    except Exception:
        return plaintext


def _decrypt(ciphertext: str, key: bytes) -> str:
    if not ciphertext or not key:
        return ciphertext
    try:
        from cryptography.fernet import Fernet
        return Fernet(key).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except Exception:
        # 解密失败说明是旧版明文，直接返回原值
        return ciphertext


class Settings:
    """JSON 配置读写封装，敏感字段自动加密。"""

    def __init__(self):
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        self._key = _load_or_create_key()
        self._data = dict(DEFAULT_CONFIG)
        self.load()

    # ------------------------------------------------------------ 持久化
    def load(self):
        """从磁盘加载配置，敏感字段自动解密。"""
        try:
            if CONFIG_FILE.exists():
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                for k, v in saved.items():
                    if k in SENSITIVE_KEYS and isinstance(v, str) and v:
                        self._data[k] = _decrypt(v, self._key)
                    else:
                        self._data[k] = v
        except (json.JSONDecodeError, OSError):
            pass

    def save(self):
        """把当前配置写回磁盘，敏感字段自动加密。"""
        try:
            out = {}
            for k, v in self._data.items():
                if k in SENSITIVE_KEYS and isinstance(v, str) and v:
                    out[k] = _encrypt(v, self._key)
                else:
                    out[k] = v
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    # ------------------------------------------------------------ 访问
    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value
        self.save()

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self.set(key, value)
