# IN-code 工程版

**为开发者打造的完整 IDE。**

IN-code 工程版（IN-code Pro）是一款 Windows 桌面编程 IDE。基于 PyQt6 + Python，面向**专业开发者**而非初学者。核心理念是：

> 左侧文件树浏览项目，中间多标签编辑代码，右侧 AI 实时辅助——像 VS Code 一样轻量，但更专注 AI 编程体验。

![平台](https://img.shields.io/badge/Windows-10%2B-blue)
![Python](https://img.shields.io/badge/Python-3.10%2B-green)
![License](https://img.shields.io/badge/License-MIT-orange)
![Release](https://img.shields.io/github/v/release/ITNeurn/IN-code-Pro)

## 特性

- **三栏 IDE 布局**
  - **左侧**：文件树（150–500px 可拖动），支持浏览目录、双击打开、右键新建/重命名/删除
  - **中间**：多标签编辑器（同时打开多个文件，关闭/拖动/切换）
  - **右侧**：AI 聊天栏（300–600px 可折叠）
- **AI 辅助**
  - 流式输出（逐字冒出来）
  - 回车发送 / Shift+Enter 换行
  - 自动附带当前文件作为上下文
  - 回答下方"引用到代码"按钮（自动提取 markdown 代码块）
- **首次启动向导**
  - 默认选中本地模型（GGUF）
  - 13 个可选模型，分 4 档：
    - 轻量 (1–2 GB)：Qwen2.5-Coder-1.5B / Qwen2.5-3B / Phi-3.5-Mini
    - 推荐档 (4–5 GB)：Qwen2.5-Coder-7B / DeepSeek-Coder-6.7B / Qwen2.5-7B / Llama-3.1-8B
    - 高质量 (9–14 GB)：Qwen2.5-Coder-14B / Qwen2.5-14B / DeepSeek-R1-Distill-Qwen-7B
    - **MoE 旗舰 (9–25 GB)**：Qwen2.5-MoE-A14B / DeepSeek-V2-Lite / Mixtral-8x7B
  - 自动扫描 `~/.incode_pro/models/` 已下载的 GGUF
- **强调色主题**
  - 6 个预设色板：靛蓝 / 紫 / 翡翠 / 琥珀 / 玫瑰 / 天蓝
  - 自定义颜色按钮（QColorDialog）
  - 实时切换，无需重启
- **独立更新器**
  - 升级时主程序退出，由 `updater.exe` 接管（下载、校验、备份、替换、重启）
  - 支持系统代理 + 5 条 GitHub 链路自动切换（直连 + 4 个镜像）

## 下载安装

**永久下载地址**（始终指向最新版本）：

| 文件 | 链接 |
| --- | --- |
| Windows zip | https://github.com/ITNeurn/IN-code-Pro/releases/latest/download/IN-code-Pro-win.zip |

解压后直接运行 `IN-code.exe`，无需安装。

> 软件首次启动会弹向导弹窗：选"云端 API"（填 DeepSeek API Key）或"本地模型"（下载 GGUF 到 `~/.incode_pro/models/`）。

## 从源码运行

```bash
git clone https://github.com/ITNeurn/IN-code-Pro.git
cd IN-code-Pro
pip install -r requirements.txt
python main.py
```

数据目录：`~/.incode_pro/`（独立于老版本 `~/.incode/`）。

## 从源码打包

```bash
pip install pyinstaller
python -m PyInstaller --noconfirm IN-code-quick.spec
# 输出在 dist/IN-code/
```

## 目录结构

```
IN-code-Pro/
├── main.py                 # 程序入口
├── config/settings.py      # 全局配置（数据目录 ~/.incode_pro/）
├── core/
│   ├── ai_client.py        # AI 客户端（云端 + 本地 llama.cpp）
│   ├── compiler.py          # 代码运行
│   ├── local_engine.py     # 内嵌 llama.cpp 引擎
│   ├── project.py           # 项目文件读写
│   └── updater*.py          # 独立更新器
├── ui/
│   ├── main_window.py        # 主窗口
│   ├── traditional_mode.py    # 三栏布局（文件树 + 多标签 + AI）
│   ├── first_run_wizard.py    # 首次启动向导
│   ├── widgets/
│   │   ├── file_tree.py       # 文件树侧栏
│   │   ├── tabbed_editor.py   # 多标签编辑器
│   │   ├── ai_chat_panel.py    # AI 聊天栏（流式输出）
│   │   └── code_editor.py      # 语法高亮编辑器
│   ├── pages/
│   │   └── theme_page.py       # 强调色选择
│   └── settings_dialog.py       # 设置对话框
├── IN-code-quick.spec           # PyInstaller 配置
└── requirements.txt
```

## 与老版 IN-code 的区别

| 维度 | IN-code（学习版） | IN-code 工程版 |
| --- | --- | --- |
| 定位 | 编程学习 | 完整 IDE |
| 界面 | 双模式（AI 模式 + 传统模式） | 单页三栏（文件树 + 多标签 + AI） |
| 模型 | 内置 4.7 GB GGUF | 首次启动选择下载 |
| 主题 | 沉浸光感（毛玻璃） | 强调色选择 |
| 数据目录 | `~/.incode/` | `~/.incode_pro/` |
| 安装包 | 4.4 GB 完整包 | 213 MB 增量包 |

## 许可证

[MIT](LICENSE)
