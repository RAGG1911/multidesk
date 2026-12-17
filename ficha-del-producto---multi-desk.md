# Multi Desk — Ficha del Producto

## Descripción general

**Multi Desk** es una aplicación de escritorio multiplataforma (Linux y Windows) diseñada para centralizar la administración operativa de equipos Linux (como Raspberry Pi / Debian) y Windows (Windows 11 Pro) dentro de una red LAN aislada sin acceso a Internet.

Utiliza una interfaz gráfica basada en `PySide6` con estética **Catppuccin Mocha** y metáfora de escritorio con barra de tareas y accesos directos (`Sys`, `Red`, `Serv`, `Arch`) para ejecutar las 31 acciones operativas definidas en el manual de laboratorio.

---

## Público objetivo

* **Estudiantes y docentes de Sistemas Operativos, Redes o Administración de Servidores** que realizan prácticas en laboratorios físicos o redes locales cerradas (`192.168.10.0/24`).
* **Administradores de red o soporte técnico junior** que necesitan operar nodos heterogéneos (Linux y Windows) desde una sola consola sin depender de servicios en la nube.
* **Equipos de evaluación o práctica técnica** que requieren trazabilidad local de comandos, verificación de integridad de archivos y funcionamiento offline.

---

## Beneficios principales

* **Operación 100% offline en LAN:** No requiere conexión a Internet ni servidores externos; toda la comunicación ocurre directamente sobre SSH/SFTP, WinRM/PSRP y SMB dentro de la red local.
* **Gestión unificada Linux + Windows:** Permite administrar tanto nodos Debian/Raspberry Pi (`paramiko`) como estaciones Windows 11 (`pypsrp` y `smbprotocol`) desde una misma interfaz.
* **Seguridad básica de credenciales en sesión:** Las contraseñas residen únicamente en memoria durante la ejecución y **no** se serializan ni se almacenan en texto plano en `inventory.json`.
* **Trazabilidad e integridad integradas:** Incluye verificación mediante hash **SHA-256**, registros de actividad locales (`identificacion.txt`, `actividad.csv`, archivos `.log`) y cola de respaldo ante desconexiones (`pending_sync.json`).
* **Despliegue flexible:** Puede ejecutarse desde el código fuente en Linux o como ejecutable independiente (`.exe`) en Windows sin requerir instalación manual de Python.

---

## Limitaciones reales

* **Preparación previa obligatoria en los nodos:** Los equipos destino no son "plug and play"; requieren configuración previa (habilitar SSH/servicio TCP en Linux, o configurar WinRM/NTLM, reglas de firewall, recurso compartido SMB y servicio nativo `SemestralTCP` en Windows 11).
* **Dependencia de red local directa:** Está pensado para una LAN física estable (`192.168.10.0/24`); no incluye túneles, VPN ni acceso remoto seguro a través de Internet.
* **Ejecutable de Windows no firmado:** El `.exe` generado con PyInstaller puede disparar advertencias de Windows SmartScreen o falsos positivos de Windows Defender al ejecutarse por primera vez.
* **Sin cifrado HTTPS/TLS por defecto en WinRM:** En la configuración de laboratorio estándar, WinRM opera por HTTP en el puerto `5985` (con cifrado a nivel de mensaje de `pypsrp` / Negotiate), lo cual es adecuado para una LAN controlada pero no recomendable para redes expuestas o públicas.
* **Sin gestión multiusuario ni base de datos centralizada:** La configuración, el inventario y los logs se guardan de forma local en cada equipo donde corre la aplicación; no sincroniza estado automáticamente entre múltiples operadores.