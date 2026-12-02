"""Windows GUI + Silent Installer for ChemMat Studio (zero admin UAC required)."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable
import zipfile

APP_NAME = "ChemMat Studio"
APP_VERSION = "0.4.0"
ZIP_FILENAME = "ChemMatStudio-v0.4.0-win64-portable.zip"
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ChemMatStudio"


def default_install_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "ChemMatStudio"


def parse_installer_args(argv: list[str]) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "silent": False,
        "install_dir": None,
        "create_shortcuts": True,
        "register_uninstall": True,
        "launch_after": True,
    }
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--silent":
            opts["silent"] = True
        elif arg == "--no-shortcuts":
            opts["create_shortcuts"] = False
        elif arg == "--no-register":
            opts["register_uninstall"] = False
        elif arg == "--no-launch":
            opts["launch_after"] = False
        elif arg == "--install-dir" and i + 1 < len(argv):
            opts["install_dir"] = Path(argv[i + 1]).expanduser()
            i += 1
        elif arg.startswith("--install-dir="):
            opts["install_dir"] = Path(arg.split("=", 1)[1]).expanduser()
        i += 1
    return opts


def resolve_embedded_zip() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return (Path(getattr(sys, "_MEIPASS")).resolve() / ZIP_FILENAME).resolve()
    return (Path(__file__).resolve().parents[1] / "dist" / ZIP_FILENAME).resolve()


def _strip_portable_prefix(raw_name: str) -> str:
    norm = raw_name.replace("\\", "/").lstrip("/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm == "ChemMatStudio" or norm == "ChemMatStudio/":
        return ""
    if norm.startswith("ChemMatStudio/"):
        return norm[len("ChemMatStudio/"):]
    return norm


def _write_uninstaller_scripts(install_dir: Path) -> None:
    ps1_path = install_dir / "Uninstall-ChemMatStudio.ps1"
    ps1_content = f"""param(
    [switch]$RemoveData
)
$ErrorActionPreference = "SilentlyContinue"
$InstallDir = Split-Path -Parent $MyInvocation.MyCommand.Path

Get-Process -Name "ChemMatStudio" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400

$DesktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "ChemMat Studio.lnk"
$StartMenuLnk = Join-Path ([Environment]::GetFolderPath("Programs")) "ChemMat Studio.lnk"
Remove-Item -LiteralPath $DesktopLnk, $StartMenuLnk -Force -ErrorAction SilentlyContinue

Remove-Item -Path "HKCU:\\{UNINSTALL_REG_KEY}" -Force -ErrorAction SilentlyContinue

foreach ($item in @("_internal", "ChemMatStudio.exe", "README.txt", "install.log", "卸载 ChemMat Studio.bat")) {{
    $target = Join-Path $InstallDir $item
    if (Test-Path -LiteralPath $target) {{
        Remove-Item -LiteralPath $target -Recurse -Force -ErrorAction SilentlyContinue
    }}
}}

$BuiltinPlugin = Join-Path $InstallDir "plugins\\example_bet_isotherm.py"
if (Test-Path -LiteralPath $BuiltinPlugin) {{
    Remove-Item -LiteralPath $BuiltinPlugin -Force -ErrorAction SilentlyContinue
}}

if ($RemoveData) {{
    $DataDir = Join-Path $InstallDir "data"
    if (Test-Path -LiteralPath $DataDir) {{
        Remove-Item -LiteralPath $DataDir -Recurse -Force -ErrorAction SilentlyContinue
    }}
}}

Write-Host "ChemMat Studio has been uninstalled from: $InstallDir"
Write-Host "(Your data/ sample library and custom plugins/ were preserved unless -RemoveData was used.)"
"""
    ps1_path.write_text(ps1_content, encoding="utf-8-sig")

    bat_path = install_dir / "卸载 ChemMat Studio.bat"
    bat_content = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "echo 正在卸载 ChemMat Studio（保留本地 data\\ 样品库数据）...\r\n"
        "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"%~dp0Uninstall-ChemMatStudio.ps1\"\r\n"
        "echo 卸载完成。\r\n"
        "pause\r\n"
    )
    bat_path.write_text(bat_content, encoding="utf-8")


def extract_portable_zip(
    zip_path: Path,
    install_dir: Path,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> Path:
    if not zip_path.exists():
        raise FileNotFoundError(f"Installer payload not found: {zip_path}")

    install_root = install_dir.resolve()
    install_root.mkdir(parents=True, exist_ok=True)
    preserve_data_dir = (install_root / "data").exists()

    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.infolist()
        file_members = [m for m in members if not m.is_dir()]
        total = max(len(file_members), 1)
        done = 0

        for m in members:
            rel_str = _strip_portable_prefix(m.filename)
            if not rel_str:
                continue

            parts = [p for p in rel_str.split("/") if p]
            if not parts:
                continue
            if any(p == ".." or ":" in p for p in parts):
                raise ValueError(f"Unsafe archive member path rejected: {m.filename}")

            target = (install_root / Path(*parts)).resolve()
            if target != install_root and install_root not in target.parents:
                raise ValueError(f"Archive path escapes install directory: {m.filename}")

            if m.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            # Never clobber existing local user sample library data/ on upgrade/reinstall
            if preserve_data_dir and parts[0].lower() == "data":
                done += 1
                if progress_cb is not None:
                    progress_cb(done, total, rel_str)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(m, "r") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 256)

            done += 1
            if progress_cb is not None and (done % 15 == 0 or done == total):
                progress_cb(done, total, rel_str)

    _write_uninstaller_scripts(install_root)
    exe_path = install_root / "ChemMatStudio.exe"
    if not exe_path.exists():
        raise RuntimeError(f"ChemMatStudio.exe missing after extraction in {install_root}")
    return exe_path


def create_windows_shortcut(
    lnk_path: Path,
    target_path: Path,
    working_dir: Path,
    description: str,
    icon_path: Path | None = None,
) -> None:
    if sys.platform != "win32":
        return
    lnk_path.parent.mkdir(parents=True, exist_ok=True)

    def _ps_quote(p: str) -> str:
        return "'" + p.replace("'", "''") + "'"

    icon_loc = str(icon_path or target_path)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut({_ps_quote(str(lnk_path))}); "
        f"$sc.TargetPath = {_ps_quote(str(target_path))}; "
        f"$sc.WorkingDirectory = {_ps_quote(str(working_dir))}; "
        f"$sc.Description = {_ps_quote(description)}; "
        f"$sc.IconLocation = {_ps_quote(icon_loc)}; "
        "$sc.Save()"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
        check=True,
        creationflags=creationflags,
    )


def register_per_user_uninstaller(install_dir: Path, exe_path: Path) -> None:
    if sys.platform != "win32":
        return
    import winreg

    ps1 = install_dir / "Uninstall-ChemMatStudio.ps1"
    uninstall_cmd = f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{ps1}"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, f"{APP_NAME} v{APP_VERSION}")
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "ChemMat Studio Open Source")
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(exe_path))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, uninstall_cmd)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def _create_default_shortcuts(exe_path: Path, install_dir: Path) -> None:
    if sys.platform != "win32":
        return
    ps_cmd = (
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$p=[Environment]::GetFolderPath('Programs');"
        "Write-Output \"$d|$p\""
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    out = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
        text=True,
        creationflags=creationflags,
    ).strip()
    desktop_dir, programs_dir = out.split("|", 1)
    create_windows_shortcut(
        Path(desktop_dir) / "ChemMat Studio.lnk",
        exe_path,
        install_dir,
        "ChemMat Studio — 一站式化材实验数据处理与纯白底论文出图工作台",
        exe_path,
    )
    create_windows_shortcut(
        Path(programs_dir) / "ChemMat Studio" / "ChemMat Studio.lnk",
        exe_path,
        install_dir,
        "ChemMat Studio — 一站式化材实验数据处理与纯白底论文出图工作台",
        exe_path,
    )


def run_silent_install(opts: dict[str, Any]) -> int:
    zip_path = resolve_embedded_zip()
    install_dir = (opts["install_dir"] or default_install_dir()).resolve()
    exe_path = extract_portable_zip(zip_path, install_dir)
    if opts["create_shortcuts"]:
        _create_default_shortcuts(exe_path, install_dir)
    if opts["register_uninstall"]:
        register_per_user_uninstaller(install_dir, exe_path)
    (install_dir / "install.log").write_text(
        f"Installed {APP_NAME} v{APP_VERSION} at {exe_path}\n", encoding="utf-8"
    )
    if opts["launch_after"]:
        subprocess.Popen([str(exe_path)], cwd=str(install_dir))
    if sys.stdout is not None:
        print(f"INSTALLED_OK={exe_path}")
    return 0


def run_gui_install() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = tk.Tk()
    root.title(f"{APP_NAME} v{APP_VERSION} 安装向导")
    root.geometry("580x420")
    root.resizable(False, False)
    root.configure(bg="#0a1619")

    # Center on screen
    root.update_idletasks()
    x = max(0, (root.winfo_screenwidth() - 580) // 2)
    y = max(0, (root.winfo_screenheight() - 420) // 2)
    root.geometry(f"580x420+{x}+{y}")

    try:
        ico = Path(__file__).resolve().parent / "chemmat.ico"
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            frozen_ico = Path(getattr(sys, "_MEIPASS")) / "chemmat.ico"
            if frozen_ico.exists():
                ico = frozen_ico
        if ico.exists():
            root.iconbitmap(default=str(ico))
    except Exception:
        pass

    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("Teal.Horizontal.TProgressbar", troughcolor="#11262b", background="#2dd4bf", bordercolor="#1b3a40")

    header = tk.Frame(root, bg="#0e2226", pady=16, padx=22)
    header.pack(fill="x")
    tk.Label(
        header,
        text=f"{APP_NAME}  v{APP_VERSION}",
        font=("Microsoft YaHei UI", 16, "bold"),
        fg="#5eead4",
        bg="#0e2226",
        anchor="w",
    ).pack(fill="x")
    tk.Label(
        header,
        text="一站式化材实验数据处理与纯白底论文出图工作台（免管理员权限 · 纯本地运行）",
        font=("Microsoft YaHei UI", 9),
        fg="#a6c3be",
        bg="#0e2226",
        anchor="w",
        pady=3,
    ).pack(fill="x")

    body = tk.Frame(root, bg="#0a1619", padx=24, pady=18)
    body.pack(fill="both", expand=True)

    tk.Label(
        body,
        text="安装目标目录（本地数据 data\\ 与插件 plugins\\ 将保留在同一目录）",
        font=("Microsoft YaHei UI", 9, "bold"),
        fg="#e2f3ef",
        bg="#0a1619",
        anchor="w",
    ).pack(fill="x")

    path_row = tk.Frame(body, bg="#0a1619", pady=8)
    path_row.pack(fill="x")
    install_var = tk.StringVar(value=str(default_install_dir()))
    path_entry = tk.Entry(
        path_row,
        textvariable=install_var,
        font=("Consolas", 10),
        bg="#10252a",
        fg="#e8f4f1",
        insertbackground="#5eead4",
        relief="flat",
        highlightthickness=1,
        highlightbackground="#21464d",
        highlightcolor="#2dd4bf",
    )
    path_entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))

    def _browse() -> None:
        chosen = filedialog.askdirectory(initialdir=install_var.get(), title="选择 ChemMat Studio 安装目录")
        if chosen:
            p = Path(chosen)
            if p.name.lower() != "chemmatstudio":
                p = p / "ChemMatStudio"
            install_var.set(str(p))

    browse_btn = tk.Button(
        path_row,
        text="浏览...",
        command=_browse,
        font=("Microsoft YaHei UI", 9),
        bg="#153238",
        fg="#e2f3ef",
        activebackground="#1d444c",
        activeforeground="#ffffff",
        relief="flat",
        padx=14,
        pady=5,
        cursor="hand2",
    )
    browse_btn.pack(side="right")

    desktop_var = tk.BooleanVar(value=True)
    start_var = tk.BooleanVar(value=True)
    launch_var = tk.BooleanVar(value=True)

    opts_frame = tk.Frame(body, bg="#0a1619", pady=8)
    opts_frame.pack(fill="x")
    for text, var in (
        ("创建桌面快捷方式 (Desktop Shortcut)", desktop_var),
        ("创建开始菜单快捷方式并注册「设置 → 应用」卸载项", start_var),
        ("安装完成后立即启动 ChemMat Studio", launch_var),
    ):
        tk.Checkbutton(
            opts_frame,
            text=text,
            variable=var,
            font=("Microsoft YaHei UI", 9),
            fg="#cde2de",
            bg="#0a1619",
            selectcolor="#10252a",
            activebackground="#0a1619",
            activeforeground="#ffffff",
            anchor="w",
        ).pack(fill="x", pady=2)

    status_var = tk.StringVar(value="准备就绪：点击「开始安装」即可解压并配置工作台。")
    tk.Label(
        body,
        textvariable=status_var,
        font=("Microsoft YaHei UI", 9),
        fg="#8fb0aa",
        bg="#0a1619",
        anchor="w",
    ).pack(fill="x", pady=(12, 4))

    pbar = ttk.Progressbar(body, style="Teal.Horizontal.TProgressbar", mode="determinate", maximum=100)
    pbar.pack(fill="x", pady=(0, 14))

    btn_row = tk.Frame(body, bg="#0a1619")
    btn_row.pack(fill="x", side="bottom")

    installing = {"active": False}
    events: queue.Queue[tuple[str, Any]] = queue.Queue()

    def _on_cancel() -> None:
        if not installing["active"]:
            root.destroy()

    cancel_btn = tk.Button(
        btn_row,
        text="取消",
        command=_on_cancel,
        font=("Microsoft YaHei UI", 9),
        bg="#153238",
        fg="#cde2de",
        relief="flat",
        padx=18,
        pady=7,
    )
    cancel_btn.pack(side="right", padx=(8, 0))

    install_btn = tk.Button(
        btn_row,
        text="开始安装",
        font=("Microsoft YaHei UI", 10, "bold"),
        bg="#14b8a6",
        fg="#042420",
        activebackground="#2dd4bf",
        activeforeground="#042420",
        relief="flat",
        padx=22,
        pady=7,
        cursor="hand2",
    )
    install_btn.pack(side="right")

    def _worker(target_dir: Path, mk_desktop: bool, mk_start: bool, launch_now: bool) -> None:
        try:
            zip_path = resolve_embedded_zip()

            def _cb(done: int, total: int, name: str) -> None:
                pct = int(min(94, (done / max(total, 1)) * 94))
                events.put(("progress", (pct, f"正在解压 ({done}/{total})：{name[:48]}")))

            exe_path = extract_portable_zip(zip_path, target_dir, progress_cb=_cb)
            events.put(("progress", (96, "正在配置快捷方式与卸载信息...")))

            if sys.platform == "win32" and (mk_desktop or mk_start):
                ps_cmd = (
                    "$d=[Environment]::GetFolderPath('Desktop');"
                    "$p=[Environment]::GetFolderPath('Programs');"
                    "Write-Output \"$d|$p\""
                )
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                out = subprocess.check_output(
                    ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                    text=True,
                    creationflags=creationflags,
                ).strip()
                desktop_dir, programs_dir = out.split("|", 1)
                if mk_desktop:
                    create_windows_shortcut(
                        Path(desktop_dir) / "ChemMat Studio.lnk",
                        exe_path,
                        target_dir,
                        "ChemMat Studio — 一站式化材实验数据处理与纯白底论文出图工作台",
                        exe_path,
                    )
                if mk_start:
                    create_windows_shortcut(
                        Path(programs_dir) / "ChemMat Studio" / "ChemMat Studio.lnk",
                        exe_path,
                        target_dir,
                        "ChemMat Studio — 一站式化材实验数据处理与纯白底论文出图工作台",
                        exe_path,
                    )
            if mk_start:
                register_per_user_uninstaller(target_dir, exe_path)

            (target_dir / "install.log").write_text(
                f"Installed {APP_NAME} v{APP_VERSION} at {exe_path}\n", encoding="utf-8"
            )
            events.put(("done", (exe_path, launch_now)))
        except Exception as exc:
            events.put(("error", str(exc)))

    def _poll_events() -> None:
        try:
            while True:
                kind, payload = events.get_nowait()
                if kind == "progress":
                    pct, msg = payload
                    pbar["value"] = pct
                    status_var.set(msg)
                elif kind == "done":
                    exe_path, launch_now = payload
                    pbar["value"] = 100
                    status_var.set(f"安装完成！位置：{exe_path}")
                    installing["active"] = False
                    if launch_now:
                        subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
                    messagebox.showinfo(
                        "安装完成",
                        f"{APP_NAME} v{APP_VERSION} 已成功安装到：\n{exe_path.parent}\n\n"
                        + ("工作台正在后台启动，稍候将自动打开浏览器。" if launch_now else "可双击桌面快捷方式或 ChemMatStudio.exe 启动。"),
                    )
                    root.destroy()
                    return
                elif kind == "error":
                    installing["active"] = False
                    install_btn.config(state="normal")
                    browse_btn.config(state="normal")
                    cancel_btn.config(state="normal")
                    status_var.set("安装失败，请检查目标目录权限。")
                    messagebox.showerror("安装失败", f"安装过程中发生错误：\n{payload}")
                    return
        except queue.Empty:
            pass
        if installing["active"]:
            root.after(80, _poll_events)

    def _start() -> None:
        raw_dir = install_var.get().strip()
        if not raw_dir:
            messagebox.showwarning("路径为空", "请先选择安装目录。")
            return
        target_dir = Path(raw_dir).expanduser().resolve()
        installing["active"] = True
        install_btn.config(state="disabled")
        browse_btn.config(state="disabled")
        cancel_btn.config(state="disabled")
        pbar["value"] = 2
        status_var.set("正在准备安装包载荷...")
        threading.Thread(
            target=_worker,
            args=(target_dir, desktop_var.get(), start_var.get(), launch_var.get()),
            daemon=True,
        ).start()
        root.after(80, _poll_events)

    install_btn.config(command=_start)
    root.mainloop()
    return 0


def main() -> int:
    opts = parse_installer_args(sys.argv[1:])
    if opts["silent"]:
        return run_silent_install(opts)
    return run_gui_install()


if __name__ == "__main__":
    raise SystemExit(main())
