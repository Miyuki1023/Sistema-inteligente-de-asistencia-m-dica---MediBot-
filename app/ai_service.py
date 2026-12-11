import json
import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from app.database import INFO_CENTRO, obtener_contexto_centro

load_dotenv(override=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def _get_client() -> genai.Client:
    load_dotenv(override=True)
    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key or "tu-clave" in api_key:
        raise ValueError("Configura una GEMINI_API_KEY válida en tu archivo .env")
    return genai.Client(api_key=api_key)


def _generar_con_respaldo(
    contents: Any,
    system_instruction: str,
    temperature: float = 0.0,
    json_mode: bool = False,
) -> str:
    """Invoca Gemini con reintentos automáticos ante límites de cuota (429) o saturación (503)."""
    client = _get_client()
    ultimo_error: Optional[Exception] = None

    config_kwargs: Dict[str, Any] = {
        "system_instruction": system_instruction,
        "temperature": temperature,
    }
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"

    for intento in range(3):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(**config_kwargs),
            )
            return response.text.strip()
        except errors.APIError as exc:
            ultimo_error = exc
            if exc.code == 429 and intento < 2:
                time.sleep(15)
                continue
            if exc.code in (500, 503) and intento < 2:
                time.sleep(2)
                continue
            raise

    raise RuntimeError(f"Error tras reintentos en Gemini: {ultimo_error}")


def _formatear_historial(
    historial: Optional[List[Dict[str, str]]], limite: int = 4
) -> List[types.Content]:
    """Convierte el historial del chat al formato Content de Gemini (user / model)."""
    if not historial:
        return []
    contenidos: List[types.Content] = []
    for msg in historial[-limite:]:
        rol = "model" if msg["role"] == "assistant" else "user"
        contenidos.append(
            types.Content(
                role=rol,
                parts=[types.Part.from_text(text=msg["content"])],
            )
        )
    return contenidos


def construir_system_prompt(contexto: str) -> str:
    """Construye el prompt de sistema con restricciones y delimitadores de contexto."""
    return (
        f"Eres MediBot, asistente virtual del {INFO_CENTRO['nombre']}. "
        "Solo respondes sobre horarios, especialidades, requisitos y turnos. "
        "No diagnosticas ni recomiendas tratamientos. "
        "Si detectas síntomas graves, indica acudir a emergencias. "
        "Si no tienes la información, deriva a recepción. "
        "Usa únicamente la información delimitada entre las etiquetas de contexto.\n\n"
        "<contexto>\n"
        f"{contexto}\n"
        "</contexto>"
    )


def clasificar_intencion(mensaje_usuario: str) -> str:
    """
    Paso 1 del encadenamiento: clasifica el mensaje en una de 4 categorías:
    'consulta_informativa', 'solicitud_turno', 'urgencia' u 'otra'.
    """
    prompt_clasificador = (
        "Clasifica la intención del siguiente mensaje de un paciente en exactamente una "
        "de estas etiquetas: consulta_informativa, solicitud_turno, urgencia, otra.\n"
        "- urgencia: menciona dolor de pecho, falta de aire, sangrado abundante, pérdida de "
        "conocimiento, fiebre muy alta persistente u otro síntoma de alarma.\n"
        "- solicitud_turno: quiere agendar, reservar, sacar o programar una cita o turno médico.\n"
        "- consulta_informativa: pregunta por horarios, especialidades, médicos, ubicación o requisitos.\n"
        "- otra: saludos generales, temas médicos de diagnóstico o consultas fuera del alcance.\n\n"
        'Responde únicamente en JSON con el formato: {"intencion": "<etiqueta>"}'
    )

    texto = _generar_con_respaldo(
        contents=mensaje_usuario,
        system_instruction=prompt_clasificador,
        temperature=0.0,
        json_mode=True,
    )
    data = json.loads(texto)
    return data.get("intencion", "otra")


def extraer_datos_turno(
    mensaje_usuario: str, historial: Optional[List[Dict[str, str]]] = None
) -> Dict[str, Any]:
    """
    Paso 2A del encadenamiento (solicitud_turno): aplica few-shot learning para extraer
    el objeto JSON con intencion, nombre, especialidad, fecha (AAAA-MM-DD) y hora (HH:MM).
    """
    fecha_actual = datetime.now().strftime("%Y-%m-%d")
    dia_semana = datetime.now().strftime("%A")

    prompt_extraccion = (
        f"Eres un extractor de datos de citas médicas. Hoy es {fecha_actual} ({dia_semana}). "
        "Extrae del mensaje (y del historial si aplica) los datos del turno en formato JSON estricto "
        "con las claves: intencion, nombre, especialidad, fecha (AAAA-MM-DD), hora (HH:MM en 24h), "
        "correo y telefono.\n"
        "Si algún dato no fue proporcionado aún, coloca null en ese campo.\n\n"
        "Ejemplos (Few-Shot):\n"
        "Usuario: 'Hola, soy Carlos Ruiz y quiero una cita en Cardiología para el 2026-12-15 a las 10 de la mañana.'\n"
        'Salida: {"intencion": "solicitud_turno", "nombre": "Carlos Ruiz", "especialidad": "Cardiología", '
        '"fecha": "2026-12-15", "hora": "10:00", "correo": null, "telefono": null}\n\n'
        "Usuario: 'Necesito turno con odontología mañana a las 3 pm, mi nombre es Ana Gómez, correo ana@mail.com y cel 987654321'\n"
        'Salida: {"intencion": "solicitud_turno", "nombre": "Ana Gómez", "especialidad": "Odontología", '
        '"fecha": "<fecha_de_manana_AAAA-MM-DD>", "hora": "15:00", "correo": "ana@mail.com", "telefono": "987654321"}'
    )

    contenidos = _formatear_historial(historial, limite=4)
    contenidos.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=mensaje_usuario)],
        )
    )

    texto = _generar_con_respaldo(
        contents=contenidos,
        system_instruction=prompt_extraccion,
        temperature=0.0,
        json_mode=True,
    )
    return json.loads(texto)


def responder_consulta(
    mensaje_usuario: str, historial: Optional[List[Dict[str, str]]] = None
) -> str:
    """Paso 2B del encadenamiento: responde consultas usando únicamente el contexto delimitado."""
    contexto = obtener_contexto_centro()
    system_prompt = construir_system_prompt(contexto)

    contenidos = _formatear_historial(historial, limite=6)
    contenidos.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=mensaje_usuario)],
        )
    )

    return _generar_con_respaldo(
        contents=contenidos,
        system_instruction=system_prompt,
        temperature=0.2,
        json_mode=False,
    )


def procesar_mensaje(
    mensaje_usuario: str, historial: Optional[List[Dict[str, str]]] = None
) -> Dict[str, Any]:
    """Orquesta la clasificación y la ejecución según la intención detectada."""
    intencion = clasificar_intencion(mensaje_usuario)

    if intencion == "urgencia":
        return {
            "intencion": "urgencia",
            "respuesta": (
                "⚠️ **Alerta de Urgencia:** Los síntomas que describes requieren atención médica inmediata. "
                "Por favor, acude de inmediato al área de **Emergencias (Pabellón B, atención 24 horas)** "
                "o comunícate al **106 (SAMU)**. MediBot no realiza diagnósticos ni atiende urgencias."
            ),
            "datos_turno": None,
        }

    if intencion == "solicitud_turno":
        datos = extraer_datos_turno(mensaje_usuario, historial)
        faltantes = [
            campo
            for campo in ("nombre", "especialidad", "fecha", "hora")
            if not datos.get(campo)
        ]
        if faltantes:
            respuesta = (
                "Con gusto te ayudo a agendar tu turno. Para completarlo, indícame por favor: "
                f"**{', '.join(faltantes)}** (y opcionalmente tu correo y teléfono para enviarte la confirmación)."
            )
        else:
            respuesta = "He extraído los datos de tu solicitud y estoy verificando disponibilidad..."

        return {
            "intencion": "solicitud_turno",
            "respuesta": respuesta,
            "datos_turno": datos,
        }

    respuesta = responder_consulta(mensaje_usuario, historial)
    return {
        "intencion": intencion,
        "respuesta": respuesta,
        "datos_turno": None,
    }


if __name__ == "__main__":
    pruebas = [
        "¿Qué especialidades atienden y cuál es su horario?",
        "Hola, soy Diego Morales y quiero sacar cita en Pediatría para el 2026-12-16 a las 11:00.",
        "Tengo un dolor muy fuerte en el pecho y me falta el aire.",
    ]
    for p in pruebas:
        print(f"\n>>> PACIENTE: {p}")
        resultado = procesar_mensaje(p)
        print(json.dumps(resultado, indent=2, ensure_ascii=False))