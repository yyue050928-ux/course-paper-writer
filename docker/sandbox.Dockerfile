# Hardened non-root Python sandbox image for student lab statistics & plotting
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp

RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir numpy scipy matplotlib pandas

RUN useradd --create-home --uid 10001 sandbox
USER sandbox
WORKDIR /workspace
