import os
import json
import logging
from typing import Any, Dict, Optional
from flask import Flask, request, jsonify
from dotenv import load_dotenv

from app.ai_service import procesar_mensaje
from app.automation import ejecutar_agendamiento, gestionar_mensaje_chat
from app.whatsapp_service import enviar_texto_whatsapp, formatear_chat_id

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Historial simple en memoria por número de teléfono (para contexto de conversación)
_historiales: Dict[str, list] = {}

WEBHOOK_VERIFY_TOKEN = os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "medibot_webhook_2026")
WAHA_SESSION = os.getenv("WAHA_SESSION", "default")


def _obtener_historial(telefono: str) -> list:
    return _historiales.setdefault(telefono, [])


def _guardar_historial(telefono: str, historial: list) -> None:
    _historiales[telefono] = historial[-10:]  # mantiene los últimos 10 mensajes


def _extraer_texto_mensaje(payload: Dict[str, Any]) -> Optional[str]:
    """Intenta extraer el texto del mensaje desde distintos formatos de webhook de WAHA."""
    # Formato común de WAHA
    if isinstance(payload, dict):
        # Ruta directa
        if payload.get("text"):
            return payload["text"]
        # Anidado en mensaje
        mensaje = payload.get("mensaje") or payload.get("message") or {}
        if isinstance(mensaje, dict) and mensaje.get("text"):
            return mensaje["text"]
        # body raw
        body = payload.get("body") or payload.get("data")
        if isinstance(body, dict) and body.get("text"):
            return body["text"]
    return None


def _extraer_telefono(payload: Dict[str, Any]) -> Optional[str]:
    """Extrae el número de teléfono del remitente desde el webhook."""
    if not isinstance(payload, dict):
        return None
    for campo in ("from", "chatId", "remitente", "sender", "numero", "telefono"):
        valor = payload.get(campo)
        if valor:
            return str(valor)
    # Anidado
    contacto = payload.get("contacto") or payload.get("contact") or payload.get("remitente_detalle")
    if isinstance(contacto, dict):
        for campo in ("waId", "phone", "numero", "telefono"):
            if contacto.get(campo):
                return str(contacto[campo])
    return None


@app.route("/webhook/whatsapp", methods=["GET"])
def verificar_webhook():
    """Verificación del webhook (WAHA puede requerir un token de verificación)."""
    token = request.args.get("hub.verify_token") or request.args.get("verify_token")
    challenge = request.args.get("hub.challenge") or request.args.get("challenge")
    if token == WEBHOOK_VERIFY_TOKEN and challenge:
        logger.info("Webhook verificado correctamente")
        return challenge, 200
    return jsonify({"status": "ok", "message": "Webhook de MediBot activo"}), 200


@app.route("/webhook/whatsapp", methods=["POST"])
def recibir_mensaje():
    """
    Endpoint que WAHA llama cuando llega un mensaje a tu número +51 936 693 905.
    Procesa el mensaje con Gemini, agenda turno si corresponde, y responde por WhatsApp.
    """
    try:
        payload = request.get_json(force=True, silent=True) or {}
        logger.info(f"Webhook recibido: {json.dumps(payload, ensure_ascii=False)[:500]}")

        texto = _extraer_texto_mensaje(payload)
        telefono_raw = _extraer_telefono(payload)

        if not texto or not telefono_raw:
            return jsonify({"status": "ignorado", "razon": "sin texto o telefono"}), 200

        # Normaliza el número para WAHA (ej: 51936693905@c.us -> 51936693905)
        telefono_limpio = formatear_chat_id(telefono_raw).replace("@c.us", "")

        # Si el mensaje viene del propio bot, no responderse a sí mismo
        admin_number = os.getenv("WHATSAPP_ADMIN_NUMBER", "")
        if telefono_limpio == admin_number:
            return jsonify({"status": "ignorado", "razon": "mensaje del administrador"}), 200

        historial = _obtener_historial(telefono_limpio)

        # Procesa con tu IA existente (misma lógica que Streamlit)
        resultado = gestionar_mensaje_chat(texto, historial)

        # Respuesta de texto al paciente
        respuesta_texto = resultado.get("respuesta", "¡Hola! Soy MediBot. ¿En qué puedo ayudarte?")

        # Si se agendó un turno completo, ya se envió correo y WhatsApp de confirmación
        # dentro de ejecutar_agendamiento. Aun así, enviamos la respuesta conversacional.
        enviar_texto_whatsapp(telefono_limpio, respuesta_texto)

        # Actualiza historial para contexto de la conversación
        historial.append({"role": "user", "content": texto})
        historial.append({"role": "assistant", "content": respuesta_texto})
        _guardar_historial(telefono_limpio, historial)

        return jsonify({
            "status": "procesado",
            "intencion": resultado.get("intencion"),
            "respuesta_enviada": respuesta_texto[:100],
        }), 200

    except Exception as exc:
        logger.exception(f"Error procesando webhook: {exc}")
        return jsonify({"status": "error", "mensaje": str(exc)}), 500


if __name__ == "__main__":
    puerto = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=puerto, debug=True)
