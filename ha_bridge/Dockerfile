FROM python:3.13-slim
WORKDIR /opt/bridge
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY bridge.py .
ENTRYPOINT ["python", "-u", "bridge.py"]
