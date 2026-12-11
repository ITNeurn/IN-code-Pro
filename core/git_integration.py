"""Git 集成：状态检测、提交、推送"""
import subprocess
from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal


def _git(args, cwd, timeout=30):
    try:
        r = subprocess.run(
            ["git"] + args,
            cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except FileNotFoundError:
        return -1, "", "git 未安装"
    except Exception as e:
        return -1, "", str(e)


def is_git_repo(path: Path) -> bool:
    rc, _, _ = _git(["rev-parse", "--git-dir"], path)
    return rc == 0


def get_branch(path: Path) -> str:
    rc, out, _ = _git(["rev-parse", "--abbrev-ref", "HEAD"], path)
    return out if rc == 0 else ""


def get_remote_url(path: Path) -> str:
    rc, out, _ = _git(["remote", "get-url", "origin"], path)
    return out if rc == 0 else ""


def get_status(path: Path) -> tuple:
    """返回 (changed_files, untracked, ahead, behind)"""
    rc, out, _ = _git(["status", "--porcelain", "-b"], path)
    if rc != 0 or not out:
        return [], [], 0, 0
    lines = out.split("\n")
    branch_line = lines[0] if lines else ""
    ahead = 0
    behind = 0
    if "[ahead " in branch_line:
        try:
            ahead = int(branch_line.split("[ahead ")[1].split("]")[0].split(",")[0])
        except Exception:
            pass
    if "[behind " in branch_line:
        try:
            behind = int(branch_line.split("[behind ")[1].split("]")[0])
        except Exception:
            pass
    files = []
    untracked = []
    for line in lines[1:]:
        if not line.strip():
            continue
        code = line[:2]
        fname = line[3:]
        if code == "??":
            untracked.append(fname)
        else:
            files.append((code, fname))
    return files, untracked, ahead, behind


def commit(path: Path, message: str) -> tuple:
    """先 git add -A，再 commit。"""
    rc, out, err = _git(["add", "-A"], path)
    if rc != 0:
        return False, err or out
    rc, out, err = _git(["commit", "-m", message], path)
    return rc == 0, out or err


def push(path: Path) -> tuple:
    """推送当前分支到 origin 的同名分支。"""
    branch = get_branch(path)
    if not branch:
        return False, "无法获取当前分支名"
    rc, out, err = _git(["push", "-u", "origin", branch], path, timeout=120)
    return rc == 0, out or err


def add_all(path: Path) -> tuple:
    rc, out, err = _git(["add", "-A"], path)
    return rc == 0, out or err


class GitWorker(QObject):
    """后台线程执行 git 操作"""
    finished = pyqtSignal(bool, str)
    log = pyqtSignal(str)

    def __init__(self, root: Path):
        super().__init__()
        self.root = root
        self._mode = ""
        self._msg = ""

    def do_commit(self, message: str):
        self._mode = "commit"
        self._msg = message

    def do_push(self):
        self._mode = "push"

    def do_commit_and_push(self, message: str):
        self._mode = "commit_push"
        self._msg = message

    def run(self):
        if self._mode == "commit":
            self.log.emit("正在提交...")
            ok, out = commit(self.root, self._msg)
            self.finished.emit(ok, out)
        elif self._mode == "push":
            self.log.emit("正在推送...")
            ok, out = push(self.root)
            self.finished.emit(ok, out)
        elif self._mode == "commit_push":
            self.log.emit("正在提交...")
            ok, out = commit(self.root, self._msg)
            if not ok:
                self.finished.emit(False, out)
                return
            self.log.emit("正在推送...")
            ok2, out2 = push(self.root)
            self.finished.emit(ok2, out + "\n" + out2)
