FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && groupadd --gid 10001 plc && useradd --uid 10001 --gid 10001 --no-create-home plc
RUN mkdir -p /var/lib/industrial-config /var/lib/industrial-admin && chown 10001:10001 /var/lib/industrial-config /var/lib/industrial-admin && chmod 700 /var/lib/industrial-config /var/lib/industrial-admin
RUN mkdir -p /var/lib/iai-inbox /var/lib/iai-progress && chown 10001:10001 /var/lib/iai-inbox /var/lib/iai-progress && chmod 700 /var/lib/iai-inbox /var/lib/iai-progress
WORKDIR /app
COPY apps/*.py ./
COPY dashboard/server.py dashboard/manage.py dashboard/index.html dashboard/ui.js dashboard/style.css dashboard/program.js ./
USER 10001:10001
CMD ["python","-B","-u","server.py"]
