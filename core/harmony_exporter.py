# -*- coding: utf-8 -*-
"""
HarmonyOS 鸿蒙导出模块
=====================
支持 HarmonyOS stage 模型项目的环境检测、项目骨架生成与 .hap 命令行构建。

环境依赖（全部在 Windows 本机，不依赖 WSL）：
  1. DevEco Studio（自带 SDK、hvigorw、node）
  2. HarmonyOS SDK（OHOS SDK）
  3. Node.js + ohpm（DevEco 自带）
  4. JDK 17+

流程：
  1. detect_harmony_env() → 返回 (是否就绪, 状态说明, DevEco 路径)
  2. generate_stage_project(out_dir, page_code, app_name) → 生成完整项目骨架
  3. HarmonyBuildWorker → 在后台执行 hvigorw assembleHap 构建 .hap
"""
import os
import re
import subprocess
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------- 环境检测
def _run(cmd: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=timeout, creationflags=_NO_WINDOW)
        return proc.returncode, (proc.stdout + proc.stderr).strip()
    except Exception as e:
        return -1, str(e)


def detect_harmony_env() -> tuple[bool, str, str]:
    """检测鸿蒙开发环境是否就绪。

    返回: (是否就绪, 状态说明, DevEco Studio 安装路径)
    """
    notes = []
    deveco_path = ""

    # 1) 查找 DevEco Studio（常见安装路径）
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Huawei" / "DevEco Studio",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Huawei" / "DevEco Studio",
        Path("D:/Program Files/Huawei/DevEco Studio"),
        Path(os.path.expanduser("~/AppData/Local/Programs/Huawei/DevEco Studio")),
    ]
    for c in candidates:
        if c.is_dir():
            deveco_path = str(c)
            break

    # 也查环境变量 DEVECO_SDK_HOME
    sdk_home = os.environ.get("DEVECO_SDK_HOME", "")
    if not deveco_path and sdk_home:
        # 从 SDK 路径反推 DevEco 安装目录
        p = Path(sdk_home)
        for _ in range(6):
            p = p.parent
            if (p / "bin").is_dir():
                deveco_path = str(p)
                break

    if not deveco_path:
        notes.append("未检测到 DevEco Studio（请从华为开发者官网下载安装）")
        return False, "\n".join(notes), ""

    notes.append(f"DevEco Studio: {deveco_path}")

    # 2) 检测 hvigorw
    hvigorw = Path(deveco_path) / "tools" / "hvigor" / "bin" / "hvigorw.bat"
    if not hvigorw.exists():
        # 尝试在 SDK 目录找
        sdk_dir = Path(sdk_home) if sdk_home else Path(deveco_path) / "sdk"
        if sdk_dir.is_dir():
            notes.append(f"SDK 目录: {sdk_dir}")
        notes.append("未找到 hvigorw 构建工具")
        return False, "\n".join(notes), deveco_path

    notes.append(f"hvigorw: {hvigorw}")

    # 3) 检测 Node.js
    rc, out = _run(["node", "--version"], timeout=10)
    if rc == 0:
        notes.append(f"Node.js: {out.strip()}")
    else:
        notes.append("Node.js 未安装（DevEco Studio 通常自带）")

    # 4) 检测 JDK
    rc, out = _run(["java", "-version"], timeout=10)
    if rc == 0:
        notes.append(f"JDK: {out.splitlines()[0] if out else '已安装'}")
    else:
        notes.append("JDK 未安装（DevEco Studio 通常自带 JBR）")

    return True, "\n".join(notes), deveco_path


# ---------------------------------------------------------------- 项目模板
BUILD_PROFILE = """{{
  "app": {{
    "signingConfigs": [],
    "products": [
      {{
        "name": "default",
        "signingConfig": "default",
        "compatibleSdkVersion": "5.0.0(12)",
        "runtimeOS": "HarmonyOS"
      }}
    ],
    "buildMode": ["debug", "release"]
  }},
  "modules": [
    {{
      "name": "entry",
      "srcPath": "./entry",
      "targets": [
        {{
          "name": "default",
          "applyToProducts": ["default"]
        }}
      ]
    }}
  ]
}}
"""

OH_PACKAGE = """{{
  "name": "my-harmony-app",
  "version": "1.0.0",
  "description": "IN-code 生成的鸿蒙应用",
  "main": "",
  "author": "IN-code Pro",
  "license": "Apache-2.0",
  "dependencies": {}
}}
"""

MODULE_JSON5 = """{{
  "module": {{
    "name": "entry",
    "type": "entry",
    "description": "$string:module_desc",
    "mainElement": "EntryAbility",
    "deviceTypes": ["phone", "tablet"],
    "deliveryWithInstall": true,
    "installationFree": false,
    "pages": "$profile:main_pages",
    "abilities": [
      {{
        "name": "EntryAbility",
        "srcEntry": "./ets/entryability/EntryAbility.ets",
        "description": "$string:EntryAbility_desc",
        "icon": "$media:app_icon",
        "label": "$string:EntryAbility_label",
        "startWindowIcon": "$media:app_icon",
        "startWindowBackground": "$color:start_window_background",
        "exported": true,
        "skills": [
          {{
            "entities": ["entity.system.home"],
            "actions": ["action.system.home"]
          }}
        ]
      }}
    ]
  }}
}}
"""

ENTRY_ABILITY = """import UIAbility from '@ohos.app.ability.UIAbility';
import window from '@ohos.window';

export default class EntryAbility extends UIAbility {
  onCreate(want, launchParam) {
    console.log('EntryAbility onCreate');
  }

  onDestroy() {
    console.log('EntryAbility onDestroy');
  }

  onWindowStageCreate(windowStage: window.WindowStage) {
    windowStage.loadContent('pages/Index', (err, data) => {
      if (err.code) {
        console.error('Failed to load content. cause: ' + JSON.stringify(err));
        return;
      }
      console.log('Succeeded in loading content. data: ' + JSON.stringify(data));
    });
  }

  onWindowStageDestroy() {
    console.log('EntryAbility onWindowStageDestroy');
  }

  onForeground() {}
  onBackground() {}
}
"""

MAIN_PAGES = """{{
  "src": [
    "pages/Index"
  ]
}}
"""

STRINGS_JSON = """{{
  "string": [
    {{
      "name": "module_desc",
      "value": "IN-code 鸿蒙应用模块"
    }},
    {{
      "name": "EntryAbility_desc",
      "value": "IN-code 鸿蒙应用"
    }},
    {{
      "name": "EntryAbility_label",
      "value": "{app_name}"
    }}
  ]
}}
"""

COLORS_JSON = """{{
  "color": [
    {{
      "name": "start_window_background",
      "value": "#FFFFFF"
    }}
  ]
}}
"""

MODULE_BUILD_PROFILE = """{{
  "apiType": "stageMode",
  "buildOption": {{}},
  "targets": [
    {{
      "name": "default",
      "runtimeOS": "HarmonyOS"
    }}
  ]
}}
"""

MODULE_OH_PACKAGE = """{{
  "name": "entry",
  "version": "1.0.0",
  "description": "IN-code 鸿蒙应用 entry 模块",
  "main": "",
  "author": "IN-code Pro",
  "license": "Apache-2.0",
  "dependencies": {}
}}
"""


def generate_stage_project(out_dir: Path, page_code: str,
                           app_name: str = "IN-code 鸿蒙应用") -> Path:
    """生成完整 HarmonyOS stage 模型项目骨架。

    out_dir: 项目输出目录（会创建 my-harmony-app/ 子目录）
    page_code: AI 生成的业务页面 ArkTS 代码（写入 entry/src/main/ets/pages/Index.ets）
    app_name: 应用显示名
    返回项目根路径。
    """
    proj = out_dir / "my-harmony-app"
    proj.mkdir(parents=True, exist_ok=True)

    # 顶层文件
    (proj / "build-profile.json5").write_text(BUILD_PROFILE, encoding="utf-8")
    (proj / "oh-package.json5").write_text(OH_PACKAGE, encoding="utf-8")

    # entry 模块
    entry = proj / "entry"
    (entry / "src" / "main" / "ets" / "entryability").mkdir(parents=True, exist_ok=True)
    (entry / "src" / "main" / "ets" / "pages").mkdir(parents=True, exist_ok=True)
    (entry / "src" / "main" / "resources" / "base" / "profile").mkdir(parents=True, exist_ok=True)
    (entry / "src" / "main" / "resources" / "base" / "element").mkdir(parents=True, exist_ok=True)
    (entry / "src" / "main" / "resources" / "base" / "media").mkdir(parents=True, exist_ok=True)

    (entry / "build-profile.json5").write_text(MODULE_BUILD_PROFILE, encoding="utf-8")
    (entry / "oh-package.json5").write_text(MODULE_OH_PACKAGE, encoding="utf-8")
    (entry / "src" / "main" / "module.json5").write_text(MODULE_JSON5, encoding="utf-8")
    (entry / "src" / "main" / "ets" / "entryability" / "EntryAbility.ets").write_text(
        ENTRY_ABILITY, encoding="utf-8")
    (entry / "src" / "main" / "ets" / "pages" / "Index.ets").write_text(
        page_code, encoding="utf-8")
    (entry / "src" / "main" / "resources" / "base" / "profile" / "main_pages.json").write_text(
        MAIN_PAGES, encoding="utf-8")
    (entry / "src" / "main" / "resources" / "base" / "element" / "string.json").write_text(
        STRINGS_JSON.format(app_name=app_name), encoding="utf-8")
    (entry / "src" / "main" / "resources" / "base" / "element" / "color.json").write_text(
        COLORS_JSON, encoding="utf-8")

    return proj


# ---------------------------------------------------------------- 构建线程
class HarmonyBuildWorker(QThread):
    """后台执行 hvigorw assembleHap 构建 .hap 包。"""

    progress = pyqtSignal(str)       # 当前阶段描述
    log = pyqtSignal(str)            # 构建日志
    finished_ok = pyqtSignal(str)    # 完成（hap 文件路径）
    failed = pyqtSignal(str)         # 失败原因

    def __init__(self, project_dir: Path, deveco_path: str, parent=None):
        super().__init__(parent)
        self.project_dir = project_dir
        self.deveco_path = deveco_path

    def run(self):
        try:
            self.progress.emit("定位 hvigorw 构建工具…")
            hvigorw = Path(self.deveco_path) / "tools" / "hvigor" / "bin" / "hvigorw.bat"
            if not hvigorw.exists():
                self.failed.emit(f"未找到 hvigorw: {hvigorw}")
                return

            self.progress.emit("执行 hvigorw assembleHap…")
            env = os.environ.copy()
            # 确保 JAVA_HOME 指向 DevEco 自带 JBR
            jbr = Path(self.deveco_path) / "jbr"
            if jbr.is_dir():
                env["JAVA_HOME"] = str(jbr)

            proc = subprocess.Popen(
                [str(hvigorw), "assembleHap", "--no-daemon"],
                cwd=str(self.project_dir),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                env=env, creationflags=_NO_WINDOW,
            )
            for line in proc.stdout:
                self.log.emit(line.rstrip())
            proc.wait()

            if proc.returncode != 0:
                self.failed.emit(f"hvigorw 构建失败（退出码 {proc.returncode}），请查看日志")
                return

            # 查找生成的 .hap
            hap_dir = self.project_dir / "entry" / "build" / "default" / "outputs" / "default"
            haps = list(hap_dir.glob("*.hap")) if hap_dir.is_dir() else []
            if not haps:
                # 也可能在 entry/build 下任意位置
                for p in self.project_dir.rglob("*.hap"):
                    haps.append(p)
            if not haps:
                self.failed.emit("构建完成但未找到 .hap 文件")
                return

            self.finished_ok.emit(str(haps[0]))
        except Exception as e:
            self.failed.emit(f"构建异常：{e}")
