# Multi Desk

Aplicación de escritorio en Python (`PySide6`) con estética Catppuccin Mocha para la administración remota de nodos Linux (SSH/SFTP) y Windows (WinRM/PSRP y SMB) en una red LAN sin acceso a Internet.

---

## Instalación en Linux

En Linux, la aplicación se ejecuta clonando el repositorio de GitHub e instalando las dependencias desde el archivo de requerimientos (`requirements.txt` / `requirements.exe` según el archivo incluido en tu repo).

### 1. Requisitos previos

* Python 3.10 o superior
* `git`
* `pip` y soporte para entornos virtuales (`venv`)

### 2. Clonar el repositorio

```bash
git clone <URL_DEL_REPOSITORIO>
cd <CARPETA_DEL_REPOSITORIO>
```

### 3. Crear y activar un entorno virtual (recomendado)

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 4. Instalar dependencias

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

*(Si en tu repositorio el archivo de dependencias está guardado literalmente como `requirements.exe`, usa `pip install -r requirements.exe`).*

### 5. Ejecutar la aplicación

```bash
python multidesk_gui.py
```

---

## Instalación en Windows

En Windows, la aplicación está disponible como ejecutable listo para usar, sin necesidad de instalar Python ni librerías manualmente.

### 1. Descargar el ejecutable

1. Descarga el paquete de Windows (`MultiDesk.exe` o la carpeta comprimida `MultiDesk.zip`) desde la sección de **Releases** de GitHub.
2. Si descargaste un `.zip`, descomprímelo en una carpeta fija (por ejemplo, `C:\MultiDesk\`).

### 2. Ejecutar la aplicación

1. Abre la carpeta y haz doble clic en **`MultiDesk.exe`**.
2. Si Windows SmartScreen muestra una advertencia por ser una aplicación no firmada, haz clic en **Más información** → **Ejecutar de todas formas**.

> **Nota:** Los archivos de configuración, inventario (`inventory.json`), cola local (`pending_sync.json`), registro de actividad (`actividad.csv`, `identificacion.txt`) y la carpeta `logs/` se generan automáticamente en la misma carpeta donde se encuentra `MultiDesk.exe`.

---

## Notas de seguridad

* Las contraseñas de acceso a los nodos remotos residen **únicamente en memoria** durante la sesión y no se guardan en texto plano en disco (`inventory.json` las omite).