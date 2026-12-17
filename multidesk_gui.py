from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from actions_engine import LabActionsEngine
from connectors import create_session
from models import DeviceConfig, InventoryStore


MOCHA_QSS = """
QMainWindow, QWidget#RootWindow {
    background-color: #1e1e2e;
    color: #cdd6f4;
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
    font-size: 13px;
}
QFrame#TopBrandBar {
    background-color: #181825;
    border-bottom: 2px solid #cba6f7;
}
QLabel#BrandTitle {
    color: #cba6f7;
    font-size: 22px;
    font-weight: bold;
    letter-spacing: 2px;
}
QLabel#BrandSub {
    color: #a6adc8;
    font-size: 12px;
}
QFrame#CardPanel {
    background-color: #313244;
    border: 1px solid #45475a;
    border-radius: 12px;
}
QLabel#SectionTitle {
    color: #f5c2e7;
    font-size: 16px;
    font-weight: bold;
}
QLabel#FieldLabel {
    color: #cdd6f4;
    font-weight: 600;
}
QLineEdit, QComboBox {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #585b70;
    border-radius: 6px;
    padding: 6px 10px;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #89b4fa;
}
QPushButton {
    background-color: #45475a;
    color: #cdd6f4;
    border: 1px solid #585b70;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #585b70;
}
QPushButton:disabled {
    background-color: #262736;
    color: #6c7086;
    border: 1px solid #313244;
}
QPushButton#PrimaryBtn {
    background-color: #89b4fa;
    color: #11111b;
    border: none;
}
QPushButton#PrimaryBtn:hover {
    background-color: #b4befe;
}
QPushButton#SuccessBtn {
    background-color: #a6e3a1;
    color: #11111b;
    border: none;
}
QPushButton#SuccessBtn:disabled {
    background-color: #2f4538;
    color: #a6e3a1;
    border: 1px solid #a6e3a1;
}
QPushButton#DangerBtn {
    background-color: #f38ba8;
    color: #11111b;
    border: none;
}
QPushButton#DangerBtn:hover {
    background-color: #eba0ac;
}
QPushButton#DangerBtn:disabled {
    background-color: #2a222b;
    color: #6c7086;
    border: 1px solid #313244;
}
QPushButton#WarnBtn {
    background-color: #f9e2af;
    color: #11111b;
    border: none;
}
QPushButton#WarnBtn:hover {
    background-color: #fab387;
}
QFrame#DeviceRow {
    background-color: #181825;
    border: 1px solid #45475a;
    border-radius: 8px;
}
QFrame#DesktopWallpaper {
    background-color: #1e1e2e;
}
QPushButton#ShortcutTile {
    background-color: rgba(49, 50, 68, 0.85);
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 10px;
    padding: 8px 4px;
    font-size: 12px;
    font-weight: bold;
}
QPushButton#ShortcutTile:hover {
    background-color: rgba(69, 71, 90, 0.95);
    border: 1px solid #cba6f7;
}
QPushButton#ShortcutTile[selected="true"] {
    background-color: rgba(137, 180, 250, 0.25);
    border: 1px solid #89b4fa;
}
QFrame#AppWindowFrame {
    background-color: #313244;
    border: 2px solid #89b4fa;
    border-radius: 10px;
}
QFrame#AppWindowTitleBar {
    background-color: #181825;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    border-bottom: 1px solid #45475a;
}
QPushButton#WinCtrlBtn {
    background-color: #313244;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: bold;
}
QPushButton#WinCloseBtn {
    background-color: #f38ba8;
    color: #11111b;
    border: none;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: bold;
}
QFrame#DesktopTaskbar {
    background-color: #181825;
    border-top: 2px solid #45475a;
}
QPushButton#StartMenuBtn {
    background-color: #cba6f7;
    color: #11111b;
    border: none;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: bold;
}
QPushButton#TaskbarWinBtn {
    background-color: #313244;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#TaskbarWinBtn[focused="true"] {
    background-color: #89b4fa;
    color: #11111b;
    border: 1px solid #b4befe;
}
QPushButton#TaskbarWinBtn[minimized="true"] {
    background-color: #242536;
    color: #a6adc8;
    border: 1px dashed #6c7086;
}
QTextEdit#OutputConsole {
    background-color: #11111b;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 8px;
    font-family: "JetBrains Mono", "Fira Code", monospace;
    font-size: 12px;
    padding: 8px;
}
QProgressBar {
    background-color: #181825;
    border: 1px solid #45475a;
    border-radius: 6px;
    text-align: center;
    color: #cdd6f4;
}
QProgressBar::chunk {
    background-color: #a6e3a1;
    border-radius: 5px;
}
QDialog {
    background-color: #1e1e2e;
    color: #cdd6f4;
}
"""


class TaskWorker(QObject):
    """Ejecuta operaciones de red/SSH/PSRP/SMB en segundo plano sin congelar la GUI."""

    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        pass_progress: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.pass_progress = pass_progress

    def run(self) -> None:
        try:
            if self.pass_progress:
                res = self.fn(lambda info: self.progress.emit(info), *self.args, **self.kwargs)
            else:
                res = self.fn(*self.args, **self.kwargs)
            self.finished.emit(res)
        except Exception as exc:
            self.failed.emit(f"{exc}")


class TaskCallbacks(QObject):
    """Despacha resultados al hilo GUI antes de que los callbacks toquen widgets."""

    def __init__(self, parent: QObject, on_ok, on_err, on_prog, on_thread_finished) -> None:
        super().__init__(parent)
        self.on_ok = on_ok
        self.on_err = on_err
        self.on_prog = on_prog
        self.on_thread_finished = on_thread_finished
        self.result: Any = None
        self.error: str | None = None

    @Slot(object)
    def handle_finished(self, result: Any) -> None:
        self.result = result

    @Slot(str)
    def handle_failed(self, error: str) -> None:
        self.error = error

    @Slot(object)
    def handle_progress(self, info: Any) -> None:
        if self.on_prog:
            self.on_prog(info)

    @Slot()
    def handle_thread_finished(self) -> None:
        self.on_thread_finished()
        if self.error is None:
            self.on_ok(self.result)
        else:
            self.on_err(self.error)


class DeviceEditDialog(QDialog):
    def __init__(self, parent: QWidget, device: DeviceConfig | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Configurar Equipo en Switch LAN")
        self.setMinimumWidth(430)
        self.device = device or DeviceConfig(
            name="", ip="", os_type="Linux", user="semestral", password="", description=""
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel(
            f"Editar Equipo: {self.device.name}"
            if self.device.name
            else "Registrar Nuevo Equipo"
        )
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        form = QFormLayout()
        self.inp_name = QLineEdit(self.device.name)
        self.inp_ip = QLineEdit(self.device.ip)
        self.cmb_os = QComboBox()
        self.cmb_os.addItems(["Linux", "Windows"])
        self.cmb_os.setCurrentText(self.device.os_type)
        self.inp_user = QLineEdit(self.device.user)
        self.inp_pass = QLineEdit(self.device.password)
        self.inp_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_pass.setPlaceholderText("Se mantiene solo en memoria")
        self.inp_desc = QLineEdit(self.device.description)

        form.addRow("Nombre del equipo:", self.inp_name)
        form.addRow("Dirección IP (192.168.10.x):", self.inp_ip)
        form.addRow("Plataforma:", self.cmb_os)
        form.addRow("Usuario:", self.inp_user)
        form.addRow("Contraseña sesión:", self.inp_pass)
        form.addRow("Descripción:", self.inp_desc)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_save = QPushButton("Guardar")
        btn_save.setObjectName("PrimaryBtn")
        btn_cancel.clicked.connect(self.reject)
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _on_save(self) -> None:
        name = self.inp_name.text().strip()
        ip = self.inp_ip.text().strip()
        user = self.inp_user.text().strip()
        if not name or not ip or not user:
            QMessageBox.warning(self, "Datos incompletos", "Nombre, IP y usuario son obligatorios.")
            return
        self.result_device = DeviceConfig(
            name=name,
            ip=ip,
            os_type=self.cmb_os.currentText(),
            user=user,
            password=self.inp_pass.text(),
            description=self.inp_desc.text().strip(),
            smb_share=self.device.smb_share,
            connected=self.device.connected,
        )
        self.accept()


class DesktopAppWindow(QFrame):
    """Ventana interna de aplicación sobre el escritorio."""

    def __init__(self, key: str, icon: str, title: str, accent: str, on_min, on_close) -> None:
        super().__init__()
        self.key = key
        self.setObjectName("AppWindowFrame")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("AppWindowTitleBar")
        bar.setFixedHeight(36)
        b_lay = QHBoxLayout(bar)
        b_lay.setContentsMargins(12, 0, 10, 0)

        lbl = QLabel(f"{icon}  {title}")
        lbl.setStyleSheet(f"color: {accent}; font-weight: bold;")
        btn_m = QPushButton("—")
        btn_m.setObjectName("WinCtrlBtn")
        btn_m.clicked.connect(lambda: on_min(key))
        btn_c = QPushButton("✕")
        btn_c.setObjectName("WinCloseBtn")
        btn_c.clicked.connect(lambda: on_close(key))

        b_lay.addWidget(lbl)
        b_lay.addStretch()
        b_lay.addWidget(btn_m)
        b_lay.addWidget(btn_c)
        root.addWidget(bar)

        self.content_layout = QVBoxLayout()
        self.content_layout.setContentsMargins(14, 12, 14, 14)
        self.content_layout.setSpacing(8)
        root.addLayout(self.content_layout)


class ConnectedDesktopView(QWidget):
    """Escritorio 'Conectado A: <equipo>' con shortcuts reales (Sys, Red, Serv, Arch) y barra de tareas."""

    def __init__(self, engine: LabActionsEngine, run_async, on_disconnect, on_back_main, on_report) -> None:
        super().__init__()
        self.engine = engine
        self.run_async = run_async
        self.on_disconnect = on_disconnect
        self.on_back_main = on_back_main
        self.on_report = on_report
        self.device: DeviceConfig | None = None

        self.open_windows: list[str] = []
        self.minimized_windows: set[str] = set()
        self.active_window_key: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Barra superior
        top = QFrame()
        top.setObjectName("TopBrandBar")
        top.setFixedHeight(48)
        t_lay = QHBoxLayout(top)
        t_lay.setContentsMargins(16, 0, 16, 0)

        self.lbl_conn_to = QLabel("Conectado A: ---")
        self.lbl_conn_to.setStyleSheet("color: #a6e3a1; font-size: 15px; font-weight: bold;")
        self.lbl_st_ctx = QLabel("Estudiante: ---")
        self.lbl_st_ctx.setStyleSheet("color: #cdd6f4; font-size: 12px;")

        btn_rep = QPushButton("Generar Informe (.log)")
        btn_rep.setObjectName("WarnBtn")
        btn_rep.clicked.connect(self.on_report)

        btn_disc = QPushButton("Desconectar")
        btn_disc.setObjectName("DangerBtn")
        btn_disc.clicked.connect(lambda: self.device and self.on_disconnect(self.device.name))

        t_lay.addWidget(self.lbl_conn_to)
        t_lay.addSpacing(14)
        t_lay.addWidget(self.lbl_st_ctx)
        t_lay.addStretch()
        t_lay.addWidget(btn_rep)
        t_lay.addWidget(btn_disc)
        root.addWidget(top)

        # Lienzo de Escritorio
        wall = QFrame()
        wall.setObjectName("DesktopWallpaper")
        d_lay = QHBoxLayout(wall)
        d_lay.setContentsMargins(16, 16, 16, 16)
        d_lay.setSpacing(16)

        # Shortcuts de escritorio (columna izquierda)
        sc_col = QVBoxLayout()
        sc_col.setSpacing(12)
        self.shortcut_btns: dict[str, QPushButton] = {}
        shortcuts = [
            ("sys", "🔧", "Sys", "Sys — Monitoreo y Recursos (Acciones 2, 8-12)", "#cba6f7"),
            ("red", "🌐", "Red", "Red — Interfaces, Conectividad y Puertos (Acciones 13-15)", "#89b4fa"),
            ("serv", "⚙", "Serv", "Serv — Servicios del Sistema (Acciones 16-19)", "#f9e2af"),
            ("arch", "📁", "Arch", "Arch — Carpetas, Transferencias, Respaldos y Ruta 31 (Acciones 7, 20-28, 31)", "#a6e3a1"),
        ]
        for key, icon, short_lbl, _, _ in shortcuts:
            b = QPushButton(f"{icon}\n\n{short_lbl}")
            b.setObjectName("ShortcutTile")
            b.setFixedSize(104, 84)
            b.clicked.connect(lambda _c=False, k=key: self.open_window(k))
            sc_col.addWidget(b)
            self.shortcut_btns[key] = b
        sc_col.addStretch()
        d_lay.addLayout(sc_col)

        # Stage de ventanas del escritorio
        self.stage = QStackedWidget()
        empty = QFrame()
        empty.setObjectName("CardPanel")
        e_lay = QVBoxLayout(empty)
        e_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_e = QLabel("Escritorio Remoto Listo\n\nSeleccione un shortcut (Sys, Red, Serv o Arch) para operar en el destino.")
        lbl_e.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_e.setStyleSheet("color: #a6adc8; font-size: 14px;")
        e_lay.addWidget(lbl_e)
        self.stage.addWidget(empty)

        self.windows: dict[str, DesktopAppWindow] = {}
        self.stage_idx: dict[str, int] = {}
        for key, icon, _, full_title, accent in shortcuts:
            w = DesktopAppWindow(key, icon, full_title, accent, self.minimize_window, self.close_window)
            idx = self.stage.addWidget(w)
            self.windows[key] = w
            self.stage_idx[key] = idx

        self._build_sys_window(self.windows["sys"])
        self._build_red_window(self.windows["red"])
        self._build_serv_window(self.windows["serv"])
        self._build_arch_window(self.windows["arch"])

        d_lay.addWidget(self.stage, stretch=1)
        root.addWidget(wall, stretch=1)

        # Barra de tareas inferior
        taskbar = QFrame()
        taskbar.setObjectName("DesktopTaskbar")
        taskbar.setFixedHeight(44)
        tb_lay = QHBoxLayout(taskbar)
        tb_lay.setContentsMargins(12, 0, 12, 0)
        tb_lay.setSpacing(8)

        btn_home = QPushButton("▤ MULTI DESK")
        btn_home.setObjectName("StartMenuBtn")
        btn_home.clicked.connect(self.on_back_main)
        tb_lay.addWidget(btn_home)

        self.tb_win_layout = QHBoxLayout()
        self.tb_win_layout.setSpacing(6)
        tb_lay.addLayout(self.tb_win_layout)
        tb_lay.addStretch()

        self.lbl_clock = QLabel("Switch LAN 192.168.10.0/24")
        self.lbl_clock.setStyleSheet("color: #94e2d5; font-size: 12px;")
        tb_lay.addWidget(self.lbl_clock)
        root.addWidget(taskbar)

        self._timer = QTimer(self)
        self._timer.timeout.connect(
            lambda: self.lbl_clock.setText(f"Switch LAN 192.168.10.0/24  |  {__import__('datetime').datetime.now().strftime('%H:%M:%S')}")
        )
        self._timer.start(1000)

    def _sess(self):
        if not self.device:
            raise RuntimeError("No hay equipo seleccionado.")
        s = self.engine.sessions.get(self.device.name)
        if not s or not s.active:
            raise RuntimeError(f"No hay sesión autenticada activa con {self.device.name}.")
        return s

    # --- Ventana SYS ---
    def _build_sys_window(self, win: DesktopAppWindow) -> None:
        row = QHBoxLayout()
        btns = [
            ("8. Info Equipo", lambda: self._run_sys(lambda: self.engine.action_08_system_info(self._sess()))),
            ("9. Uso CPU", lambda: self._run_sys(lambda: self.engine.action_09_cpu_usage(self._sess()))),
            ("10. Uso RAM", lambda: self._run_sys(lambda: self.engine.action_10_ram_usage(self._sess()))),
            ("11. Almacenamiento", lambda: self._run_sys(lambda: self.engine.action_11_storage_usage(self._sess()))),
            ("12. Procesos", lambda: self._run_sys(lambda: self.engine.action_12_list_processes(self._sess()))),
        ]
        for label, fn in btns:
            b = QPushButton(label)
            b.setObjectName("PrimaryBtn")
            b.clicked.connect(fn)
            row.addWidget(b)
        win.content_layout.addLayout(row)

        self.sys_console = QTextEdit()
        self.sys_console.setObjectName("OutputConsole")
        self.sys_console.setReadOnly(True)
        win.content_layout.addWidget(self.sys_console)

    def _run_sys(self, fn) -> None:
        self.sys_console.append("Ejecutando consulta en el equipo remoto...")
        self.run_async(
            fn,
            on_ok=lambda res: self.sys_console.append(
                f"\n[OK - Acción {res.action_num}] {res.summary}\n" + (f"{res.data}\n" if isinstance(res.data, str) else "")
            ),
            on_err=lambda err: self.sys_console.append(f"\n[ERROR] {err}\n"),
        )

    # --- Ventana RED ---
    def _build_red_window(self, win: DesktopAppWindow) -> None:
        row = QHBoxLayout()
        btn_if = QPushButton("13. Interfaces de Red")
        btn_if.setObjectName("PrimaryBtn")
        btn_if.clicked.connect(
            lambda: self._run_red(lambda: self.engine.action_13_network_config(self._sess()))
        )

        self.inp_ping_ip = QLineEdit()
        self.inp_ping_ip.setPlaceholderText("IP destino ping (ej. 192.168.10.223)")
        btn_ping = QPushButton("14. Probar Conectividad")
        btn_ping.clicked.connect(self._run_ping_check)

        self.inp_port = QLineEdit("18080")
        self.inp_port.setFixedWidth(80)
        btn_port = QPushButton("15. Probar Puerto TCP")
        btn_port.clicked.connect(self._run_port_check)

        row.addWidget(btn_if)
        row.addWidget(self.inp_ping_ip)
        row.addWidget(btn_ping)
        row.addWidget(self.inp_port)
        row.addWidget(btn_port)
        win.content_layout.addLayout(row)

        self.red_console = QTextEdit()
        self.red_console.setObjectName("OutputConsole")
        self.red_console.setReadOnly(True)
        win.content_layout.addWidget(self.red_console)

    def _run_red(self, fn) -> None:
        self.red_console.append("Ejecutando diagnóstico de red...")
        self.run_async(
            fn,
            on_ok=lambda res: self.red_console.append(
                f"\n[Acción {res.action_num} - {res.status}] {res.summary}\n"
                + (f"{res.data}\n" if isinstance(res.data, str) else "")
            ),
            on_err=lambda err: self.red_console.append(f"\n[ERROR] {err}\n"),
        )

    def _run_ping_check(self) -> None:
        target_ip = self.inp_ping_ip.text().strip() or self.device.ip
        device_name = self.device.name
        self._run_red(lambda: self.engine.action_14_test_connectivity(target_ip, device_name))

    def _run_port_check(self) -> None:
        target_ip = self.inp_ping_ip.text().strip() or self.device.ip
        port = int(self.inp_port.text().strip())
        device_name = self.device.name
        self._run_red(lambda: self.engine.action_15_check_tcp_port(target_ip, port, device_name))

    # --- Ventana SERV ---
    def _build_serv_window(self, win: DesktopAppWindow) -> None:
        row = QHBoxLayout()
        btn_list = QPushButton("16. Listar Servicios (Top 10)")
        btn_list.setObjectName("PrimaryBtn")
        btn_list.clicked.connect(
            lambda: self._run_serv(lambda: self.engine.action_16_list_services(self._sess()))
        )

        self.inp_svc = QLineEdit()
        self.inp_svc.setPlaceholderText("SemestralTCP o semestral-tcp.service")

        btn_start = QPushButton("17. Iniciar")
        btn_start.setObjectName("SuccessBtn")
        btn_start.clicked.connect(lambda _checked=False: self._run_service_action("start"))

        btn_stop = QPushButton("18. Detener")
        btn_stop.setObjectName("DangerBtn")
        btn_stop.clicked.connect(lambda _checked=False: self._run_service_action("stop"))

        btn_rest = QPushButton("19. Reiniciar")
        btn_rest.setObjectName("WarnBtn")
        btn_rest.clicked.connect(lambda _checked=False: self._run_service_action("restart"))

        row.addWidget(btn_list)
        row.addWidget(self.inp_svc)
        row.addWidget(btn_start)
        row.addWidget(btn_stop)
        row.addWidget(btn_rest)
        win.content_layout.addLayout(row)

        self.serv_console = QTextEdit()
        self.serv_console.setObjectName("OutputConsole")
        self.serv_console.setReadOnly(True)
        win.content_layout.addWidget(self.serv_console)

    def _run_serv(self, fn) -> None:
        self.serv_console.append("Ejecutando operación de servicio...")
        self.run_async(
            fn,
            on_ok=lambda res: self.serv_console.append(
                f"\n[Acción {res.action_num} - {res.status}] {res.summary}\n"
                + (f"{res.data}\n" if isinstance(res.data, str) else "")
            ),
            on_err=lambda err: self.serv_console.append(f"\n[ERROR] {err}\n"),
        )

    def _run_service_action(self, operation: str) -> None:
        session = self._sess()
        service_name = self.inp_svc.text().strip()
        action = {
            "start": self.engine.action_17_start_service,
            "stop": self.engine.action_18_stop_service,
            "restart": self.engine.action_19_restart_service,
        }[operation]
        self._run_serv(lambda: action(session, service_name))

    # --- Ventana ARCH ---
    def _build_arch_window(self, win: DesktopAppWindow) -> None:
        r1 = QHBoxLayout()
        btn_prep = QPushButton("7. Preparar Carpetas")
        btn_prep.setObjectName("PrimaryBtn")
        btn_prep.clicked.connect(lambda: self._run_arch(lambda: self.engine.action_07_prepare_folders(self._sess())))

        self.inp_rel_dir = QLineEdit("")
        self.inp_rel_dir.setPlaceholderText("Subruta personal (ej. Archivos, Respaldos, Temporales)")
        btn_exp = QPushButton("20. Explorar")
        btn_exp.clicked.connect(self._explore_personal_folder)

        btn_mkdir = QPushButton("21. Nueva Subcarpeta")
        btn_mkdir.clicked.connect(self._ask_mkdir)

        r1.addWidget(btn_prep)
        r1.addWidget(self.inp_rel_dir)
        r1.addWidget(btn_exp)
        r1.addWidget(btn_mkdir)
        win.content_layout.addLayout(r1)

        r2 = QHBoxLayout()
        btn_up = QPushButton("22. Enviar Archivo")
        btn_up.clicked.connect(self._ask_upload)

        btn_down = QPushButton("23. Descargar Archivo")
        btn_down.clicked.connect(self._ask_download)

        btn_copy = QPushButton("24. Copiar Archivo")
        btn_copy.clicked.connect(self._ask_copy)

        btn_bkp = QPushButton("25. Crear Respaldo")
        btn_bkp.clicked.connect(self._create_backup)

        btn_rest = QPushButton("26. Restaurar Respaldo")
        btn_rest.clicked.connect(self._ask_restore)

        r2.addWidget(btn_up)
        r2.addWidget(btn_down)
        r2.addWidget(btn_copy)
        r2.addWidget(btn_bkp)
        r2.addWidget(btn_rest)
        win.content_layout.addLayout(r2)

        r3 = QHBoxLayout()
        btn_t_ana = QPushButton("27. Analizar Temporales")
        btn_t_ana.clicked.connect(lambda: self._run_arch(lambda: self.engine.action_27_analyze_temp(self._sess())))

        btn_t_del = QPushButton("28. Limpiar Temporales")
        btn_t_del.setObjectName("DangerBtn")
        btn_t_del.clicked.connect(self._ask_clean_temp)

        btn_rev = QPushButton("31. Ruta Revelada (BOSGAME)")
        btn_rev.setObjectName("WarnBtn")
        btn_rev.clicked.connect(self._ask_revealed_31)

        r3.addWidget(btn_t_ana)
        r3.addWidget(btn_t_del)
        r3.addWidget(btn_rev)
        win.content_layout.addLayout(r3)

        # Indicadores de transferencia (Acciones 22, 23 y 31)
        self.lbl_tx_info = QLabel("Transferencia: Sin operación activa")
        self.lbl_tx_info.setStyleSheet("color: #94e2d5; font-size: 11px;")
        self.tx_bar = QProgressBar()
        self.tx_bar.setValue(0)
        win.content_layout.addWidget(self.lbl_tx_info)
        win.content_layout.addWidget(self.tx_bar)

        self.arch_console = QTextEdit()
        self.arch_console.setObjectName("OutputConsole")
        self.arch_console.setReadOnly(True)
        win.content_layout.addWidget(self.arch_console)

    def _on_tx_progress(self, info: dict[str, Any]) -> None:
        self.tx_bar.setValue(int(info.get("pct", 0)))
        self.lbl_tx_info.setText(
            f"[{info.get('state')}] {info.get('file')} | {info.get('sent')}/{info.get('total')} B "
            f"({info.get('pct', 0):.1f}%) | Actual: {info.get('cur_mib_s')} MiB/s | "
            f"Prom: {info.get('avg_mib_s')} MiB/s | Transcurrido: {info.get('elapsed')}s | ETA: {info.get('eta')}"
        )

    def _run_arch(self, fn) -> None:
        self.arch_console.append("Ejecutando operación de archivos...")
        self.run_async(
            fn,
            on_ok=self._show_arch_result,
            on_err=lambda err: self.arch_console.append(f"\n[ERROR] {err}\n"),
            on_prog=self._on_tx_progress,
        )

    def _show_arch_result(self, result: Any) -> None:
        details = f"\n{result.data}" if isinstance(result.data, str) and result.data else ""
        self.arch_console.append(
            f"\n[Acción {result.action_num} - {result.status}] {result.summary}{details}\n"
        )

    def _explore_personal_folder(self) -> None:
        session = self._sess()
        rel_path = self.inp_rel_dir.text().strip()
        self._run_arch(lambda: self.engine.action_20_explore_folder(session, rel_path))

    def _create_backup(self) -> None:
        session = self._sess()
        folder = self.inp_rel_dir.text().strip() or "Archivos"
        self._run_arch(lambda: self.engine.action_25_create_backup(session, folder))

    def _ask_mkdir(self) -> None:
        name, ok = QInputDialog.getText(self, "Crear subcarpeta", "Nombre de la nueva subcarpeta:")
        if ok and name.strip():
            session = self._sess()
            parent_rel = self.inp_rel_dir.text().strip() or "Archivos"
            self._run_arch(
                lambda: self.engine.action_21_create_subfolder(
                    session, parent_rel, name.strip()
                )
            )

    def _ask_upload(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Seleccionar archivo local para enviar")
        if not path_str:
            return
        dest_rel = self.inp_rel_dir.text().strip() or "Archivos"
        ow = QMessageBox.question(
            self, "Sobrescritura", "¿Permitir sobrescribir si el archivo ya existe en el destino?"
        ) == QMessageBox.StandardButton.Yes
        self.run_async(
            lambda prog_cb: self.engine.action_22_upload_file(
                self._sess(), Path(path_str), dest_rel, overwrite=ow, on_progress=prog_cb
            ),
            pass_progress=True,
            on_ok=lambda res: self.arch_console.append(f"\n[Acción 22 - {res.status}] {res.summary}\n"),
            on_err=lambda err: self.arch_console.append(f"\n[ERROR 22] {err}\n"),
            on_prog=self._on_tx_progress,
        )

    def _ask_download(self) -> None:
        rel, ok = QInputDialog.getText(
            self, "Descargar archivo", "Ruta relativa dentro de tu carpeta (ej. Archivos/prueba.txt):"
        )
        if ok and rel.strip():
            self.run_async(
                lambda prog_cb: self.engine.action_23_download_file(
                    self._sess(), rel.strip(), on_progress=prog_cb
                ),
                pass_progress=True,
                on_ok=lambda res: self.arch_console.append(f"\n[Acción 23 - {res.status}] {res.summary}\n"),
                on_err=lambda err: self.arch_console.append(f"\n[ERROR 23] {err}\n"),
                on_prog=self._on_tx_progress,
            )

    def _ask_copy(self) -> None:
        src, ok1 = QInputDialog.getText(self, "Copiar archivo", "Ruta origen relativa (ej. Archivos/a.txt):")
        if not ok1 or not src.strip():
            return
        dst, ok2 = QInputDialog.getText(self, "Copiar archivo", "Ruta destino relativa (ej. Archivos/a_copia.txt):")
        if not ok2 or not dst.strip():
            return
        self._run_arch(lambda: self.engine.action_24_copy_remote_file(self._sess(), src.strip(), dst.strip(), overwrite=False))

    def _ask_restore(self) -> None:
        bkp, ok = QInputDialog.getText(
            self, "Restaurar respaldo", "Nombre de la carpeta dentro de Respaldos (ej. respaldo_Archivos_20261214_...):"
        )
        if ok and bkp.strip():
            self._run_arch(lambda: self.engine.action_26_restore_backup(self._sess(), bkp.strip()))

    def _ask_clean_temp(self) -> None:
        raw, ok = QInputDialog.getText(
            self,
            "Limpiar Temporales",
            "Escriba los nombres de archivo en Temporales separados por coma:",
        )
        if not ok or not raw.strip():
            return
        files = [x.strip() for x in raw.split(",") if x.strip()]
        confirm = QMessageBox.question(
            self,
            "Confirmar limpieza",
            f"¿Eliminar definitivamente de Temporales los siguientes {len(files)} elementos?\n{', '.join(files)}",
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self._run_arch(lambda: self.engine.action_28_clean_temp(self._sess(), files))

    def _ask_revealed_31(self) -> None:
        folder, ok = QInputDialog.getText(
            self,
            "Acción 31 — Ruta revelada (BOSGAME-SRV)",
            "Pegue la carpeta revelada (ej. C:\\Laboratorio\\Evaluacion Semestral\\...):",
        )
        if not ok or not folder.strip():
            return

        def _after_list(files: list[str]) -> None:
            if not files:
                QMessageBox.information(self, "Carpeta vacía", "No se encontraron archivos en la ruta revelada.")
                return
            chosen, ok_f = QInputDialog.getItem(
                self, "Seleccionar archivo de evaluación", "Archivos disponibles:", files, 0, False
            )
            if ok_f and chosen:
                self.run_async(
                    lambda prog_cb: self.engine.action_31_recover_revealed_file(
                        self._sess(), folder.strip(), chosen, on_progress=prog_cb
                    ),
                    pass_progress=True,
                    on_ok=lambda res: self.arch_console.append(f"\n[Acción 31 - {res.status}] {res.summary}\n"),
                    on_err=lambda err: self.arch_console.append(f"\n[ERROR 31] {err}\n"),
                    on_prog=self._on_tx_progress,
                )

        self.run_async(
            lambda: self.engine.action_31_list_revealed_folder(self._sess(), folder.strip()),
            on_ok=_after_list,
            on_err=lambda err: self.arch_console.append(f"\n[ERROR 31] {err}\n"),
        )

    # --- Navegación tipo escritorio ---
    def load_device(self, device: DeviceConfig) -> None:
        self.device = device
        self.lbl_conn_to.setText(f"Conectado A: {device.name} ({device.ip} | {device.os_type})")
        self.lbl_st_ctx.setText(f"Estudiante: {self.engine.student.summary()}")
        self.inp_ping_ip.setText(device.ip)
        self.inp_svc.setText("SemestralTCP" if device.os_type == "Windows" else "semestral-tcp.service")
        self.open_windows = []
        self.minimized_windows = set()
        self.active_window_key = None
        self._sync_desktop()

    def open_window(self, key: str) -> None:
        if key not in self.open_windows:
            self.open_windows.append(key)
        self.minimized_windows.discard(key)
        self.active_window_key = key
        self._sync_desktop()

    def minimize_window(self, key: str) -> None:
        self.minimized_windows.add(key)
        if self.active_window_key == key:
            vis = [k for k in self.open_windows if k not in self.minimized_windows]
            self.active_window_key = vis[-1] if vis else None
        self._sync_desktop()

    def close_window(self, key: str) -> None:
        if key in self.open_windows:
            self.open_windows.remove(key)
        self.minimized_windows.discard(key)
        if self.active_window_key == key:
            vis = [k for k in self.open_windows if k not in self.minimized_windows]
            self.active_window_key = vis[-1] if vis else None
        self._sync_desktop()

    def _sync_desktop(self) -> None:
        if self.active_window_key and self.active_window_key not in self.minimized_windows:
            self.stage.setCurrentIndex(self.stage_idx[self.active_window_key])
        else:
            self.stage.setCurrentIndex(0)

        for k, b in self.shortcut_btns.items():
            b.setProperty("selected", "true" if k == self.active_window_key else "false")
            b.style().unpolish(b)
            b.style().polish(b)

        while self.tb_win_layout.count():
            it = self.tb_win_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        labels = {"sys": "🔧 Sys", "red": "🌐 Red", "serv": "⚙ Serv", "arch": "📁 Arch"}
        for k in self.open_windows:
            is_min = k in self.minimized_windows
            is_foc = (not is_min) and (k == self.active_window_key)
            btn = QPushButton(f"{'▁ ' if is_min else '▸ '}{labels[k]}")
            btn.setObjectName("TaskbarWinBtn")
            btn.setProperty("focused", "true" if is_foc else "false")
            btn.setProperty("minimized", "true" if is_min else "false")
            btn.clicked.connect(
                lambda _c=False, key=k: self.open_window(key)
                if (key in self.minimized_windows or self.active_window_key != key)
                else self.minimize_window(key)
            )
            self.tb_win_layout.addWidget(btn)


class MultiDeskMainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MULTI DESK — Administración De Equipos")
        self.resize(1120, 700)

        self.store = InventoryStore()
        self.devices: list[DeviceConfig] = self.store.load()
        self.engine = LabActionsEngine()
        self._threads: list[tuple[QThread, TaskWorker, TaskCallbacks]] = []
        self._retired_threads: list[tuple[QThread, TaskWorker, TaskCallbacks]] = []

        root = QWidget()
        root.setObjectName("RootWindow")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)

        self.pages = QStackedWidget()
        lay.addWidget(self.pages)

        self.home_page = self._build_home_page()
        self.desktop_page = ConnectedDesktopView(
            engine=self.engine,
            run_async=self.run_async,
            on_disconnect=self.disconnect_device,
            on_back_main=lambda: self.pages.setCurrentIndex(0),
            on_report=self.generate_report,
        )

        self.pages.addWidget(self.home_page)
        self.pages.addWidget(self.desktop_page)
        self._refresh_device_list()

    def run_async(
        self,
        fn: Callable[..., Any],
        on_ok: Callable[[Any], None],
        on_err: Callable[[str], None],
        on_prog: Callable[[Any], None] | None = None,
        pass_progress: bool = False,
    ) -> None:
        if self._threads:
            on_err("Hay otra operación en curso; espere a que termine antes de iniciar una nueva.")
            return

        thread = QThread(self)
        worker = TaskWorker(fn, pass_progress=pass_progress)
        worker.moveToThread(thread)

        callbacks = TaskCallbacks(
            self,
            on_ok,
            on_err,
            on_prog,
            lambda: self._cleanup_thread(thread, callbacks),
        )

        if on_prog:
            worker.progress.connect(callbacks.handle_progress, Qt.ConnectionType.QueuedConnection)

        thread.started.connect(worker.run)
        worker.finished.connect(callbacks.handle_finished, Qt.ConnectionType.QueuedConnection)
        worker.failed.connect(callbacks.handle_failed, Qt.ConnectionType.QueuedConnection)

        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(callbacks.handle_thread_finished, Qt.ConnectionType.QueuedConnection)

        self._threads.append((thread, worker, callbacks))
        thread.start()

    def _cleanup_thread(self, thread: QThread, callbacks: TaskCallbacks) -> None:
        entry = next((item for item in self._threads if item[0] is thread), None)
        if entry is not None:
            self._threads.remove(entry)
            self._retired_threads.append(entry)

    def closeEvent(self, event) -> None:
        for thread, worker, callbacks in list(self._threads) + list(self._retired_threads):
            try:
                if thread.isRunning():
                    thread.quit()
                    thread.wait(5000)
            except RuntimeError:
                pass
        self._threads.clear()
        self._retired_threads.clear()
        for name in list(self.engine.sessions.keys()):
            sess = self.engine.sessions.pop(name, None)
            if sess:
                try:
                    sess.close()
                except Exception:
                    pass
        super().closeEvent(event)

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("TopBrandBar")
        header.setFixedHeight(64)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(24, 0, 24, 0)

        t_box = QVBoxLayout()
        lbl_t = QLabel("▤  MULTI DESK")
        lbl_t.setObjectName("BrandTitle")
        lbl_s = QLabel("Administración De Equipos")
        lbl_s.setObjectName("BrandSub")
        t_box.addWidget(lbl_t)
        t_box.addWidget(lbl_s)
        h_lay.addLayout(t_box)
        h_lay.addStretch()

        btn_sync = QPushButton("29. Sincronizar Pendientes")
        btn_sync.clicked.connect(self._sync_pending)
        h_lay.addWidget(btn_sync)

        btn_rep = QPushButton("30. Generar Informe (.log)")
        btn_rep.setObjectName("WarnBtn")
        btn_rep.clicked.connect(self.generate_report)
        h_lay.addWidget(btn_rep)

        btn_about = QPushButton("Acerca de")
        btn_about.clicked.connect(self._show_about)
        h_lay.addWidget(btn_about)
        layout.addWidget(header)

        split = QHBoxLayout()
        split.setContentsMargins(22, 22, 22, 22)
        split.setSpacing(20)

        # Panel izquierdo: Tus Datos (Acción 6)
        card_st = QFrame()
        card_st.setObjectName("CardPanel")
        card_st.setFixedWidth(330)
        st_lay = QVBoxLayout(card_st)
        st_lay.setContentsMargins(20, 20, 20, 20)
        st_lay.setSpacing(10)

        lbl_st = QLabel("Tus Datos (Acción 6)")
        lbl_st.setObjectName("SectionTitle")
        st_lay.addWidget(lbl_st)

        self.inp_st_name = QLineEdit()
        self.inp_st_name.setPlaceholderText("Nombre completo")
        self.inp_st_group = QLineEdit()
        self.inp_st_group.setPlaceholderText("Grupo (ej. 1LS141)")
        self.inp_st_id = QLineEdit()
        self.inp_st_id.setPlaceholderText("Identificador carpeta (ej. AMartinez)")

        btn_save_st = QPushButton("Guardar Identificación")
        btn_save_st.setObjectName("PrimaryBtn")
        btn_save_st.clicked.connect(self._save_student)

        self.lbl_st_status = QLabel("Estado: Pendiente de identificar")
        self.lbl_st_status.setStyleSheet("color: #f9e2af; font-size: 12px;")
        self.lbl_st_status.setWordWrap(True)

        st_lay.addWidget(QLabel("Nombre completo:"))
        st_lay.addWidget(self.inp_st_name)
        st_lay.addWidget(QLabel("Grupo:"))
        st_lay.addWidget(self.inp_st_group)
        st_lay.addWidget(QLabel("Identificador validado:"))
        st_lay.addWidget(self.inp_st_id)
        st_lay.addSpacing(6)
        st_lay.addWidget(btn_save_st)
        st_lay.addWidget(self.lbl_st_status)
        st_lay.addStretch()
        split.addWidget(card_st)

        # Panel derecho: Conexiones Disponibles (Acciones 1-5)
        card_cn = QFrame()
        card_cn.setObjectName("CardPanel")
        cn_lay = QVBoxLayout(card_cn)
        cn_lay.setContentsMargins(20, 20, 20, 20)
        cn_lay.setSpacing(12)

        top_cn = QHBoxLayout()
        lbl_cn = QLabel("Conexiones Disponibles")
        lbl_cn.setObjectName("SectionTitle")
        btn_add = QPushButton("+ Agregar Equipo")
        btn_add.setObjectName("SuccessBtn")
        btn_add.clicked.connect(self._add_device)
        top_cn.addWidget(lbl_cn)
        top_cn.addStretch()
        top_cn.addWidget(btn_add)
        cn_lay.addLayout(top_cn)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.dev_container = QWidget()
        self.dev_container.setStyleSheet("background: transparent;")
        self.dev_layout = QVBoxLayout(self.dev_container)
        self.dev_layout.setContentsMargins(0, 0, 0, 0)
        self.dev_layout.setSpacing(10)
        scroll.setWidget(self.dev_container)

        cn_lay.addWidget(scroll)
        split.addWidget(card_cn)
        layout.addLayout(split)
        return page

    def _refresh_device_list(self) -> None:
        while self.dev_layout.count():
            it = self.dev_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        for idx, dev in enumerate(self.devices):
            row = QFrame()
            row.setObjectName("DeviceRow")
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(14, 10, 14, 10)
            r_lay.setSpacing(8)

            badge = "#89b4fa" if dev.os_type == "Windows" else "#cba6f7"
            metrics_txt = ""
            if dev.last_metrics:
                metrics_txt = (
                    f"<br><span style='color:#94e2d5; font-size:11px;'>"
                    f"CPU: {dev.last_metrics.get('cpu_pct', 'N/D')}% | "
                    f"RAM: {dev.last_metrics.get('ram', 'N/D')} | "
                    f"Act: {dev.last_metrics.get('updated_at', '')}</span>"
                )

            lbl_info = QLabel(
                f"<b style='font-size:14px;'>{dev.name}</b> &nbsp; "
                f"<span style='color:#94e2d5;'>{dev.ip}</span> &nbsp; "
                f"<span style='color:{badge};'>[{dev.os_type}]</span><br>"
                f"<span style='color:#a6adc8; font-size:11px;'>Usuario: {dev.user} • {dev.description}</span>"
                f"{metrics_txt}"
            )

            lbl_st = QLabel("● Autenticado" if dev.connected else "○ Desconectado")
            lbl_st.setStyleSheet("color: #a6e3a1; font-weight: bold;" if dev.connected else "color: #a6adc8;")

            btn_edit = QPushButton("IP / Clave")
            btn_edit.clicked.connect(lambda _c=False, i=idx: self._edit_device(i))

            btn_conn = QPushButton("Conectado" if dev.connected else "Conn")
            btn_conn.setObjectName("SuccessBtn" if dev.connected else "PrimaryBtn")
            btn_conn.setDisabled(dev.connected)
            btn_conn.clicked.connect(lambda _c=False, i=idx: self.connect_device(i))

            btn_open = QPushButton("Escritorio")
            btn_open.setVisible(dev.connected)
            btn_open.clicked.connect(lambda _c=False, i=idx: self._open_desktop(i))

            btn_disc = QPushButton("Descón")
            btn_disc.setObjectName("DangerBtn")
            btn_disc.setDisabled(not dev.connected)
            btn_disc.clicked.connect(lambda _c=False, name=dev.name: self.disconnect_device(name))

            r_lay.addWidget(lbl_info, stretch=1)
            r_lay.addWidget(lbl_st)
            r_lay.addWidget(btn_edit)
            r_lay.addWidget(btn_open)
            r_lay.addWidget(btn_conn)
            r_lay.addWidget(btn_disc)
            self.dev_layout.addWidget(row)

        self.dev_layout.addStretch()

    def _save_student(self) -> None:
        try:
            res = self.engine.action_06_identify_student(
                self.inp_st_name.text(), self.inp_st_group.text(), self.inp_st_id.text()
            )
            self.lbl_st_status.setText(f"Identificado: {self.engine.student.summary()}")
            self.lbl_st_status.setStyleSheet("color: #a6e3a1; font-size: 12px;")
            QMessageBox.information(self, "Identificación guardada", res.summary)
        except Exception as exc:
            QMessageBox.warning(self, "Datos inválidos", str(exc))

    def _add_device(self) -> None:
        dlg = DeviceEditDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if any(d.name.lower() == dlg.result_device.name.lower() for d in self.devices):
                QMessageBox.warning(self, "Duplicado", "Ya existe un equipo con ese nombre.")
                return
            self.devices.append(dlg.result_device)
            self.store.save(self.devices)
            self._refresh_device_list()

    def _edit_device(self, idx: int) -> None:
        dlg = DeviceEditDialog(self, self.devices[idx])
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.devices[idx] = dlg.result_device
            self.store.save(self.devices)
            self._refresh_device_list()

    def connect_device(self, idx: int) -> None:
        if self._threads:
            QMessageBox.warning(self, "Operación en curso", "Espere a que termine la operación actual antes de conectar.")
            return
        if not self.engine.student.is_valid():
            QMessageBox.warning(
                self,
                "Identificación requerida",
                "Debe guardar primero su nombre, grupo e identificador en 'Tus Datos' (Acción 6).",
            )
            return

        dev = self.devices[idx]
        if not dev.password:
            pwd, ok = QInputDialog.getText(
                self,
                f"Autenticación en {dev.name}",
                f"Ingrese contraseña para {dev.user} ({dev.ip}):",
                QLineEdit.EchoMode.Password,
            )
            if not ok or not pwd:
                return
            dev.password = pwd

        def _do_connect() -> str:
            sess = create_session(dev)
            msg = sess.connect()
            self.engine.sessions[dev.name] = sess
            return msg

        def _on_ok(msg: str) -> None:
            dev.connected = True
            self._refresh_device_list()
            self._open_desktop(idx)
            QMessageBox.information(self.desktop_page, "Conexión autenticada (Acción 4)", msg)

        def _on_err(err: str) -> None:
            dev.password = ""
            QMessageBox.critical(self, "Error de conexión / autenticación", err)

        self.run_async(_do_connect, _on_ok, _on_err)

    def _open_desktop(self, idx: int) -> None:
        self.desktop_page.load_device(self.devices[idx])
        self.pages.setCurrentIndex(1)

    def disconnect_device(self, name: str) -> None:
        if self._threads:
            QMessageBox.warning(
                self,
                "Operación en curso",
                "Espere a que termine la operación actual antes de desconectar el equipo.",
            )
            return

        sess = self.engine.sessions.get(name)

        def _finish_disconnect() -> None:
            if sess and self.engine.sessions.get(name) is sess:
                self.engine.sessions.pop(name, None)
            for dev in self.devices:
                if dev.name == name:
                    dev.connected = False
            self._refresh_device_list()
            if self.pages.currentIndex() == 1:
                self.pages.setCurrentIndex(0)

        if sess:
            def _on_close_error(error: str) -> None:
                _finish_disconnect()
                QMessageBox.warning(self, "Desconexión", f"La sesión se cerró con un aviso: {error}")

            self.run_async(sess.close, lambda _result: _finish_disconnect(), _on_close_error)
            return

        for dev in self.devices:
            if dev.name == name:
                dev.connected = False
        self._refresh_device_list()
        if self.pages.currentIndex() == 1:
            self.pages.setCurrentIndex(0)

    def _sync_pending(self) -> None:
        msg = self.engine.sync_pending_records()
        QMessageBox.information(self, "Sincronización de historial (Acción 29)", msg)

    def generate_report(self) -> None:
        if not self.engine.student.is_valid():
            QMessageBox.warning(self, "Identificación requerida", "Registre primero los datos del estudiante.")
            return
        res = self.engine.action_30_generate_report(self.devices)
        QMessageBox.information(self, "Informe de Evaluación (.log)", res.summary)

    def _show_about(self) -> None:
        QMessageBox.information(
            self,
            "Acerca de MULTI DESK",
            "Herramienta de Monitoreo y Administración de Equipos\n"
            "Compatibilidad probada: Linux y Windows 11\n"
            "Protocolos: PSRP/WinRM (5985), SMB (445), SSH/SFTP (22)\n"
            "Desarrollado por Raúl Gómez",
        )


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(MOCHA_QSS)
    win = MultiDeskMainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()