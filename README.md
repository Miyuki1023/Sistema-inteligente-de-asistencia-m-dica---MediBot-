# MediBot — Chatbot Inteligente de Atención Médica

Prototipo funcional desarrollado para el curso **Herramientas de Desarrollo Profesional - TIC** (Universidad Tecnológica del Perú).

## Arquitectura y Tecnologías
- **Interfaz y Dashboard:** Streamlit + Plotly
- **IA Generativa:** Google Gemini API (Prompt de sistema con delimitadores, *few-shot* y encadenamiento JSON)
- **Automatización de notificaciones:** SMTP (correo electrónico) + WAHA (WhatsApp HTTP API)
- **Persistencia:** SQLite
- **Contenerización y CI/CD:** Docker, Docker Compose y GitHub Actions

## Ejecución con un solo comando
1. Copiar `.env.example` a `.env` y completar `GEMINI_API_KEY` y credenciales SMTP.
2. Levantar los servicios:
   ```bash
   docker compose up -d --build