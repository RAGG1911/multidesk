from __future__ import annotations

import base64
import csv
import hashlib
import json
import os
import posixpath
import shutil
import stat
import time
import uuid
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable

import smbclient

from connectors import (
    BaseSession,
    LinuxSSHSession,
    WindowsPSRPSession,
    test_ping,
    test_tcp_port,
)
from models import (
    DeviceConfig,
    OperationResult,
    StudentIdentity,
    validate_identifier,
    validate_service_name,
)


TransferHook = Callable[[dict[str, Any]], None]

SUBFOLDERS = [
    "Archivos",
    "Respaldos",
    "Restaurados",
    "Evidencias",
    "Informes",
    "Temporales",
]

SAFE_SUBNAME_RE = __import__("re").compile(r"^[A-Za-z0-9_.-]{1,80}$")


def sha256_local_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class LabActionsEngine:
    """Implementa las acciones 1 a 31"""

    def __init__(self, base_local_dir: Path = Path("multidesk_data")) -> None:
        self.session_id = f"SES-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        self.base_local = base_local_dir
        self.base_local.mkdir(parents=True, exist_ok=True)
        self.pending_queue_file = self.base_local / "pending_sync.json"
        self.local_history_csv = self.base_local / "actividad_local.csv"
        self.local_log_file = self.base_local / f"multidesk_{self.session_id}.log"
        self.student = StudentIdentity()
        self.sessions: dict[str, BaseSession] = {}
        self.results_log: list[OperationResult] = []

    def _new_op_id(self) -> str:
        return f"OP-{uuid.uuid4().hex[:8].upper()}"

    def local_student_dir(self) -> Path:
        ident = validate_identifier(self.student.identifier)
        root = self.base_local / ident
        for sub in SUBFOLDERS + ["Recuperados"]:
            (root / sub).mkdir(parents=True, exist_ok=True)
        return root

    def _record(self, res: OperationResult, session: BaseSession | None = None) -> OperationResult:
        self.results_log.append(res)
        self._append_local_files(res)
        if session and session.active and self.student.is_valid():
            try:
                self._append_remote_history(session, res)
            except Exception as exc:
                res.evidence_ref = f"PENDIENTE_SYNC ({exc})"
                self._enqueue_pending(res)
        elif self.student.is_valid() and res.device_name not in ("LOCAL", "TODOS"):
            res.evidence_ref = "PENDIENTE_SYNC (sin sesión remota activa)"
            self._enqueue_pending(res)
        return res

    def _append_local_files(self, res: OperationResult) -> None:
        write_header = not self.local_history_csv.exists()
        with self.local_history_csv.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow([
                    "session_id", "operation_id", "timestamp", "student_id",
                    "device", "action_num", "action_name", "status",
                    "verified", "source", "destination", "summary", "error", "evidence_ref"
                ])
            writer.writerow([
                res.session_id, res.operation_id, res.timestamp, res.student_id,
                res.device_name, res.action_num, res.action_name, res.status,
                res.verified, res.source, res.destination, res.summary, res.error, res.evidence_ref
            ])

        with self.local_log_file.open("a", encoding="utf-8") as lf:
            lf.write(
                f"[{res.timestamp}] [{res.session_id}/{res.operation_id}] "
                f"EST={res.student_id} EQ={res.device_name} ACT={res.action_num}:{res.action_name} "
                f"ESTADO={res.status} VERIF={res.verified} | {res.summary}"
                + (f" | ERROR={res.error}" if res.error else "")
                + "\n"
            )

    def _enqueue_pending(self, res: OperationResult) -> None:
        items: list[dict[str, Any]] = []
        if self.pending_queue_file.exists():
            try:
                items = json.loads(self.pending_queue_file.read_text(encoding="utf-8"))
            except Exception:
                items = []
        if any(i.get("operation_id") == res.operation_id for i in items):
            return
        items.append({
            "session_id": res.session_id,
            "operation_id": res.operation_id,
            "timestamp": res.timestamp,
            "student_id": res.student_id,
            "device_name": res.device_name,
            "action_num": res.action_num,
            "action_name": res.action_name,
            "status": res.status,
            "verified": res.verified,
            "source": res.source,
            "destination": res.destination,
            "summary": res.summary,
            "error": res.error,
        })
        self.pending_queue_file.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")

    def _append_remote_history(self, session: BaseSession, res: OperationResult) -> None:
        ident = validate_identifier(self.student.identifier)
        row_values = [
            res.session_id, res.operation_id, res.timestamp, ident,
            res.device_name, str(res.action_num), res.action_name, res.status,
            str(res.verified), res.source, res.destination,
            res.summary.replace("\n", " "), res.error.replace("\n", " ")
        ]
        csv_line = ",".join('"' + v.replace('"', '""') + '"' for v in row_values)

        if isinstance(session, LinuxSSHSession) and session.sftp:
            remote_csv = f"/srv/laboratorio/{ident}/actividad.csv"
            try:
                session.sftp.stat(remote_csv)
                exists = True
            except FileNotFoundError:
                exists = False
            with session.sftp.open(remote_csv, "a") as rf:
                if not exists:
                    rf.write("session_id,operation_id,timestamp,student_id,device,action_num,action_name,status,verified,source,destination,summary,error\n")
                rf.write(csv_line + "\n")
            res.evidence_ref = remote_csv
        elif isinstance(session, WindowsPSRPSession):
            smb_csv = rf"\\{session.device.ip}\{session.device.smb_share}\{ident}\actividad.csv"
            exists = smbclient.path.exists(smb_csv)
            with smbclient.open_file(smb_csv, mode="a", encoding="utf-8") as wf:
                if not exists:
                    wf.write("session_id,operation_id,timestamp,student_id,device,action_num,action_name,status,verified,source,destination,summary,error\n")
                wf.write(csv_line + "\n")
            res.evidence_ref = smb_csv

    # ------------------------------------------------------------------
    # ACCIONES 6 y 7: Identificación y preparación de carpetas
    # ------------------------------------------------------------------
    def action_06_identify_student(self, full_name: str, group: str, identifier: str) -> OperationResult:
        t0 = time.perf_counter()
        ident = validate_identifier(identifier)
        if not full_name.strip() or not group.strip():
            raise ValueError("Nombre completo y grupo son obligatorios.")
        self.student = StudentIdentity(full_name=full_name.strip(), group=group.strip(), identifier=ident)
        st_dir = self.local_student_dir()
        id_file = st_dir / "identificacion.txt"
        content = (
            f"Nombre completo: {self.student.full_name}\n"
            f"Grupo: {self.student.group}\n"
            f"Identificador: {self.student.identifier}\n"
            f"Sesion: {self.session_id}\n"
            f"Fecha: {datetime.now().astimezone().isoformat()}\n"
        )
        id_file.write_text(content, encoding="utf-8")
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=ident,
                device_name="LOCAL",
                action_num=6,
                action_name="Identificar al estudiante",
                status="EXITO",
                verified=True,
                summary=f"Identidad registrada y guardada en {id_file}",
                destination=str(id_file),
                evidence_ref=str(id_file),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            )
        )

    def action_07_prepare_folders(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        ident = validate_identifier(self.student.identifier)
        id_text = (
            f"Nombre completo: {self.student.full_name}\n"
            f"Grupo: {self.student.group}\n"
            f"Identificador: {ident}\n"
            f"Sesion: {self.session_id}\n"
            f"Fecha: {datetime.now().astimezone().isoformat()}\n"
        )

        if isinstance(session, LinuxSSHSession) and session.sftp:
            base = f"/srv/laboratorio/{ident}"
            dirs = [base] + [f"{base}/{sub}" for sub in SUBFOLDERS]
            for d in dirs:
                try:
                    session.sftp.stat(d)
                except FileNotFoundError:
                    session.sftp.mkdir(d)
            remote_id = f"{base}/identificacion.txt"
            with session.sftp.open(remote_id, "w") as rf:
                rf.write(id_text)
            dest = base
        elif isinstance(session, WindowsPSRPSession):
            smb_base = rf"\\{session.device.ip}\{session.device.smb_share}\{ident}"
            smbclient.makedirs(smb_base, exist_ok=True)
            for sub in SUBFOLDERS:
                smbclient.makedirs(rf"{smb_base}\{sub}", exist_ok=True)
            remote_id = rf"{smb_base}\identificacion.txt"
            with smbclient.open_file(remote_id, mode="w", encoding="utf-8") as wf:
                wf.write(id_text)
            dest = rf"C:\Laboratorio\{ident}"
        else:
            raise RuntimeError("Sesión no válida para preparar carpetas.")

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=ident,
                device_name=session.device.name,
                action_num=7,
                action_name="Preparar carpeta del estudiante",
                status="EXITO",
                verified=True,
                summary=f"Estructura creada/verificada en {dest} con identificacion.txt",
                destination=dest,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    # ------------------------------------------------------------------
    # ACCIONES 2, 8, 9, 10, 11, 12: Monitoreo y Sistema
    # ------------------------------------------------------------------
    def action_08_system_info(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            cmd = (
                "python3 -c 'import platform, os, json; "
                "mem_kb=0\n"
                "with open(\"/proc/meminfo\") as f:\n"
                " for l in f:\n"
                "  if l.startswith(\"MemTotal:\"): mem_kb=int(l.split()[1])\n"
                "cpu=platform.processor() or \"ARM64\"\n"
                "with open(\"/proc/cpuinfo\") as f:\n"
                " for l in f:\n"
                "  if \"Model\" in l or \"model name\" in l: cpu=l.split(\":\",1)[1].strip(); break\n"
                "print(json.dumps({\"host\":platform.node(),\"os\":platform.system(),\"version\":platform.version(),"
                "\"arch\":platform.machine(),\"cpu\":cpu,\"ram_gb\":round(mem_kb/1048576,2)}))'"
            )
            _, out, _ = session.run_command(cmd)
            info = json.loads(out.strip())
        else:
            ps = (
                "$cs=Get-CimInstance Win32_ComputerSystem; "
                "$os=Get-CimInstance Win32_OperatingSystem; "
                "$cpu=Get-CimInstance Win32_Processor | Select-Object -First 1; "
                "[PSCustomObject]@{host=$cs.Name;os=$os.Caption;version=$os.Version;"
                "arch=$os.OSArchitecture;cpu=$cpu.Name;ram_gb=[math]::Round($cs.TotalPhysicalMemory/1GB,2)} | ConvertTo-Json -Compress"
            )
            _, out, _ = session.run_command(ps)
            info = json.loads(out.strip())

        summary = (
            f"Host: {info.get('host', 'No disponible')} | SO: {info.get('os', 'No disponible')} "
            f"({info.get('version', 'N/D')}) | Arq: {info.get('arch', 'N/D')} | "
            f"CPU: {info.get('cpu', 'N/D')} | RAM: {info.get('ram_gb', 'N/D')} GiB"
        )
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=8,
                action_name="Consultar información del equipo",
                status="EXITO",
                verified=True,
                summary=summary,
                data=info,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_09_cpu_usage(self, session: BaseSession, interval_sec: float = 1.0) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            cmd = (
                f"python3 -c 'import time\n"
                f"def r():\n"
                f" v=[int(x) for x in open(\"/proc/stat\").readline().split()[1:8]]\n"
                f" return sum(v), v[3]+v[4]\n"
                f"t1,i1=r(); time.sleep({interval_sec}); t2,i2=r()\n"
                f"pct=round((1-(i2-i1)/max(1,t2-t1))*100,2)\n"
                f"print(pct)'"
            )
            _, out, _ = session.run_command(cmd)
            cpu_pct = float(out.strip())
            note = "Medición diferencial de ticks en /proc/stat (actividad total de núcleos vs idle)."
        else:
            ps = (
                "$v=(Get-Counter '\\Processor(_Total)\\% Processor Time' -SampleInterval 1 -MaxSamples 1)"
                ".CounterSamples[0].CookedValue; [math]::Round($v,2)"
            )
            _, out, _ = session.run_command(ps)
            cpu_pct = float(out.strip().replace(",", "."))
            note = "Contador de rendimiento \\Processor(_Total)\\% Processor Time en intervalo de 1s."

        session.device.last_metrics["cpu_pct"] = cpu_pct
        session.device.last_metrics["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=9,
                action_name="Consultar uso de CPU",
                status="EXITO",
                verified=True,
                summary=f"CPU: {cpu_pct:.2f}% (intervalo {interval_sec}s) — {note}",
                data={"cpu_pct": cpu_pct, "note": note},
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_10_ram_usage(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            cmd = (
                "python3 -c 'import json; d={}\n"
                "for l in open(\"/proc/meminfo\"):\n"
                " k,v=l.split(\":\",1); d[k]=int(v.strip().split()[0])\n"
                "tot=round(d[\"MemTotal\"]/1024,1); avail=round(d.get(\"MemAvailable\",d[\"MemFree\"])/1024,1)\n"
                "used=round(tot-avail,1)\n"
                "print(json.dumps({\"total_mib\":tot,\"used_mib\":used,\"avail_mib\":avail}))'"
            )
            _, out, _ = session.run_command(cmd)
            ram = json.loads(out.strip())
            doc = "Fuente /proc/meminfo (MemAvailable: memoria libre + caché recuperable sin swap)."
        else:
            ps = (
                "$os=Get-CimInstance Win32_OperatingSystem; "
                "$tot=[math]::Round($os.TotalVisibleMemorySize/1024,1); "
                "$avail=[math]::Round($os.FreePhysicalMemory/1024,1); "
                "$used=[math]::Round($tot-$avail,1); "
                "[PSCustomObject]@{total_mib=$tot;used_mib=$used;avail_mib=$avail} | ConvertTo-Json -Compress"
            )
            _, out, _ = session.run_command(ps)
            ram = json.loads(out.strip())
            doc = "Fuente Win32_OperatingSystem (FreePhysicalMemory: RAM física libre inmediata)."

        session.device.last_metrics["ram"] = f"{ram['used_mib']}/{ram['total_mib']} MiB"
        session.device.last_metrics["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=10,
                action_name="Consultar uso de RAM",
                status="EXITO",
                verified=True,
                summary=f"RAM Total: {ram['total_mib']} MiB | Usada: {ram['used_mib']} MiB | Disponible: {ram['avail_mib']} MiB ({doc})",
                data=ram,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_11_storage_usage(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            cmd = (
                "python3 -c 'import shutil, json\n"
                "res=[]\n"
                "for p in [\"/\", \"/srv/laboratorio\"]:\n"
                " try:\n"
                "  u=shutil.disk_usage(p)\n"
                "  res.append({\"mount\":p,\"total_gib\":round(u.total/1073741824,2),"
                "\"used_gib\":round(u.used/1073741824,2),\"free_gib\":round(u.free/1073741824,2)})\n"
                " except Exception: pass\n"
                "print(json.dumps(res))'"
            )
            _, out, _ = session.run_command(cmd)
            disks = json.loads(out.strip())
        else:
            ps = (
                "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {"
                "[PSCustomObject]@{mount=$_.DeviceID;total_gib=[math]::Round($_.Size/1GB,2);"
                "used_gib=[math]::Round(($_.Size-$_.FreeSpace)/1GB,2);free_gib=[math]::Round($_.FreeSpace/1GB,2)}"
                "} | ConvertTo-Json -Compress"
            )
            _, out, _ = session.run_command(ps)
            parsed = json.loads(out.strip())
            disks = parsed if isinstance(parsed, list) else [parsed]

        txt = " | ".join(
            f"{d['mount']}: Total {d['total_gib']} GiB, Usado {d['used_gib']} GiB, Libre {d['free_gib']} GiB"
            for d in disks
        )
        session.device.last_metrics["disk"] = txt
        session.device.last_metrics["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=11,
                action_name="Consultar almacenamiento",
                status="EXITO",
                verified=True,
                summary=txt,
                data=disks,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_12_list_processes(self, session: BaseSession, limit: int = 20) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            _, out, _ = session.run_command(f"ps -eo pid,comm,%cpu,%mem --sort=-%cpu | head -n {limit + 1}")
        else:
            ps = (
                f"Get-Process | Sort-Object CPU -Descending | Select-Object -First {limit} "
                "Id,ProcessName,@{N='CPU_s';E={[math]::Round($_.CPU,2)}},@{N='RAM_MiB';E={[math]::Round($_.WorkingSet64/1MB,1)}} "
                "| Format-Table -AutoSize | Out-String"
            )
            _, out, _ = session.run_command(ps)

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=12,
                action_name="Consultar procesos",
                status="EXITO",
                verified=True,
                summary=f"Top {limit} procesos consultados en {session.device.name}",
                data=out.strip(),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    # ------------------------------------------------------------------
    # ACCIONES 13, 14, 15: Red y Diagnóstico
    # ------------------------------------------------------------------
    def action_13_network_config(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            cmd = (
                "ip -brief address; echo '---RUTAS---'; ip route; echo '---DNS---'; "
                "grep -E '^nameserver' /etc/resolv.conf || echo 'Sin DNS configurado'"
            )
            _, out, _ = session.run_command(cmd)
        else:
            ps = (
                "Get-NetIPConfiguration | ForEach-Object {"
                "$ip=($_.IPv4Address.IPAddress -join ', '); "
                "$pfx=($_.IPv4Address.PrefixLength -join ', '); "
                "$gw=if($_.IPv4DefaultGateway){$_.IPv4DefaultGateway.NextHop}else{'Sin gateway'}; "
                "$dns=if($_.DNSServer.ServerAddresses){$_.DNSServer.ServerAddresses -join ', '}else{'Sin DNS'}; "
                "\"Interfaz: $($_.InterfaceAlias) | MAC: $($_.NetAdapter.MacAddress) | IP: $ip/$pfx | GW: $gw | DNS: $dns\""
                "} | Out-String"
            )
            _, out, _ = session.run_command(ps)

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=13,
                action_name="Consultar configuración de red",
                status="EXITO",
                verified=True,
                summary=f"Configuración de interfaces obtenida en {session.device.name}",
                data=out.strip(),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_14_test_connectivity(self, target_ip: str, device_name: str = "LAN") -> OperationResult:
        t0 = time.perf_counter()
        ok, ms, msg = test_ping(target_ip)
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=device_name,
                action_num=14,
                action_name="Probar conectividad",
                status="EXITO" if ok else "ERROR",
                verified=True,
                summary=msg,
                data={"reachable": ok, "rtt_ms": ms},
                error="" if ok else msg,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            )
        )

    def action_15_check_tcp_port(self, target_ip: str, port: int, device_name: str = "LAN") -> OperationResult:
        t0 = time.perf_counter()
        state, ms, msg = test_tcp_port(target_ip, port)
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=device_name,
                action_num=15,
                action_name="Comprobar puerto TCP autorizado",
                status="EXITO" if state == "ACEPTADA" else "ERROR",
                verified=True,
                summary=msg,
                data={"state": state, "ms": ms, "port": port},
                error="" if state == "ACEPTADA" else msg,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            )
        )

    # ------------------------------------------------------------------
    # ACCIONES 16, 17, 18, 19: Servicios
    # ------------------------------------------------------------------
    def action_16_list_services(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession):
            cmd = (
                "for s in semestral-tcp.service ssh.service systemd-journald.service cron.service "
                "dbus.service NetworkManager.service systemd-udevd.service systemd-timesyncd.service "
                "avahi-daemon.service rsyslog.service; do "
                "st=$(systemctl is-active $s 2>/dev/null || true); "
                "printf '%-28s %s\\n' \"$s\" \"$st\"; done"
            )
            _, out, _ = session.run_command(cmd)
        else:
            ps = (
                "$names='SemestralTCP','WinRM','LanmanServer','LanmanWorkstation','Dnscache','Dhcp','EventLog','Schedule','W32Time','PlugPlay'; "
                "Get-Service -Name $names -ErrorAction SilentlyContinue | Select-Object Name,DisplayName,Status | Format-Table -AutoSize | Out-String"
            )
            _, out, _ = session.run_command(ps)

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=16,
                action_name="Consultar servicios",
                status="EXITO",
                verified=True,
                summary=f"Estado real de servicios principales en {session.device.name}",
                data=out.strip(),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def _service_control(self, session: BaseSession, action_num: int, op: str, service_name: str) -> OperationResult:
        t0 = time.perf_counter()
        svc = validate_service_name(service_name)
        allowed = {"SemestralTCP", "semestral-tcp.service", "semestral-tcp"}
        if svc not in allowed:
            raise PermissionError(
                f"Servicio '{svc}' no autorizado. Solo puede operar sobre el servicio de práctica (SemestralTCP / semestral-tcp.service)."
            )

        if isinstance(session, LinuxSSHSession):
            verb = {"start": "start", "stop": "stop", "restart": "restart"}[op]
            rc, out, err = session.run_command(f"sudo -n systemctl {verb} {svc} || systemctl {verb} {svc}")
            _, state_out, _ = session.run_command(f"systemctl is-active {svc} || true")
            final_state = state_out.strip()
            expected = "active" if op in ("start", "restart") else "inactive"
            verified = final_state == expected
        else:
            verb = {"start": "Start-Service", "stop": "Stop-Service", "restart": "Restart-Service"}[op]
            ps = f"{verb} -Name '{svc}' -ErrorAction Stop; (Get-Service -Name '{svc}').Status"
            rc, out, err = session.run_command(ps)
            final_state = out.strip().splitlines()[-1] if out.strip() else "Desconocido"
            expected = "Running" if op in ("start", "restart") else "Stopped"
            verified = final_state.lower() == expected.lower()

        label = {"start": "Iniciar servicio", "stop": "Detener servicio", "restart": "Reiniciar servicio"}[op]
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier or "SIN_ID",
                device_name=session.device.name,
                action_num=action_num,
                action_name=label,
                status="EXITO" if verified else "ERROR",
                verified=verified,
                summary=f"{label} '{svc}' -> estado comprobado: {final_state}",
                error="" if verified else (err or f"Estado obtenido: {final_state}"),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_17_start_service(self, session: BaseSession, service_name: str) -> OperationResult:
        return self._service_control(session, 17, "start", service_name)

    def action_18_stop_service(self, session: BaseSession, service_name: str) -> OperationResult:
        return self._service_control(session, 18, "stop", service_name)

    def action_19_restart_service(self, session: BaseSession, service_name: str) -> OperationResult:
        return self._service_control(session, 19, "restart", service_name)

    # ------------------------------------------------------------------
    # ACCIONES 20 a 28 y 31: Archivos, Transferencias, Respaldos y Ruta Revelada
    # ------------------------------------------------------------------
    def _resolve_linux_personal(self, rel_path: str = "") -> str:
        ident = validate_identifier(self.student.identifier)
        base = PurePosixPath(f"/srv/laboratorio/{ident}")
        clean_rel = rel_path.strip().lstrip("/")
        target = PurePosixPath(posixpath.normpath(str(base / clean_rel))) if clean_rel else base
        if target != base and base not in target.parents:
            raise PermissionError("Acceso denegado: intento de salir de la carpeta personal del estudiante.")
        return str(target)

    def _resolve_smb_personal(self, device: DeviceConfig, rel_path: str = "") -> str:
        ident = validate_identifier(self.student.identifier)
        base = PureWindowsPath(rf"\\{device.ip}\{device.smb_share}\{ident}")
        clean_rel = rel_path.strip().replace("/", "\\").lstrip("\\")
        if ".." in clean_rel.split("\\"):
            raise PermissionError("Acceso denegado: no se permiten secuencias '..' en la ruta.")
        return str(base / clean_rel) if clean_rel else str(base)

    def action_20_explore_folder(self, session: BaseSession, rel_path: str = "") -> OperationResult:
        t0 = time.perf_counter()
        entries: list[dict[str, Any]] = []
        if isinstance(session, LinuxSSHSession) and session.sftp:
            target = self._resolve_linux_personal(rel_path)
            for attr in session.sftp.listdir_attr(target):
                is_dir = stat.S_ISDIR(attr.st_mode or 0)
                entries.append({
                    "name": attr.filename,
                    "type": "DIR" if is_dir else "FILE",
                    "size": attr.st_size or 0,
                })
        elif isinstance(session, WindowsPSRPSession):
            target = self._resolve_smb_personal(session.device, rel_path)
            for item in smbclient.scandir(target):
                st = item.stat()
                entries.append({
                    "name": item.name,
                    "type": "DIR" if item.is_dir() else "FILE",
                    "size": st.st_size,
                })
        else:
            raise RuntimeError("Sesión no disponible.")

        entries.sort(key=lambda e: (e["type"] != "DIR", e["name"].lower()))
        lines = [f"[{e['type']}] {e['name']} ({e['size']} bytes)" for e in entries]
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=20,
                action_name="Explorar carpeta del estudiante",
                status="EXITO",
                verified=True,
                source=target,
                summary=f"{len(entries)} elementos en {target}",
                data="\n".join(lines) if lines else "(Carpeta vacía)",
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_21_create_subfolder(self, session: BaseSession, parent_rel: str, folder_name: str) -> OperationResult:
        t0 = time.perf_counter()
        clean_name = folder_name.strip()
        if not SAFE_SUBNAME_RE.match(clean_name) or clean_name in (".", ".."):
            raise ValueError("Nombre de subcarpeta inválido.")

        rel = f"{parent_rel.strip('/')}/{clean_name}".strip("/")
        if isinstance(session, LinuxSSHSession) and session.sftp:
            target = self._resolve_linux_personal(rel)
            try:
                session.sftp.stat(target)
                existed = True
            except FileNotFoundError:
                session.sftp.mkdir(target)
                existed = False
            session.sftp.stat(target)
        elif isinstance(session, WindowsPSRPSession):
            target = self._resolve_smb_personal(session.device, rel)
            existed = smbclient.path.exists(target)
            if not existed:
                smbclient.mkdir(target)
            if not smbclient.path.isdir(target):
                raise RuntimeError("No se pudo verificar la creación del directorio.")
        else:
            raise RuntimeError("Sesión no disponible.")

        msg = f"Subcarpeta ya existía (conservada): {target}" if existed else f"Subcarpeta creada y verificada: {target}"
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=21,
                action_name="Crear subcarpeta",
                status="EXITO",
                verified=True,
                destination=target,
                summary=msg,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def _remote_sha256(self, session: BaseSession, remote_path: str) -> str:
        if isinstance(session, LinuxSSHSession) and session.sftp:
            h = hashlib.sha256()
            with session.sftp.open(remote_path, "rb") as rf:
                while True:
                    chunk = rf.read(65536)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.hexdigest()
        h = hashlib.sha256()
        with smbclient.open_file(remote_path, mode="rb") as wf:
            while True:
                chunk = wf.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()

    def action_22_upload_file(
        self,
        session: BaseSession,
        local_file: Path,
        remote_rel_dir: str = "Archivos",
        overwrite: bool = False,
        on_progress: TransferHook | None = None,
    ) -> OperationResult:
        t_conn0 = time.perf_counter()
        if not local_file.is_file():
            raise FileNotFoundError(f"Archivo local no encontrado: {local_file}")

        total_size = local_file.stat().st_size
        src_hash = sha256_local_file(local_file)

        if isinstance(session, LinuxSSHSession) and session.sftp:
            dest_dir = self._resolve_linux_personal(remote_rel_dir)
            dest_path = f"{dest_dir}/{local_file.name}"
            try:
                session.sftp.stat(dest_path)
                if not overwrite:
                    raise FileExistsError(f"El archivo remoto ya existe: {dest_path}")
            except FileNotFoundError:
                pass
            open_remote = lambda: session.sftp.open(dest_path, "wb")
        elif isinstance(session, WindowsPSRPSession):
            dest_dir = self._resolve_smb_personal(session.device, remote_rel_dir)
            dest_path = rf"{dest_dir}\{local_file.name}"
            if smbclient.path.exists(dest_path) and not overwrite:
                raise FileExistsError(f"El archivo remoto ya existe: {dest_path}")
            open_remote = lambda: smbclient.open_file(dest_path, mode="wb")
        else:
            raise RuntimeError("Sesión no activa.")

        conn_sec = time.perf_counter() - t_conn0
        t_tx0 = time.perf_counter()
        win_t = t_tx0
        win_bytes = 0
        sent = 0

        with local_file.open("rb") as lf, open_remote() as rf:
            if total_size == 0 and on_progress:
                on_progress({
                    "file": local_file.name, "src": str(local_file), "dst": dest_path,
                    "total": 0, "sent": 0, "pct": 100.0, "cur_mib_s": 0.0,
                    "avg_mib_s": 0.0, "elapsed": 0.0, "eta": "0.0s", "state": "Transfiriendo (vacío)",
                })
            while True:
                chunk = lf.read(65536)
                if not chunk:
                    break
                rf.write(chunk)
                sent += len(chunk)
                win_bytes += len(chunk)
                now = time.perf_counter()
                elapsed = max(0.001, now - t_tx0)
                if now - win_t >= 0.25 or sent == total_size:
                    cur_speed = (win_bytes / 1048576.0) / max(0.001, now - win_t)
                    avg_speed = (sent / 1048576.0) / elapsed
                    rem = max(0, total_size - sent)
                    eta = f"{(rem / 1048576.0) / avg_speed:.1f}s" if avg_speed > 0 else "Calculando..."
                    pct = (sent / total_size * 100.0) if total_size > 0 else 100.0
                    if on_progress:
                        on_progress({
                            "file": local_file.name, "src": str(local_file), "dst": dest_path,
                            "total": total_size, "sent": sent, "pct": pct,
                            "cur_mib_s": round(cur_speed, 2), "avg_mib_s": round(avg_speed, 2),
                            "elapsed": round(elapsed, 2), "eta": eta, "state": "Transfiriendo",
                        })
                    win_t = now
                    win_bytes = 0

        tx_sec = time.perf_counter() - t_tx0
        t_ver0 = time.perf_counter()
        if on_progress:
            on_progress({
                "file": local_file.name, "src": str(local_file), "dst": dest_path,
                "total": total_size, "sent": sent, "pct": 100.0, "cur_mib_s": 0.0,
                "avg_mib_s": round((sent / 1048576.0) / max(0.001, tx_sec), 2),
                "elapsed": round(tx_sec, 2), "eta": "0.0s", "state": "Verificando SHA-256",
            })
        dst_hash = self._remote_sha256(session, dest_path)
        ver_sec = time.perf_counter() - t_ver0
        ok = (src_hash == dst_hash) and (sent == total_size)

        if on_progress:
            on_progress({
                "file": local_file.name, "src": str(local_file), "dst": dest_path,
                "total": total_size, "sent": sent, "pct": 100.0, "cur_mib_s": 0.0,
                "avg_mib_s": round((sent / 1048576.0) / max(0.001, tx_sec), 2),
                "elapsed": round(tx_sec, 2), "eta": "0.0s",
                "state": "Completado" if ok else "Error de integridad",
            })

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=22,
                action_name="Enviar archivo",
                status="EXITO" if ok else "ERROR",
                verified=ok,
                source=str(local_file),
                destination=dest_path,
                summary=(
                    f"{local_file.name} ({total_size} B) | Conexión: {conn_sec:.2f}s, "
                    f"Tx: {tx_sec:.2f}s, Verif: {ver_sec:.2f}s | SHA-256={'OK' if ok else 'FALLO'}"
                ),
                error="" if ok else f"Hash origen {src_hash} != destino {dst_hash}",
                elapsed_sec=round(conn_sec + tx_sec + ver_sec, 3),
            ),
            session=session,
        )

    def action_23_download_file(
        self,
        session: BaseSession,
        remote_rel_path: str,
        on_progress: TransferHook | None = None,
    ) -> OperationResult:
        t_conn0 = time.perf_counter()
        local_dir = self.local_student_dir() / "Recuperados"

        if isinstance(session, LinuxSSHSession) and session.sftp:
            remote_path = self._resolve_linux_personal(remote_rel_path)
            st = session.sftp.stat(remote_path)
            total_size = st.st_size or 0
            fname = PurePosixPath(remote_path).name
            open_remote = lambda: session.sftp.open(remote_path, "rb")
        elif isinstance(session, WindowsPSRPSession):
            remote_path = self._resolve_smb_personal(session.device, remote_rel_path)
            st = smbclient.stat(remote_path)
            total_size = st.st_size
            fname = PureWindowsPath(remote_path).name
            open_remote = lambda: smbclient.open_file(remote_path, mode="rb")
        else:
            raise RuntimeError("Sesión no activa.")

        final_local = local_dir / fname
        part_local = local_dir / f"{fname}.part"
        conn_sec = time.perf_counter() - t_conn0
        t_tx0 = time.perf_counter()
        win_t = t_tx0
        win_bytes = 0
        recvd = 0

        try:
            with open_remote() as rf, part_local.open("wb") as lf:
                while True:
                    chunk = rf.read(65536)
                    if not chunk:
                        break
                    lf.write(chunk)
                    recvd += len(chunk)
                    win_bytes += len(chunk)
                    now = time.perf_counter()
                    elapsed = max(0.001, now - t_tx0)
                    if now - win_t >= 0.25 or recvd == total_size:
                        cur_speed = (win_bytes / 1048576.0) / max(0.001, now - win_t)
                        avg_speed = (recvd / 1048576.0) / elapsed
                        rem = max(0, total_size - recvd)
                        eta = f"{(rem / 1048576.0) / avg_speed:.1f}s" if avg_speed > 0 else "Calculando..."
                        pct = (recvd / total_size * 100.0) if total_size > 0 else 100.0
                        if on_progress:
                            on_progress({
                                "file": fname, "src": remote_path, "dst": str(final_local),
                                "total": total_size, "sent": recvd, "pct": pct,
                                "cur_mib_s": round(cur_speed, 2), "avg_mib_s": round(avg_speed, 2),
                                "elapsed": round(elapsed, 2), "eta": eta, "state": "Descargando",
                            })
                        win_t = now
                        win_bytes = 0
        except Exception:
            if on_progress:
                on_progress({
                    "file": fname, "src": remote_path, "dst": str(part_local),
                    "total": total_size, "sent": recvd, "pct": 0.0, "cur_mib_s": 0.0,
                    "avg_mib_s": 0.0, "elapsed": 0.0, "eta": "-", "state": "Incompleto (.part conservado)",
                })
            raise

        tx_sec = time.perf_counter() - t_tx0
        t_ver0 = time.perf_counter()
        src_hash = self._remote_sha256(session, remote_path)
        dst_hash = sha256_local_file(part_local)
        ok = (src_hash == dst_hash) and (recvd == total_size)
        if ok:
            part_local.replace(final_local)
        ver_sec = time.perf_counter() - t_ver0

        if on_progress:
            on_progress({
                "file": fname, "src": remote_path, "dst": str(final_local if ok else part_local),
                "total": total_size, "sent": recvd, "pct": 100.0 if ok else 0.0,
                "cur_mib_s": 0.0, "avg_mib_s": round((recvd / 1048576.0) / max(0.001, tx_sec), 2),
                "elapsed": round(tx_sec, 2), "eta": "0.0s",
                "state": "Completado" if ok else "Error SHA-256",
            })

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=23,
                action_name="Descargar archivo",
                status="EXITO" if ok else "ERROR",
                verified=ok,
                source=remote_path,
                destination=str(final_local),
                summary=(
                    f"{fname} ({total_size} B) | Conexión: {conn_sec:.2f}s, "
                    f"Tx: {tx_sec:.2f}s, Verif: {ver_sec:.2f}s | SHA-256={'OK' if ok else 'FALLO'}"
                ),
                error="" if ok else "La suma SHA-256 local no coincide con el origen remoto.",
                elapsed_sec=round(conn_sec + tx_sec + ver_sec, 3),
            ),
            session=session,
        )

    def action_24_copy_remote_file(
        self, session: BaseSession, src_rel: str, dst_rel: str, overwrite: bool = False
    ) -> OperationResult:
        t0 = time.perf_counter()
        if isinstance(session, LinuxSSHSession) and session.sftp:
            src = self._resolve_linux_personal(src_rel)
            dst = self._resolve_linux_personal(dst_rel)
            try:
                session.sftp.stat(dst)
                if not overwrite:
                    raise FileExistsError(f"El destino ya existe: {dst}")
            except FileNotFoundError:
                pass
            with session.sftp.open(src, "rb") as f_in, session.sftp.open(dst, "wb") as f_out:
                while True:
                    chunk = f_in.read(65536)
                    if not chunk:
                        break
                    f_out.write(chunk)
        elif isinstance(session, WindowsPSRPSession):
            src = self._resolve_smb_personal(session.device, src_rel)
            dst = self._resolve_smb_personal(session.device, dst_rel)
            if smbclient.path.exists(dst) and not overwrite:
                raise FileExistsError(f"El destino ya existe: {dst}")
            smbclient.copyfile(src, dst)
        else:
            raise RuntimeError("Sesión no activa.")

        ok = self._remote_sha256(session, src) == self._remote_sha256(session, dst)
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=24,
                action_name="Copiar archivo",
                status="EXITO" if ok else "ERROR",
                verified=ok,
                source=src,
                destination=dst,
                summary=f"Copia verificada por SHA-256: {src} -> {dst}",
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_25_create_backup(self, session: BaseSession, folder_rel: str = "Archivos") -> OperationResult:
        t0 = time.perf_counter()
        clean = folder_rel.strip().strip("/\\")
        if clean.lower().startswith("respaldos"):
            raise ValueError("No se puede respaldar la carpeta Respaldos dentro de sí misma.")

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"respaldo_{clean.replace('/', '_')}_{ts}"
        manifest: list[dict[str, Any]] = []

        if isinstance(session, LinuxSSHSession) and session.sftp:
            src_dir = self._resolve_linux_personal(clean)
            bkp_dir = self._resolve_linux_personal(f"Respaldos/{backup_name}")
            session.sftp.mkdir(bkp_dir)
            for attr in session.sftp.listdir_attr(src_dir):
                if stat.S_ISREG(attr.st_mode or 0):
                    s_file = f"{src_dir}/{attr.filename}"
                    d_file = f"{bkp_dir}/{attr.filename}"
                    with session.sftp.open(s_file, "rb") as fin, session.sftp.open(d_file, "wb") as fout:
                        fout.write(fin.read())
                    manifest.append({
                        "file": attr.filename,
                        "size": attr.st_size,
                        "sha256": self._remote_sha256(session, d_file),
                    })
            man_path = f"{bkp_dir}/manifiesto.json"
            with session.sftp.open(man_path, "w") as mf:
                mf.write(json.dumps({"fecha": ts, "origen": src_dir, "archivos": manifest}, indent=2))
        elif isinstance(session, WindowsPSRPSession):
            src_dir = self._resolve_smb_personal(session.device, clean)
            bkp_dir = self._resolve_smb_personal(session.device, rf"Respaldos\{backup_name}")
            smbclient.makedirs(bkp_dir, exist_ok=True)
            for item in smbclient.scandir(src_dir):
                if item.is_file():
                    s_file = rf"{src_dir}\{item.name}"
                    d_file = rf"{bkp_dir}\{item.name}"
                    smbclient.copyfile(s_file, d_file)
                    manifest.append({
                        "file": item.name,
                        "size": item.stat().st_size,
                        "sha256": self._remote_sha256(session, d_file),
                    })
            man_path = rf"{bkp_dir}\manifiesto.json"
            with smbclient.open_file(man_path, mode="w", encoding="utf-8") as mf:
                mf.write(json.dumps({"fecha": ts, "origen": src_dir, "archivos": manifest}, indent=2))
        else:
            raise RuntimeError("Sesión no activa.")

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=25,
                action_name="Crear respaldo",
                status="EXITO",
                verified=True,
                source=src_dir,
                destination=bkp_dir,
                summary=f"Respaldo '{backup_name}' creado con {len(manifest)} archivos y manifiesto SHA-256.",
                data=manifest,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_26_restore_backup(self, session: BaseSession, backup_folder_name: str) -> OperationResult:
        t0 = time.perf_counter()
        clean_bkp = backup_folder_name.strip().strip("/\\")
        if not SAFE_SUBNAME_RE.match(clean_bkp):
            raise ValueError("Nombre de carpeta de respaldo inválido.")

        verified_count = 0
        if isinstance(session, LinuxSSHSession) and session.sftp:
            bkp_dir = self._resolve_linux_personal(f"Respaldos/{clean_bkp}")
            rest_dir = self._resolve_linux_personal(f"Restaurados/{clean_bkp}")
            try:
                session.sftp.stat(rest_dir)
            except FileNotFoundError:
                session.sftp.mkdir(rest_dir)
            with session.sftp.open(f"{bkp_dir}/manifiesto.json", "r") as mf:
                manifest = json.loads(mf.read().decode("utf-8"))
            for item in manifest.get("archivos", []):
                fname = item["file"]
                s_file = f"{bkp_dir}/{fname}"
                d_file = f"{rest_dir}/{fname}"
                with session.sftp.open(s_file, "rb") as fin, session.sftp.open(d_file, "wb") as fout:
                    fout.write(fin.read())
                if self._remote_sha256(session, d_file) == item["sha256"]:
                    verified_count += 1
        elif isinstance(session, WindowsPSRPSession):
            bkp_dir = self._resolve_smb_personal(session.device, rf"Respaldos\{clean_bkp}")
            rest_dir = self._resolve_smb_personal(session.device, rf"Restaurados\{clean_bkp}")
            smbclient.makedirs(rest_dir, exist_ok=True)
            with smbclient.open_file(rf"{bkp_dir}\manifiesto.json", mode="r", encoding="utf-8") as mf:
                manifest = json.loads(mf.read())
            for item in manifest.get("archivos", []):
                fname = item["file"]
                s_file = rf"{bkp_dir}\{fname}"
                d_file = rf"{rest_dir}\{fname}"
                smbclient.copyfile(s_file, d_file)
                if self._remote_sha256(session, d_file) == item["sha256"]:
                    verified_count += 1
        else:
            raise RuntimeError("Sesión no activa.")

        total = len(manifest.get("archivos", []))
        ok = verified_count == total
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=26,
                action_name="Restaurar respaldo",
                status="EXITO" if ok else "ERROR",
                verified=ok,
                source=bkp_dir,
                destination=rest_dir,
                summary=f"Restaurados {verified_count}/{total} archivos en {rest_dir} con SHA-256 verificado.",
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_27_analyze_temp(self, session: BaseSession) -> OperationResult:
        t0 = time.perf_counter()
        candidates: list[dict[str, Any]] = []
        if isinstance(session, LinuxSSHSession) and session.sftp:
            temp_dir = self._resolve_linux_personal("Temporales")
            for attr in session.sftp.listdir_attr(temp_dir):
                if stat.S_ISREG(attr.st_mode or 0):
                    candidates.append({"name": attr.filename, "size": attr.st_size or 0})
        elif isinstance(session, WindowsPSRPSession):
            temp_dir = self._resolve_smb_personal(session.device, "Temporales")
            for item in smbclient.scandir(temp_dir):
                if item.is_file():
                    candidates.append({"name": item.name, "size": item.stat().st_size})
        else:
            raise RuntimeError("Sesión no activa.")

        total_bytes = sum(c["size"] for c in candidates)
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=27,
                action_name="Analizar temporales de práctica",
                status="EXITO",
                verified=True,
                source=temp_dir,
                summary=f"{len(candidates)} candidatos en Temporales ({total_bytes} bytes totales, sin modificaciones).",
                data=candidates,
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    def action_28_clean_temp(self, session: BaseSession, filenames: list[str]) -> OperationResult:
        t0 = time.perf_counter()
        freed = 0
        deleted = 0
        failed: list[str] = []

        for raw_name in filenames:
            name = raw_name.strip()
            if not SAFE_SUBNAME_RE.match(name) or name in (".", ".."):
                failed.append(f"{name} (nombre inválido)")
                continue
            try:
                if isinstance(session, LinuxSSHSession) and session.sftp:
                    target = self._resolve_linux_personal(f"Temporales/{name}")
                    sz = session.sftp.stat(target).st_size or 0
                    session.sftp.remove(target)
                    freed += sz
                    deleted += 1
                elif isinstance(session, WindowsPSRPSession):
                    target = self._resolve_smb_personal(session.device, rf"Temporales\{name}")
                    sz = smbclient.stat(target).st_size
                    smbclient.remove(target)
                    freed += sz
                    deleted += 1
            except Exception as exc:
                failed.append(f"{name}: {exc}")

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=28,
                action_name="Limpiar temporales seleccionados",
                status="EXITO" if not failed else "ERROR",
                verified=True,
                summary=f"Eliminados: {deleted} archivos | Espacio liberado: {freed} bytes | Fallidos: {len(failed)}",
                error="; ".join(failed),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            ),
            session=session,
        )

    # ------------------------------------------------------------------
    # ACCIÓN 31: Recuperar archivo desde ruta revelada en BOSGAME-SRV
    # ------------------------------------------------------------------
    def _to_bosgame_smb_path(self, device: DeviceConfig, revealed_folder: str) -> str:
        raw = revealed_folder.strip()
        if not raw:
            raise ValueError("Debe ingresar la ruta revelada por el docente.")
        if raw.startswith("\\\\"):
            return raw.rstrip("\\")
        # Ejemplo: C:\Laboratorio\Evaluacion Semestral\Turno1 -> \\192.168.10.223\Laboratorio\Evaluacion Semestral\Turno1
        win_p = PureWindowsPath(raw)
        parts = win_p.parts
        if len(parts) >= 2 and parts[1].lower() == "laboratorio":
            sub = "\\".join(parts[2:])
            base = rf"\\{device.ip}\{device.smb_share}"
            return rf"{base}\{sub}" if sub else base
        # Si ya viene relativo al recurso compartido (ej. Evaluacion Semestral\Carpeta)
        clean_rel = raw.replace("/", "\\").lstrip("\\")
        return rf"\\{device.ip}\{device.smb_share}\{clean_rel}"

    def action_31_list_revealed_folder(self, session: BaseSession, revealed_folder: str) -> list[str]:
        if not isinstance(session, WindowsPSRPSession):
            raise PermissionError("La acción 31 solo está autorizada en BOSGAME-SRV (Windows).")
        smb_dir = self._to_bosgame_smb_path(session.device, revealed_folder)
        if not smbclient.path.isdir(smb_dir):
            raise FileNotFoundError(f"La carpeta revelada no existe o no es accesible: {smb_dir}")
        return [item.name for item in smbclient.scandir(smb_dir) if item.is_file()]

    def action_31_recover_revealed_file(
        self,
        session: BaseSession,
        revealed_folder: str,
        filename: str,
        on_progress: TransferHook | None = None,
    ) -> OperationResult:
        t_conn0 = time.perf_counter()
        if not isinstance(session, WindowsPSRPSession):
            raise PermissionError("La acción 31 solo está autorizada en BOSGAME-SRV (Windows).")

        smb_dir = self._to_bosgame_smb_path(session.device, revealed_folder)
        clean_file = filename.strip()
        if not clean_file or "\\" in clean_file or "/" in clean_file or ".." in clean_file:
            raise ValueError("Nombre de archivo inválido.")

        remote_file = rf"{smb_dir}\{clean_file}"
        if not smbclient.path.isfile(remote_file):
            raise FileNotFoundError(f"El archivo indicado no existe en BOSGAME-SRV: {remote_file}")

        total_size = smbclient.stat(remote_file).st_size
        local_dest = self.local_student_dir() / "Recuperados" / clean_file
        part_dest = self.local_student_dir() / "Recuperados" / f"{clean_file}.part"

        conn_sec = time.perf_counter() - t_conn0
        t_tx0 = time.perf_counter()
        recvd = 0

        with smbclient.open_file(remote_file, mode="rb") as rf, part_dest.open("wb") as lf:
            while True:
                chunk = rf.read(65536)
                if not chunk:
                    break
                lf.write(chunk)
                recvd += len(chunk)
                if on_progress:
                    elapsed = max(0.001, time.perf_counter() - t_tx0)
                    avg = (recvd / 1048576.0) / elapsed
                    pct = (recvd / total_size * 100.0) if total_size > 0 else 100.0
                    on_progress({
                        "file": clean_file, "src": remote_file, "dst": str(local_dest),
                        "total": total_size, "sent": recvd, "pct": pct,
                        "cur_mib_s": round(avg, 2), "avg_mib_s": round(avg, 2),
                        "elapsed": round(elapsed, 2), "eta": "0.0s", "state": "Recuperando",
                    })

        tx_sec = time.perf_counter() - t_tx0
        t_ver0 = time.perf_counter()
        src_hash = self._remote_sha256(session, remote_file)
        dst_hash = sha256_local_file(part_dest)
        ok = (src_hash == dst_hash) and (recvd == total_size)
        if ok:
            part_dest.replace(local_dest)
        ver_sec = time.perf_counter() - t_ver0

        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=self.student.identifier,
                device_name=session.device.name,
                action_num=31,
                action_name="Recuperar archivo desde ruta revelada",
                status="EXITO" if ok else "ERROR",
                verified=ok,
                source=remote_file,
                destination=str(local_dest),
                summary=(
                    f"Recuperado '{clean_file}' ({total_size} B) | Conexión: {conn_sec:.2f}s, "
                    f"Tx: {tx_sec:.2f}s, Verif: {ver_sec:.2f}s | SHA-256={dst_hash[:16]}... ({'OK' if ok else 'FALLO'})"
                ),
                error="" if ok else "SHA-256 no coincide entre origen BOSGAME y Recuperados local.",
                elapsed_sec=round(conn_sec + tx_sec + ver_sec, 3),
            ),
            session=session,
        )

    # ------------------------------------------------------------------
    # ACCIONES 29 y 30: Sincronización de pendientes e Informe (.log)
    # ------------------------------------------------------------------
    def sync_pending_records(self) -> str:
        if not self.pending_queue_file.exists():
            return "No hay registros pendientes por sincronizar."
        items = json.loads(self.pending_queue_file.read_text(encoding="utf-8"))
        remaining: list[dict[str, Any]] = []
        synced = 0
        for item in items:
            dev_name = item.get("device_name", "")
            sess = self.sessions.get(dev_name)
            if sess and sess.active:
                try:
                    dummy = OperationResult(
                        session_id=item["session_id"],
                        operation_id=item["operation_id"],
                        student_id=item["student_id"],
                        device_name=dev_name,
                        action_num=item["action_num"],
                        action_name=item["action_name"],
                        status=item["status"],
                        verified=item["verified"],
                        summary=item["summary"],
                        error=item.get("error", ""),
                        source=item.get("source", ""),
                        destination=item.get("destination", ""),
                        timestamp=item["timestamp"],
                    )
                    self._append_remote_history(sess, dummy)
                    synced += 1
                except Exception:
                    remaining.append(item)
            else:
                remaining.append(item)
        self.pending_queue_file.write_text(json.dumps(remaining, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Sincronizados: {synced} | Pendientes restantes: {len(remaining)}"

    def action_30_generate_report(self, devices: list[DeviceConfig]) -> OperationResult:
        t0 = time.perf_counter()
        ident = validate_identifier(self.student.identifier)
        st_dir = self.local_student_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_name = f"informe_{ident}_{ts}.log"
        local_report = st_dir / "Informes" / report_name

        lines = [
            "=========================================================================",
            "MULTI DESK — INFORME INDIVIDUAL DE EVALUACIÓN (LAN 192.168.10.0/24)",
            "=========================================================================",
            f"Fecha y hora     : {datetime.now().astimezone().isoformat()}",
            f"Sesión ID        : {self.session_id}",
            f"Estudiante       : {self.student.full_name}",
            f"Grupo            : {self.student.group}",
            f"Identificador    : {ident}",
            "",
            "--- ESTADO DE EQUIPOS ---",
        ]
        for d in devices:
            lines.append(
                f"• {d.name} ({d.ip}) [{d.os_type}] | Usuario: {d.user} | "
                f"Sesión activa: {d.connected} | Métricas: {d.last_metrics or 'Sin consultar'}"
            )

        lines.append("")
        lines.append("--- REGISTRO DE ACCIONES Y EVIDENCIAS ---")
        for r in self.results_log:
            lines.append(
                f"[{r.timestamp}] [{r.operation_id}] Acción {r.action_num:02d} ({r.action_name}) | "
                f"Destino: {r.device_name} | Estado: {r.status} | Verificado: {r.verified} | "
                f"{r.summary}" + (f" | Error: {r.error}" if r.error else "")
            )

        report_text = "\n".join(lines) + "\n"
        local_report.write_text(report_text, encoding="utf-8")

        remote_ok: list[str] = []
        remote_pending: list[str] = []
        for d in devices:
            sess = self.sessions.get(d.name)
            if sess and sess.active:
                try:
                    if isinstance(sess, LinuxSSHSession) and sess.sftp:
                        r_path = f"/srv/laboratorio/{ident}/Informes/{report_name}"
                        with sess.sftp.open(r_path, "w") as rf:
                            rf.write(report_text)
                        remote_ok.append(f"{d.name}:{r_path}")
                    elif isinstance(sess, WindowsPSRPSession):
                        r_path = rf"\\{d.ip}\{d.smb_share}\{ident}\Informes\{report_name}"
                        with smbclient.open_file(r_path, mode="w", encoding="utf-8") as wf:
                            wf.write(report_text)
                        remote_ok.append(f"{d.name}:{r_path}")
                except Exception as exc:
                    remote_pending.append(f"{d.name} ({exc})")
            else:
                remote_pending.append(f"{d.name} (desconectado)")

        summary = (
            f"Informe local: {local_report} | Copias remotas guardadas: {len(remote_ok)} "
            f"({', '.join(remote_ok) if remote_ok else 'ninguna'}) | Pendientes: {len(remote_pending)}"
        )
        return self._record(
            OperationResult(
                session_id=self.session_id,
                operation_id=self._new_op_id(),
                student_id=ident,
                device_name="TODOS",
                action_num=30,
                action_name="Generar informe de evaluación",
                status="EXITO",
                verified=True,
                destination=str(local_report),
                summary=summary,
                evidence_ref=str(local_report),
                elapsed_sec=round(time.perf_counter() - t0, 3),
            )
        )