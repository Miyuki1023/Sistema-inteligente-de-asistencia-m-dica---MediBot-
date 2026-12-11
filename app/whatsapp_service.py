import os
import re
from typing import Any, Dict
import requests
from dotenv import load_dotenv

load_dotenv()

WAHA_API_URL = os.getenv("WAHA_API_URL", "").rstrip("/")
WAHA_SESSION = os.getenv("WAHA_SESSION", "default")
WAHA_API_KEY = os.getenv("WAHA_API_KEY", "medibot123")


def formatear_chat_id(telefono: str) -> str:
    """Convierte un número telefónico al formato requerido por WAHA (51XXXXXXXXX@c.us)."""
    digitos = re.sub(r"\D", "", telefono)
    if len(digitos) == 9 and digitos.startswith("9"):
        digitos = f"51{digitos}"
    return f"{digitos}@c.us"


def enviar_texto_whatsapp(telefono: str, texto: str) -> Dict[str, Any]:
    """Envía un mensaje de texto a través de la API REST de WAHA."""
    url = f"{WAHA_API_URL}/api/sendText"
    headers = {
        "Content-Type": "application/json",
        "X-Api-Key": WAHA_API_KEY,
    }
    payload = {
        "session": WAHA_SESSION,
        "chatId": formatear_chat_id(telefono),
        "text": texto,
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=15)
        if response.status_code in (200, 201):
            return {"ok": True, "mensaje": "Mensaje de WhatsApp enviado correctamente."}
        return {
            "ok": False,
            "mensaje": f"Error WAHA ({response.status_code}): {response.text}",
        }
    except requests.RequestException as exc:
        return {"ok": False, "mensaje": f"No se pudo conectar con WAHA: {exc}"}


def notificar_turno_whatsapp(datos_turno: Dict[str, Any]) -> Dict[str, Any]:
    """Envía la confirmación inmediata y el recordatorio automático del turno."""
    telefono = datos_turno["telefono"]
    paciente = datos_turno["paciente"]
    especialidad = datos_turno["especialidad"]
    medico = datos_turno["medico"]
    fecha = datos_turno["fecha"]
    hora = datos_turno["hora"]
    turno_id = datos_turno.get("turno_id", "N/A")

    msg_confirmacion = (
        f"*Centro de Salud Integral San Martín - Confirmación de Cita*\n\n"
        f"Hola *{paciente}*, tu turno ha sido registrado con éxito:\n"
        f"• *Código:* #{turno_id}\n"
        f"• *Especialidad:* {especialidad}\n"
        f"• *Médico:* {medico}\n"
        f"• *Fecha:* {fecha}\n"
        f"• *Hora:* {hora}\n\n"
        f"_Recuerda presentar tu DNI y acudir 15 minutos antes._"
    )

    msg_recordatorio = (
        f"*Recordatorio Automático - MediBot*\n"
        f"Te recordamos tu cita de *{especialidad}* con *{medico}* "
        f"programada para el *{fecha} a las {hora}*. "
        f"Si necesitas reprogramar, escríbenos por este medio."
    )

    res_conf = enviar_texto_whatsapp(telefono, msg_confirmacion)
    if not res_conf["ok"]:
        return res_conf

    res_rec = enviar_texto_whatsapp(telefono, msg_recordatorio)
    return {
        "ok": res_rec["ok"],
        "mensaje": "Confirmación y recordatorio enviados por WhatsApp."
        if res_rec["ok"]
        else res_rec["mensaje"],
    }


if __name__ == "__main__":
    # Reemplaza con tu número real de prueba (9 dígitos o con 51) para generar la Figura 5
    numero_prueba = "51936693905"
    turno_demo = {
        "turno_id": 101,
        "paciente": "Gonzalo Raya",
        "telefono": numero_prueba,
        "especialidad": "Medicina General",
        "medico": "Dr. Carlos Mendoza",
        "fecha": "2026-12-15",
        "hora": "10:00",
    }
    print(notificar_turno_whatsapp(turno_demo))