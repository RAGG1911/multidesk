from __future__ import annotations

import errno
import platform
import socket
import subprocess
import time
from typing import Callable

import paramiko
from pypsrp.client import Client as PSRPClient
import smbclient

from models import DeviceConfig


ProgressCallback = Callable[[int, int, float, float, str], None]


def test_ping(ip: str, timeout_sec: float = 1.5) -> tuple[bool, float | None, str]:
    """Acción 14: Prueba ICMP sin asumir que sin respuesta significa equipo apagado."""
    is_win = platform.system().lower().startswith("win")
    if is_win:
        cmd = ["ping", "-n", "1", "-w", str(int(timeout_sec * 1000)), ip]
    else:
        cmd = ["ping", "-c", "1", "-W", str(max(1, int(round(timeout_sec)))), ip]

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec + 1.5)
        ms = (time.perf_counter() - t0) * 1000.0
        if proc.returncode == 0:
            return True, round(ms, 2), f"Respuesta ICMP desde {ip} en {ms:.2f} ms (método: ping)"
        return (
            False,
            None,
            f"Sin respuesta ICMP desde {ip} (puede haber bloqueo de eco; no implica equipo apagado)",
        )
    except subprocess.TimeoutExpired:
        return False, None, f"Sin respuesta ICMP desde {ip} (tiempo agotado)"
    except Exception as exc:
        return False, None, f"Error ejecutando ping hacia {ip}: {exc}"


def test_tcp_port(ip: str, port: int, timeout_sec: float = 2.0) -> tuple[str, float | None, str]:
    """Acción 15: Distingue conexión TCP aceptada, rechazada o indeterminada/sin respuesta."""
    if not (1 <= int(port) <= 65535):
        raise ValueError("El puerto TCP debe estar entre 1 y 65535.")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_sec)
    t0 = time.perf_counter()
    try:
        err = sock.connect_ex((ip, int(port)))
        ms = (time.perf_counter() - t0) * 1000.0
        if err == 0:
            return "ACEPTADA", round(ms, 2), f"Puerto {ip}:{port} TCP ACEPTADO en {ms:.2f} ms"
        if err in (errno.ECONNREFUSED, 10061):
            return "RECHAZADA", round(ms, 2), f"Puerto {ip}:{port} TCP RECHAZADO (ningún servicio escuchando)"
        return "INDETERMINADA", None, f"Puerto {ip}:{port} TCP SIN RESPUESTA / INDETERMINADO (código {err})"
    except socket.timeout:
        return "INDETERMINADA", None, f"Puerto {ip}:{port} TCP SIN RESPUESTA (timeout {timeout_sec}s)"
    except Exception as exc:
        return "INDETERMINADA", None, f"Puerto {ip}:{port} resultado indeterminado: {exc}"
    finally:
        sock.close()


class BaseSession:
    def __init__(self, device: DeviceConfig) -> None:
        self.device = device
        self.active = False

    def connect(self) -> str:
        raise NotImplementedError

    def run_command(self, command: str, timeout: int = 15) -> tuple[int, str, str]:
        raise NotImplementedError

    def close(self) -> None:
        self.active = False


class LinuxSSHSession(BaseSession):
    """Sesión autenticada SSH + SFTP para Raspberry Pi 5 (Debian 13)."""

    def __init__(self, device: DeviceConfig) -> None:
        super().__init__(device)
        self.ssh: paramiko.SSHClient | None = None
        self.sftp: paramiko.SFTPClient | None = None

    def connect(self) -> str:
        if not self.device.password:
            raise ValueError("Debe ingresar la contraseña de sesión antes de conectar.")
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                hostname=self.device.ip,
                port=22,
                username=self.device.user,
                password=self.device.password,
                timeout=6.0,
                allow_agent=False,
                look_for_keys=False,
            )
            self.ssh = client
            self.sftp = client.open_sftp()
            rc, out, err = self.run_command("hostname && whoami")
            if rc != 0:
                raise RuntimeError(err or "No se pudo validar identidad remota.")
            self.active = True
            return f"Sesión SSH/SFTP autenticada en {self.device.ip}: {out.strip().replace(chr(10), ' / ')}"
        except paramiko.AuthenticationException as exc:
            client.close()
            raise PermissionError("Autenticación SSH rechazada: usuario o contraseña incorrectos.") from exc
        except (socket.timeout, OSError) as exc:
            client.close()
            raise ConnectionError(f"No se pudo establecer conexión TCP/SSH con {self.device.ip}:22 ({exc})") from exc

    def run_command(self, command: str, timeout: int = 15) -> tuple[int, str, str]:
        if not self.ssh:
            raise RuntimeError("No hay una sesión SSH activa.")
        _, stdout, stderr = self.ssh.exec_command(command, timeout=timeout)
        rc = stdout.channel.recv_exit_status()
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        return rc, out, err

    def close(self) -> None:
        try:
            if self.sftp:
                self.sftp.close()
        except Exception:
            pass
        try:
            if self.ssh:
                self.ssh.close()
        except Exception:
            pass
        self.sftp = None
        self.ssh = None
        self.active = False


class WindowsPSRPSession(BaseSession):
    """Sesión autenticada PSRP/WinRM (5985) + SMB (445) para BOSGAME-SRV."""

    def __init__(self, device: DeviceConfig) -> None:
        super().__init__(device)
        self.client: PSRPClient | None = None

    def connect(self) -> str:
        if not self.device.password:
            raise ValueError("Debe ingresar la contraseña de sesión antes de conectar.")
        try:
            # Configuración exacta del manual: puerto 5985, HTTP LAN (ssl=False), NTLM y encryption="always"
            client = PSRPClient(
                self.device.ip,
                username=self.device.user,
                password=self.device.password,
                port=5985,
                ssl=False,
                auth="ntlm",
                encryption="always",
                connection_timeout=8,
            )
            out, streams, had_errors = client.execute_ps("$env:COMPUTERNAME; whoami")
            if had_errors:
                err_msg = "; ".join(str(e) for e in streams.error)
                raise RuntimeError(err_msg or "Error PSRP al verificar sesión.")
            # Registrar sesión SMB en memoria para transferencias hacia \\IP\Laboratorio
            smbclient.register_session(
                self.device.ip,
                username=self.device.user,
                password=self.device.password,
                connection_timeout=6,
            )
            self.client = client
            self.active = True
            info = " / ".join(line.strip() for line in out.splitlines() if line.strip())
            return f"Sesión PSRP (5985) y SMB (445) autenticada en {self.device.ip}: {info}"
        except Exception as exc:
            msg = str(exc)
            if "401" in msg or "Unauthorized" in msg or "credentials" in msg.lower():
                raise PermissionError("Autenticación PSRP/WinRM rechazada: verifique usuario o clave.") from exc
            raise ConnectionError(f"Error conectando por PSRP/SMB a {self.device.ip}: {exc}") from exc

    def run_command(self, command: str, timeout: int = 20) -> tuple[int, str, str]:
        if not self.client:
            raise RuntimeError("No hay una sesión PSRP activa.")
        out, streams, had_errors = self.client.execute_ps(command)
        err = "\n".join(str(e) for e in streams.error) if streams.error else ""
        return (1 if had_errors else 0), out, err

    def close(self) -> None:
        try:
            smbclient.delete_session(self.device.ip)
        except Exception:
            pass
        self.client = None
        self.active = False


def create_session(device: DeviceConfig) -> BaseSession:
    if device.os_type.lower().startswith("win"):
        return WindowsPSRPSession(device)
    return LinuxSSHSession(device)