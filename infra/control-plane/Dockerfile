# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
FROM python:3.12-slim

# libgomp1 : runtime OpenMP de LightGBM (la roue manylinux lie libgomp.so.1 sans l'embarquer,
# absente de l'image slim ; ADR-031, lot 10.8)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
RUN uv sync --frozen --no-dev

ENV PATH="/srv/backend/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
