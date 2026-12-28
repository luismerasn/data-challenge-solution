"""
Gestor multiplataforma de servicios en segundo plano (stream, api, web, mcp).
Permite que 'make stream' (y futuros servicios) devuelvan el control inmediatamente
y que 'make stop' detenga todos los procesos limpiamente tanto en Linux como en Windows.
"""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
RUN_DIR = ROOT_DIR / ".run"

SERVICE_COMMANDS: dict[str, list[str]] = {
    "stream": [sys.executable, "-u", "-m", "src.stream.app"],
}


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        proc_stat = Path(f"/proc/{pid}/stat")
        if proc_stat.exists():
            try:
                content = proc_stat.read_text(encoding="utf-8")
                state_char = content.rsplit(")", 1)[1].split()[0]
                if state_char == "Z":
                    return False
            except Exception:
                pass
        return True


def _terminate_pid(pid: int) -> None:
    if not _is_pid_alive(pid):
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and _is_pid_alive(pid):
            time.sleep(0.1)
        if _is_pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def start_service(name: str) -> int:
    if name not in SERVICE_COMMANDS:
        print(f"Servicio desconocido: {name}")
        return 2

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    pid_file = RUN_DIR / f"{name}.pid"
    log_file = RUN_DIR / f"{name}.log"

    if pid_file.exists():
        try:
            existing_pid = int(pid_file.read_text(encoding="utf-8").strip())
        except ValueError:
            existing_pid = -1
        if _is_pid_alive(existing_pid):
            print(f"Servicio '{name}' ya esta en ejecucion (PID {existing_pid}).")
            return 0
        pid_file.unlink(missing_ok=True)

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"

    log_fh = open(log_file, "a", encoding="utf-8")
    try:
        popen_kwargs: dict = {
            "cwd": str(ROOT_DIR),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": log_fh,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = (
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
            )
        else:
            popen_kwargs["start_new_session"] = True

        proc = subprocess.Popen(SERVICE_COMMANDS[name], **popen_kwargs)
    finally:
        log_fh.close()

    pid_file.write_text(str(proc.pid), encoding="utf-8")
    time.sleep(0.8)

    if not _is_pid_alive(proc.pid):
        pid_file.unlink(missing_ok=True)
        print(f"Error al iniciar el servicio '{name}'. Revisa {log_file}:")
        if log_file.exists():
            tail = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
            for line in tail:
                print(f"  {line}")
        return 1

    print(f"Servicio '{name}' iniciado en segundo plano (PID {proc.pid}). Log: {log_file}")
    return 0


def stop_service(name: str) -> None:
    pid_file = RUN_DIR / f"{name}.pid"
    if not pid_file.exists():
        return
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except ValueError:
        pid = -1
    if pid > 0 and _is_pid_alive(pid):
        print(f"Deteniendo servicio '{name}' (PID {pid})...")
        _terminate_pid(pid)
    pid_file.unlink(missing_ok=True)


def stop_all() -> int:
    if not RUN_DIR.exists():
        print("No hay servicios en segundo plano activos.")
        return 0

    pid_files = sorted(RUN_DIR.glob("*.pid"))
    if not pid_files:
        print("No hay servicios en segundo plano activos.")
        return 0

    for pf in pid_files:
        stop_service(pf.stem)

    print("Servicios en segundo plano detenidos.")
    return 0


def status_all() -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    known = sorted(set(SERVICE_COMMANDS.keys()) | {p.stem for p in RUN_DIR.glob("*.pid")})
    for name in known:
        pid_file = RUN_DIR / f"{name}.pid"
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text(encoding="utf-8").strip())
            except ValueError:
                pid = -1
            alive = _is_pid_alive(pid)
            state_txt = f"ACTIVO (PID {pid})" if alive else f"INACTIVO (PID obsoleto {pid})"
        else:
            state_txt = "DETENIDO"
        print(f"  {name}: {state_txt}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Gestor de servicios en segundo plano")
    sub = parser.add_subparsers(dest="action", required=True)

    p_start = sub.add_parser("start", help="Inicia un servicio en segundo plano")
    p_start.add_argument("service", choices=sorted(SERVICE_COMMANDS.keys()))

    p_stop = sub.add_parser("stop", help="Detiene un servicio o todos")
    p_stop.add_argument("service", nargs="?", default=None)

    sub.add_parser("status", help="Muestra el estado de los servicios")

    args = parser.parse_args()
    if args.action == "start":
        return start_service(args.service)
    if args.action == "stop":
        if args.service:
            stop_service(args.service)
            return 0
        return stop_all()
    if args.action == "status":
        return status_all()
    return 1


if __name__ == "__main__":
    sys.exit(main())
