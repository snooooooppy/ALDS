FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /service
COPY requirements.txt .
RUN pip install --only-binary=:all: --no-cache-dir --timeout 300 -r requirements.txt && pip check
COPY server.py .
USER 10001:10001
CMD ["python","server.py"]
