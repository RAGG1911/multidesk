from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,40}$")
SAFE_SERVICE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def validate_identifier(value: str) -> str:
    clean = value.strip()
    if not SAFE_ID_RE.match(clean):
        raise ValueError(
            "Identificador inválido. Use solo letras, números, '-' o '_' (2 a 40 caracteres, sin espacios ni separadores)."
        )
    return clean


def validate_service_name(name: str) -> str:
    clean = name.strip()
    if not SAFE_SERVICE_RE.match(clean):
        raise ValueError("Nombre de servicio inválido.")
    return clean


@dataclass
class StudentIdentity:
    full_name: str = ""
    group: str = ""
    identifier: str = ""

    def is_valid(self) -> bool:
        return bool(self.full_name.strip() and self.group.strip() and SAFE_ID_RE.match(self.identifier.strip()))

    def summary(self) -> str:
        if not self.identifier:
            return "Sin identificar"
        return f"{self.full_name} | Grupo: {self.group} | ID: {self.identifier}"


@dataclass
class DeviceConfig:
    name: str
    ip: str
    os_type: str  # "Windows" o "Linux"
    user: str
    password: str = ""  # Solo en memoria; nunca se serializa a JSON
    description: str = ""
    smb_share: str = "Laboratorio"
    connected: bool = False
    reachable: bool | None = None
    last_metrics: dict[str, Any] = field(default_factory=dict)

    def to_persisted_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("password", None)
        data.pop("connected", None)
        data.pop("reachable", None)
        data.pop("last_metrics", None)
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> DeviceConfig:
        return cls(
            name=str(raw.get("name", "")),
            ip=str(raw.get("ip", "")),
            os_type=str(raw.get("os_type", "Linux")),
            user=str(raw.get("user", "semestral")),
            password="",
            description=str(raw.get("description", "")),
            smb_share=str(raw.get("smb_share", "Laboratorio")),
        )


@dataclass
class OperationResult:
    session_id: str
    operation_id: str
    student_id: str
    device_name: str
    action_num: int
    action_name: str
    status: str  # "EXITO", "ERROR", "PENDIENTE"
    verified: bool
    summary: str
    data: Any = None
    error: str = ""
    source: str = ""
    destination: str = ""
    evidence_ref: str = ""
    elapsed_sec: float = 0.0
    timestamp: str = field(default_factory=lambda: datetime.now().astimezone().isoformat())


DEFAULT_DEVICES: list[DeviceConfig] = [
    DeviceConfig(
        name="BOSGAME-SRV",
        ip="192.168.10.223",
        os_type="Windows",
        user=r"BOSGAME-SRV\Semestral",
        password="",
        description="Windows 11 Pro • Ryzen 3 5300U • Puertos 445, 5985, 18080",
        smb_share="Laboratorio",
    ),
    DeviceConfig(
        name="raspi01",
        ip="192.168.10.224",
        os_type="Linux",
        user="semestral",
        password="",
        description="Raspberry Pi 5 • Debian 13 ARM64 • Puertos 22, 18080",
    ),
    DeviceConfig(
        name="raspi02",
        ip="192.168.10.225",
        os_type="Linux",
        user="semestral",
        password="",
        description="Raspberry Pi 5 • Debian 13 ARM64 • Puertos 22, 18080",
    ),
    DeviceConfig(
        name="raspi03",
        ip="192.168.10.226",
        os_type="Linux",
        user="semestral",
        password="",
        description="Raspberry Pi 5 • Debian 13 ARM64 • Puertos 22, 18080",
    ),
]


class InventoryStore:
    """Persiste el inventario en JSON sin almacenar contraseñas."""

    def __init__(self, path: Path = Path("multidesk_data/inventory.json")) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> list[DeviceConfig]:
        if not self.path.exists():
            self.save(DEFAULT_DEVICES)
            return [DeviceConfig.from_dict(d.to_persisted_dict()) for d in DEFAULT_DEVICES]
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            devices = [DeviceConfig.from_dict(item) for item in raw]
            return devices or [DeviceConfig.from_dict(d.to_persisted_dict()) for d in DEFAULT_DEVICES]
        except Exception:
            return [DeviceConfig.from_dict(d.to_persisted_dict()) for d in DEFAULT_DEVICES]

    def save(self, devices: list[DeviceConfig]) -> None:
        payload = [d.to_persisted_dict() for d in devices]
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")