FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Usuario sin privilegios: el contenedor no corre como root
RUN useradd -m -u 1000 qr
COPY --chown=qr:qr . .
USER qr

EXPOSE 8000
CMD ["python", "-m", "qrcomm.cli", "--help"]
