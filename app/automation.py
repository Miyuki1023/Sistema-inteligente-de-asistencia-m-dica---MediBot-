import time
from typing import Any, Dict, List, Optional
from app.ai_service import procesar_mensaje
from app.database import registrar_turno
from app.email_service import enviar_correo_confirmacion
from app.whatsapp_service import notificar_turno_whatsapp


def ejecutar_agendamiento(
    datos: Dict[str, Any], canal: str = "Web"
) -> Dict[str, Any]:
    """
    Valida datos, registra el turno en SQLite, dispara correo + WhatsApp
    y mide el tiempo total del flujo automatizado.
    """
    inicio = time.perf_counter()

    nombre = (datos.get("nombre") or "").strip()
    especialidad = (datos.get("especialidad") or "").strip()
    fecha = (datos.get("fecha") or "").strip()
    hora = (datos.get("hora") or "").strip()
    correo = (datos.get("correo") or "sin-correo@ejemplo.com").strip()
    telefono = (datos.get("telefono") or "").strip()

    if not all([nombre, especialidad, fecha, hora]):
        return {
            "ok": False,
            "mensaje": "Faltan datos obligatorios (nombre, especialidad, fecha u hora).",
            "tiempo_segundos": round(time.perf_counter() - inicio, 2),
        }

    resultado_bd = registrar_turno(
        nombre_paciente=nombre,
        correo=correo,
        telefono=telefono or "No registrado",
        especialidad=especialidad,
        fecha=fecha,
        hora=hora,
        canal=canal,
    )

    if not resultado_bd["ok"]:
        return {
            "ok": False,
            "mensaje": resultado_bd["mensaje"],
            "tiempo_segundos": round(time.perf_counter() - inicio, 2),
        }

    notificaciones: Dict[str, str] = {}

    if correo and "sin-correo@" not in correo:
        res_mail = enviar_correo_confirmacion(resultado_bd)
        notificaciones["correo"] = res_mail["mensaje"]
    else:
        notificaciones["correo"] = "No se proporcionó correo electrónico."

    if telefono:
        res_wsp = notificar_turno_whatsapp(resultado_bd)
        notificaciones["whatsapp"] = res_wsp["mensaje"]
    else:
        notificaciones["whatsapp"] = "No se proporcionó número de WhatsApp."

    tiempo_total = round(time.perf_counter() - inicio, 2)

    return {
        "ok": True,
        "mensaje": resultado_bd["mensaje"],
        "turno": resultado_bd,
        "notificaciones": notificaciones,
        "tiempo_segundos": tiempo_total,
    }


def gestionar_mensaje_chat(
    mensaje_usuario: str, historial: Optional[List[Dict[str, str]]] = None
) -> Dict[str, Any]:
    """
    Procesa un mensaje desde el chat de Streamlit y ejecuta automáticamente
    la reserva si el paciente entregó todos los datos requeridos.
    """
    inicio = time.perf_counter()
    resultado_ia = procesar_mensaje(mensaje_usuario, historial)
    intencion = resultado_ia["intencion"]
    datos = resultado_ia.get("datos_turno")

    if intencion == "solicitud_turno" and datos:
        campos_ok = all(
            datos.get(c) for c in ("nombre", "especialidad", "fecha", "hora")
        )
        if campos_ok:
            agendamiento = ejecutar_agendamiento(datos, canal="Web")
            tiempo_total = round(time.perf_counter() - inicio, 2)

            if agendamiento["ok"]:
                turno = agendamiento["turno"]
                notif = agendamiento["notificaciones"]
                respuesta_final = (
                    f"✅ **{agendamiento['mensaje']}**\n\n"
                    f"- **Paciente:** {turno['paciente']}\n"
                    f"- **Especialidad:** {turno['especialidad']} ({turno['medico']})\n"
                    f"- **Fecha y hora:** {turno['fecha']} a las {turno['hora']}\n"
                    f"- **Correo:** {notif['correo']}\n"
                    f"- **WhatsApp:** {notif['whatsapp']}\n\n"
                    f"⏱️ *Procesado y registrado automáticamente en {tiempo_total} s.*"
                )
            else:
                respuesta_final = f"⚠️ No se pudo registrar el turno: {agendamiento['mensaje']}"

            return {
                "intencion": intencion,
                "respuesta": respuesta_final,
                "datos_turno": datos,
                "agendamiento": agendamiento,
                "tiempo_segundos": tiempo_total,
            }

    tiempo_total = round(time.perf_counter() - inicio, 2)
    return {
        "intencion": intencion,
        "respuesta": resultado_ia["respuesta"],
        "datos_turno": datos,
        "agendamiento": None,
        "tiempo_segundos": tiempo_total,
    }