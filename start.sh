#!/bin/bash
# Script de inicio para Render - MediBot UTP
# Configura Streamlit para escuchar en el puerto dinámico de Render
streamlit run app/main.py \
  --server.port ${PORT:-8501} \
  --server.address 0.0.0.0 \
  --server.headless true \
  --server.enableCORS false \
  --server.enableXsrfProtection false