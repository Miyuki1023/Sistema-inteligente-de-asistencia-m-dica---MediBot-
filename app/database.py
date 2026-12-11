import os
import sqlite3
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
DB_PATH = os.getenv("DB_PATH", "data/medibot.db")

USE_POSTGRES = bool(DATABASE_URL)

INFO_CENTRO = {
    "nombre": "Centro de Salud Integral San Martín",
    "direccion": "Av. Grau 1450, Cercado de Lima",
    "horario_atencion": "Lunes a sábado de 08:00 a 19:00 (turnos cada hora)",
    "requisitos": "Presentar DNI físico o digital y acudir 15 minutos antes de la cita.",
    "telefono_recepcion": "(01) 428-9100",
    "emergencias": "Atención de emergencias las 24 horas en el Pabellón B o llamando al 106 (SAMU).",
}


def _normalizar(texto: str) -> str:
    """Elimina tildes y pasa a minúsculas para comparar especialidades sin errores."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return sin_tildes


def _get_conn_params() -> Dict[str, Any]:
    """Extrae parámetros de conexión de DATABASE_URL (formato Supabase/PostgreSQL)."""
    if not DATABASE_URL:
        return {}
    url = DATABASE_URL
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if "://" in url:
        url = url.split("://", 1)[1]
    if "@" in url:
        auth, hostpart = url.split("@", 1)
        if ":" in auth:
            user, password = auth.split(":", 1)
        else:
            user, password = auth, ""
    else:
        hostpart = url
        user, password = "", ""
    if "/" in hostpart:
        hostport, dbname = hostpart.split("/", 1)
    else:
        hostport, dbname = hostpart, ""
    # Quitar parámetros de query (ej. ?sslmode=require) del dbname
    if "?" in dbname:
        dbname = dbname.split("?", 1)[0]
    if ":" in hostport:
        host, port = hostport.split(":", 1)
    else:
        host, port = hostport, "5432"
    return {
        "dbname": dbname,
        "user": user,
        "password": password,
        "host": host,
        "port": port,
        "sslmode": "require",
    }


def get_connection():
    """Retorna una conexión a PostgreSQL (Supabase) si DATABASE_URL está definido,
    de lo contrario a SQLite local."""
    if USE_POSTGRES:
        import psycopg2

        params = _get_conn_params()
        conn = psycopg2.connect(**params)
        conn.autocommit = False
        return conn
    else:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn


def _fetch_all(cursor) -> List[Dict[str, Any]]:
    """Convierte filas a lista de diccionarios, compatible con sqlite3 y psycopg2."""
    if USE_POSTGRES:
        cols = [desc[0] for desc in cursor.description]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]
    else:
        return [dict(row) for row in cursor.fetchall()]


def _fetch_one(cursor) -> Optional[Dict[str, Any]]:
    """Convierte una fila a diccionario, compatible con sqlite3 y psycopg2."""
    if USE_POSTGRES:
        cols = [desc[0] for desc in cursor.description]
        row = cursor.fetchone()
        return dict(zip(cols, row)) if row else None
    else:
        row = cursor.fetchone()
        return dict(row) if row else None


def _last_insert_id(cursor) -> int:
    """Obtiene el ID del último insert, compatible con sqlite3 y psycopg2."""
    if USE_POSTGRES:
        row = cursor.fetchone()
        return row[0] if row else 0
    else:
        return cursor.lastrowid


def init_db() -> None:
    """Crea las tablas del modelo y carga datos simulados si la BD está vacía."""
    with get_connection() as conn:
        cursor = conn.cursor()

        if USE_POSTGRES:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pacientes (
                    id SERIAL PRIMARY KEY,
                    nombre TEXT NOT NULL,
                    correo TEXT NOT NULL,
                    telefono TEXT NOT NULL
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS especialidades (
                    id SERIAL PRIMARY KEY,
                    nombre TEXT NOT NULL UNIQUE
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS medicos (
                    id SERIAL PRIMARY KEY,
                    nombre TEXT NOT NULL,
                    especialidad_id INTEGER NOT NULL,
                    FOREIGN KEY (especialidad_id) REFERENCES especialidades(id)
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS turnos (
                    id SERIAL PRIMARY KEY,
                    paciente_id INTEGER NOT NULL,
                    medico_id INTEGER NOT NULL,
                    fecha TEXT NOT NULL,
                    hora TEXT NOT NULL,
                    estado TEXT NOT NULL DEFAULT 'confirmado',
                    canal TEXT NOT NULL DEFAULT 'Web',
                    FOREIGN KEY (paciente_id) REFERENCES pacientes(id),
                    FOREIGN KEY (medico_id) REFERENCES medicos(id)
                );
            """)
        else:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pacientes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL,
                    correo TEXT NOT NULL,
                    telefono TEXT NOT NULL
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS especialidades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL UNIQUE
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS medicos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL,
                    especialidad_id INTEGER NOT NULL,
                    FOREIGN KEY (especialidad_id) REFERENCES especialidades(id)
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS turnos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paciente_id INTEGER NOT NULL,
                    medico_id INTEGER NOT NULL,
                    fecha TEXT NOT NULL,
                    hora TEXT NOT NULL,
                    estado TEXT NOT NULL DEFAULT 'confirmado',
                    canal TEXT NOT NULL DEFAULT 'Web',
                    FOREIGN KEY (paciente_id) REFERENCES pacientes(id),
                    FOREIGN KEY (medico_id) REFERENCES medicos(id)
                );
            """)

        conn.commit()
    seed_data()


def seed_data() -> None:
    """Inserta especialidades, médicos, pacientes y turnos ficticios iniciales."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM especialidades")
        count = cursor.fetchone()[0]
        if count > 0:
            return

        especialidades = [
            "Medicina General",
            "Pediatría",
            "Ginecología",
            "Odontología",
            "Cardiología",
        ]
        if USE_POSTGRES:
            cursor.executemany(
                "INSERT INTO especialidades (nombre) VALUES (%s)",
                [(esp,) for esp in especialidades],
            )
        else:
            cursor.executemany(
                "INSERT INTO especialidades (nombre) VALUES (?)",
                [(esp,) for esp in especialidades],
            )

        medicos = [
            ("Dr. Carlos Mendoza", 1),
            ("Dra. Elena Quispe", 1),
            ("Dra. Valeria Paredes", 2),
            ("Dra. Sofía Huamán", 3),
            ("Dr. Javier Rojas", 4),
            ("Dr. Andrés Valverde", 5),
        ]
        if USE_POSTGRES:
            cursor.executemany(
                "INSERT INTO medicos (nombre, especialidad_id) VALUES (%s, %s)",
                medicos,
            )
        else:
            cursor.executemany(
                "INSERT INTO medicos (nombre, especialidad_id) VALUES (?, ?)",
                medicos,
            )

        pacientes = [
            ("Lucía Fernández", "lucia.fernandez@ejemplo.com", "51987654321"),
            ("Mateo Salazar", "mateo.salazar@ejemplo.com", "51912345678"),
            ("Camila Torres", "camila.torres@ejemplo.com", "51945678912"),
            ("Diego Castillo", "diego.castillo@ejemplo.com", "51978912345"),
            ("Mariana Ríos", "mariana.rios@ejemplo.com", "51932165498"),
            ("Jorge Chávez", "jorge.chavez@ejemplo.com", "51965498732"),
        ]
        if USE_POSTGRES:
            cursor.executemany(
                "INSERT INTO pacientes (nombre, correo, telefono) VALUES (%s, %s, %s)",
                pacientes,
            )
        else:
            cursor.executemany(
                "INSERT INTO pacientes (nombre, correo, telefono) VALUES (?, ?, ?)",
                pacientes,
            )

        hoy = datetime.now().strftime("%Y-%m-%d")
        manana = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

        turnos_iniciales = [
            (1, 1, hoy, "09:00", "confirmado", "Web"),
            (2, 3, hoy, "10:00", "confirmado", "WhatsApp"),
            (3, 4, hoy, "10:00", "confirmado", "Web"),
            (4, 5, hoy, "11:00", "pendiente", "WhatsApp"),
            (5, 6, hoy, "11:00", "confirmado", "Web"),
            (6, 2, hoy, "16:00", "cancelado", "Web"),
            (1, 3, manana, "09:00", "confirmado", "WhatsApp"),
            (2, 1, manana, "10:00", "confirmado", "Web"),
            (3, 5, manana, "15:00", "pendiente", "Web"),
            (4, 6, manana, "16:00", "confirmado", "WhatsApp"),
        ]
        if USE_POSTGRES:
            cursor.executemany(
                """
                INSERT INTO turnos (paciente_id, medico_id, fecha, hora, estado, canal)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                turnos_iniciales,
            )
        else:
            cursor.executemany(
                """
                INSERT INTO turnos (paciente_id, medico_id, fecha, hora, estado, canal)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                turnos_iniciales,
            )
        conn.commit()


def obtener_contexto_centro() -> str:
    """Devuelve el contexto estructurado del centro para inyectar en el prompt del chatbot."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.nombre AS especialidad, m.nombre AS medico
            FROM medicos m
            JOIN especialidades e ON m.especialidad_id = e.id
            ORDER BY e.id, m.id
        """)
        filas = _fetch_all(cursor)

    por_esp: Dict[str, List[str]] = {}
    for f in filas:
        por_esp.setdefault(f["especialidad"], []).append(f["medico"])

    listado_esp = "\n".join(
        f"- {esp}: {', '.join(meds)}" for esp, meds in por_esp.items()
    )

    return (
        f"Centro: {INFO_CENTRO['nombre']}\n"
        f"Dirección: {INFO_CENTRO['direccion']}\n"
        f"Horario de atención: {INFO_CENTRO['horario_atencion']}\n"
        f"Requisitos para la cita: {INFO_CENTRO['requisitos']}\n"
        f"Teléfono de recepción: {INFO_CENTRO['telefono_recepcion']}\n"
        f"Urgencias: {INFO_CENTRO['emergencias']}\n"
        f"Especialidades y médicos disponibles:\n{listado_esp}"
    )


def verificar_disponibilidad(
    especialidad: str, fecha: str, hora: str
) -> Tuple[bool, Optional[int], Optional[str], str]:
    """
    Comprueba si existe al menos un médico libre para la especialidad, fecha y hora dadas.
    Retorna: (disponible, medico_id, medico_nombre, mensaje)
    """
    esp_norm = _normalizar(especialidad)
    placeholder = "%s" if USE_POSTGRES else "?"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, nombre FROM especialidades")
        especialidades = _fetch_all(cursor)
        esp_match = next(
            (e for e in especialidades if _normalizar(e["nombre"]) == esp_norm),
            None,
        )
        if not esp_match:
            disponibles = ", ".join(e["nombre"] for e in especialidades)
            return False, None, None, f"La especialidad '{especialidad}' no está disponible. Opciones: {disponibles}."

        cursor.execute(
            f"SELECT id, nombre FROM medicos WHERE especialidad_id = {placeholder}",
            (esp_match["id"],),
        )
        medicos = _fetch_all(cursor)

        for med in medicos:
            cursor.execute(
                f"""
                SELECT COUNT(*) FROM turnos
                WHERE medico_id = {placeholder} AND fecha = {placeholder} AND hora = {placeholder} AND estado != 'cancelado'
                """,
                (med["id"], fecha, hora),
            )
            row = cursor.fetchone()
            ocupado = row[0] if row else 0

            if ocupado == 0:
                return True, med["id"], med["nombre"], f"Horario disponible con {med['nombre']}."

    return False, None, None, f"No hay cupos libres en {esp_match['nombre']} para el {fecha} a las {hora}."


def registrar_turno(
    nombre_paciente: str,
    correo: str,
    telefono: str,
    especialidad: str,
    fecha: str,
    hora: str,
    canal: str = "Web",
) -> Dict[str, Any]:
    """Valida disponibilidad, registra o reutiliza al paciente e inserta el turno."""
    disponible, medico_id, medico_nombre, mensaje = verificar_disponibilidad(
        especialidad, fecha, hora
    )
    if not disponible or medico_id is None:
        return {"ok": False, "mensaje": mensaje}

    placeholder = "%s" if USE_POSTGRES else "?"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"SELECT id FROM pacientes WHERE correo = {placeholder} OR telefono = {placeholder}",
            (correo.strip(), telefono.strip()),
        )
        paciente = _fetch_one(cursor)

        if paciente:
            paciente_id = paciente["id"]
        else:
            cursor.execute(
                f"INSERT INTO pacientes (nombre, correo, telefono) VALUES ({placeholder}, {placeholder}, {placeholder})",
                (nombre_paciente.strip(), correo.strip(), telefono.strip()),
            )
            if USE_POSTGRES:
                # Obtener el ID del paciente recién insertado sin RETURNING
                cursor.execute(
                    f"SELECT id FROM pacientes WHERE correo = {placeholder} AND telefono = {placeholder} ORDER BY id DESC LIMIT 1",
                    (correo.strip(), telefono.strip()),
                )
                row = cursor.fetchone()
                paciente_id = row[0] if row else 0
            else:
                paciente_id = cursor.lastrowid

        cursor.execute(
            f"""
            INSERT INTO turnos (paciente_id, medico_id, fecha, hora, estado, canal)
            VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder}, 'confirmado', {placeholder})
            """,
            (paciente_id, medico_id, fecha, hora, canal),
        )
        if USE_POSTGRES:
            row = cursor.fetchone()
            turno_id = row[0] if row else 0
        else:
            turno_id = cursor.lastrowid
        conn.commit()

    return {
        "ok": True,
        "turno_id": turno_id,
        "paciente": nombre_paciente.strip(),
        "correo": correo.strip(),
        "telefono": telefono.strip(),
        "especialidad": especialidad,
        "medico": medico_nombre,
        "fecha": fecha,
        "hora": hora,
        "estado": "confirmado",
        "canal": canal,
        "mensaje": f"Turno #{turno_id} confirmado con {medico_nombre} ({especialidad}) el {fecha} a las {hora}.",
    }


def listar_turnos(fecha: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lista los turnos registrados con datos de paciente, médico y especialidad."""
    query = """
        SELECT
            t.id,
            p.nombre AS paciente,
            p.correo,
            p.telefono,
            e.nombre AS especialidad,
            m.nombre AS medico,
            t.fecha,
            t.hora,
            t.estado,
            t.canal
        FROM turnos t
        JOIN pacientes p ON t.paciente_id = p.id
        JOIN medicos m ON t.medico_id = m.id
        JOIN especialidades e ON m.especialidad_id = e.id
    """
    placeholder = "%s" if USE_POSTGRES else "?"
    params: Tuple[Any, ...] = ()
    if fecha:
        query += f" WHERE t.fecha = {placeholder}"
        params = (fecha,)
    query += " ORDER BY t.fecha ASC, t.hora ASC"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        filas = _fetch_all(cursor)
    return filas


def actualizar_estado_turno(turno_id: int, nuevo_estado: str) -> bool:
    """Actualiza el estado de un turno (confirmado, pendiente, cancelado)."""
    if nuevo_estado not in ("confirmado", "pendiente", "cancelado"):
        return False
    placeholder = "%s" if USE_POSTGRES else "?"
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"UPDATE turnos SET estado = {placeholder} WHERE id = {placeholder}",
            (nuevo_estado, turno_id),
        )
        conn.commit()
        return cursor.rowcount > 0


def obtener_metricas() -> Dict[str, Any]:
    """Agrupa indicadores para el dashboard de Streamlit."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM turnos")
        row = cursor.fetchone()
        total = row[0] if row else 0

        cursor.execute("""
            SELECT e.nombre AS especialidad, COUNT(t.id) AS cantidad
            FROM turnos t
            JOIN medicos m ON t.medico_id = m.id
            JOIN especialidades e ON m.especialidad_id = e.id
            GROUP BY e.nombre
            ORDER BY cantidad DESC
        """)
        por_especialidad = _fetch_all(cursor)

        cursor.execute("""
            SELECT canal, COUNT(*) AS cantidad
            FROM turnos
            GROUP BY canal
        """)
        por_canal = _fetch_all(cursor)

        cursor.execute("""
            SELECT estado, COUNT(*) AS cantidad
            FROM turnos
            GROUP BY estado
        """)
        por_estado = _fetch_all(cursor)

        cursor.execute("""
            SELECT hora, COUNT(*) AS cantidad
            FROM turnos
            GROUP BY hora
            ORDER BY hora ASC
        """)
        por_hora = _fetch_all(cursor)

    return {
        "total_turnos": total,
        "por_especialidad": por_especialidad,
        "por_canal": por_canal,
        "por_estado": por_estado,
        "por_hora": por_hora,
    }


if __name__ == "__main__":
    init_db()
    turnos = listar_turnos()
    db_type = "PostgreSQL (Supabase)" if USE_POSTGRES else f"SQLite ({DB_PATH})"
    print(f"Base de datos inicializada ({db_type}). Turnos cargados: {len(turnos)}")
    if turnos:
        print("Ejemplo de verificación:", verificar_disponibilidad("Cardiología", turnos[0]["fecha"], "10:00"))