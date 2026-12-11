import os
import sys
from datetime import date, timedelta
from pathlib import Path

# Asegura que el paquete 'app' sea importable al ejecutar streamlit run app/main.py
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd
import plotly.express as px
import streamlit as st
from app.automation import ejecutar_agendamiento, gestionar_mensaje_chat
from app.database import (
    INFO_CENTRO,
    actualizar_estado_turno,
    init_db,
    listar_turnos,
    obtener_metricas,
)

# Configuración para despliegue en Render (puerto dinámico)
PORT = int(os.getenv("PORT", "8501"))

st.set_page_config(
    page_title="MediBot | Centro de Salud Integral San Martín",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Estilos limpios para tarjetas métricas y acentos institucionales
st.markdown(
    """
    <style>
        .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
        div[data-testid="stMetric"] {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            border-left: 4px solid #0f766e;
            padding: 14px 18px;
            border-radius: 8px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

init_db()

# --- Verificación de configuración de notificaciones (despliegue) ---
# El archivo .env no se sube al repositorio, así que en Render las credenciales
# deben definirse como variables de entorno. Si faltan, avisamos explícitamente
# para no dejar que los mensajes fallen silenciosamente.
_smtp_user = os.getenv("SMTP_USER", "")
_smtp_password = os.getenv("SMTP_PASSWORD", "")
_smtp_configured = bool(
    _smtp_user
    and _smtp_password
    and "tu_correo" not in _smtp_user
    and "tu-contraseña" not in _smtp_password
)
_waha_configured = bool(os.getenv("WAHA_API_URL"))

if not _smtp_configured or not _waha_configured:
    with st.sidebar:
        st.divider()
        st.error("⚠️ Notificaciones incompletas en este entorno")
        if not _smtp_configured:
            st.caption(
                "📧 Correo: faltan SMTP_USER / SMTP_PASSWORD válidas en las variables de entorno."
            )
        if not _waha_configured:
            st.caption(
                "💬 WhatsApp: falta WAHA_API_URL en las variables de entorno."
            )
        st.caption(
            "Los turnos se registran, pero los mensajes de confirmación no se envían "
            "hasta configurar las credenciales en Render (Environment Variables)."
        )

# --- Barra lateral ---
with st.sidebar:
    st.title("🏥 MediBot")
    st.caption(INFO_CENTRO["nombre"])
    st.divider()

    vista = st.radio(
        "Navegación",
        [
            "💬 Chat de Atención",
            "📅 Gestión de Turnos",
            "📊 Panel de Indicadores",
        ],
    )

    st.divider()
    st.markdown("**Información rápida**")
    st.caption(f"📍 {INFO_CENTRO['direccion']}")
    st.caption(f"🕒 {INFO_CENTRO['horario_atencion']}")
    st.caption(f"🚨 Emergencias 24h: Pabellón B / 106")


# ==============================================================================
# VISTA 1: CHAT DE ATENCIÓN EN TIEMPO REAL
# ==============================================================================
if vista == "💬 Chat de Atención":
    st.subheader("Asistente Virtual de Atención y Programación de Turnos")
    st.caption(
        "Consulta horarios, especialidades y requisitos, o solicita tu cita indicando "
        "nombre, especialidad, fecha, hora, correo y teléfono."
    )

    if "mensajes" not in st.session_state:
        st.session_state.mensajes = [
            {
                "role": "assistant",
                "content": (
                    f"¡Hola! Soy **MediBot**, asistente virtual del **{INFO_CENTRO['nombre']}**. "
                    "¿En qué puedo ayudarte hoy? Puedes consultarme por nuestras especialidades "
                    "y horarios, o pedirme agendar un turno médico."
                ),
            }
        ]

    for msg in st.session_state.mensajes:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    prompt = st.chat_input("Escribe tu consulta o solicitud de turno...")
    if prompt:
        st.session_state.mensajes.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Procesando solicitud..."):
                try:
                    resultado = gestionar_mensaje_chat(
                        prompt, st.session_state.mensajes[:-1]
                    )
                    respuesta = resultado["respuesta"]
                except Exception as exc:
                    respuesta = f"⚠️ Ocurrió un error al consultar el servicio de IA: {exc}"

            st.markdown(respuesta)

        st.session_state.mensajes.append({"role": "assistant", "content": respuesta})


# ==============================================================================
# VISTA 2: GESTIÓN DE TURNOS (FORMULARIO ALTERNATIVO + LISTADO)
# ==============================================================================
elif vista == "📅 Gestión de Turnos":
    st.subheader("Gestión y Programación de Turnos")

    col_form, col_tabla = st.columns([1, 2], gap="large")

    with col_form:
        st.markdown("#### Registrar nuevo turno")
        with st.form("form_turno_manual", clear_on_submit=True):
            nombre = st.text_input("Nombre del paciente *", placeholder="Ej. Gonzalo Raya")
            correo = st.text_input("Correo electrónico", placeholder="paciente@gmail.com")
            telefono = st.text_input("Teléfono WhatsApp", placeholder="Ej. 987654321")
            especialidad = st.selectbox(
                "Especialidad *",
                [
                    "Medicina General",
                    "Pediatría",
                    "Ginecología",
                    "Odontología",
                    "Cardiología",
                ],
            )
            fecha_cita = st.date_input(
                "Fecha de la cita *",
                value=date.today() + timedelta(days=1),
                min_value=date.today(),
            )
            hora_cita = st.selectbox(
                "Hora disponible *",
                [f"{h:02d}:00" for h in range(8, 19)],
            )
            canal = st.selectbox("Canal de registro", ["Web", "WhatsApp"])
            submitted = st.form_submit_button("Confirmar y Notificar", use_container_width=True)

            if submitted:
                if not nombre.strip():
                    st.error("El nombre del paciente es obligatorio.")
                else:
                    with st.spinner("Registrando turno y enviando notificaciones..."):
                        res = ejecutar_agendamiento(
                            {
                                "nombre": nombre,
                                "correo": correo,
                                "telefono": telefono,
                                "especialidad": especialidad,
                                "fecha": fecha_cita.strftime("%Y-%m-%d"),
                                "hora": hora_cita,
                            },
                            canal=canal,
                        )
                    if res["ok"]:
                        st.success(f"{res['mensaje']} ({res['tiempo_segundos']} s)")
                        st.caption(f"📧 Correo: {res['notificaciones']['correo']}")
                        st.caption(f"💬 WhatsApp: {res['notificaciones']['whatsapp']}")
                    else:
                        st.warning(res["mensaje"])

    with col_tabla:
        st.markdown("#### Agenda de turnos registrados")
        filtro_fecha = st.checkbox("Filtrar por fecha específica", value=False)
        fecha_seleccionada = None
        if filtro_fecha:
            fecha_seleccionada = st.date_input(
                "Selecciona fecha", value=date.today(), key="filtro_fecha_tabla"
            ).strftime("%Y-%m-%d")

        turnos = listar_turnos(fecha=fecha_seleccionada)
        if turnos:
            df_turnos = pd.DataFrame(turnos)
            st.dataframe(
                df_turnos[
                    ["id", "paciente", "especialidad", "medico", "fecha", "hora", "estado", "canal"]
                ],
                use_container_width=True,
                hide_index=True,
            )

            st.markdown("##### Actualizar estado de un turno")
            c1, c2, c3 = st.columns([1, 1, 1])
            with c1:
                id_sel = st.selectbox("ID de turno", df_turnos["id"].tolist())
            with c2:
                nuevo_est = st.selectbox("Nuevo estado", ["confirmado", "pendiente", "cancelado"])
            with c3:
                st.write("")
                st.write("")
                if st.button("Actualizar estado", use_container_width=True):
                    if actualizar_estado_turno(int(id_sel), nuevo_est):
                        st.success(f"Turno #{id_sel} actualizado a '{nuevo_est}'.")
                        st.rerun()
        else:
            st.info("No hay turnos registrados para el filtro seleccionado.")


# ==============================================================================
# VISTA 3: PANEL DE INDICADORES DE ATENCIÓN
# ==============================================================================
elif vista == "📊 Panel de Indicadores":
    st.subheader("Panel de Indicadores de Atención")
    metricas = obtener_metricas()

    df_estado = pd.DataFrame(metricas["por_estado"])
    conteos_estado = (
        dict(zip(df_estado["estado"], df_estado["cantidad"])) if not df_estado.empty else {}
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total de turnos", metricas["total_turnos"])
    k2.metric("Confirmados", conteos_estado.get("confirmado", 0))
    k3.metric("Pendientes", conteos_estado.get("pendiente", 0))
    k4.metric("Cancelados", conteos_estado.get("cancelado", 0))

    st.divider()

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("##### Turnos por especialidad")
        df_esp = pd.DataFrame(metricas["por_especialidad"])
        if not df_esp.empty:
            fig_esp = px.bar(
                df_esp,
                x="especialidad",
                y="cantidad",
                color="especialidad",
                text_auto=True,
                color_discrete_sequence=px.colors.qualitative.Safe,
            )
            fig_esp.update_layout(showlegend=False, xaxis_title="", yaxis_title="Turnos")
            st.plotly_chart(fig_esp, use_container_width=True)

    with g2:
        st.markdown("##### Turnos por canal de atención")
        df_canal = pd.DataFrame(metricas["por_canal"])
        if not df_canal.empty:
            fig_canal = px.pie(
                df_canal,
                names="canal",
                values="cantidad",
                hole=0.45,
                color_discrete_sequence=["#0f766e", "#2563eb"],
            )
            st.plotly_chart(fig_canal, use_container_width=True)

    g3, g4 = st.columns(2)
    with g3:
        st.markdown("##### Distribución por estado")
        if not df_estado.empty:
            fig_est = px.bar(
                df_estado,
                x="estado",
                y="cantidad",
                color="estado",
                text_auto=True,
                color_discrete_map={
                    "confirmado": "#10b981",
                    "pendiente": "#f59e0b",
                    "cancelado": "#ef4444",
                },
            )
            fig_est.update_layout(showlegend=False, xaxis_title="", yaxis_title="Turnos")
            st.plotly_chart(fig_est, use_container_width=True)

    with g4:
        st.markdown("##### Horas de mayor demanda")
        df_hora = pd.DataFrame(metricas["por_hora"])
        if not df_hora.empty:
            fig_hora = px.area(
                df_hora,
                x="hora",
                y="cantidad",
                markers=True,
                color_discrete_sequence=["#0f766e"],
            )
            fig_hora.update_layout(xaxis_title="Hora del día", yaxis_title="Solicitudes")
            st.plotly_chart(fig_hora, use_container_width=True)