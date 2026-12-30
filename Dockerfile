FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 JOBBI_FLEET_BIND=0.0.0.0 JOBBI_FLEET_DATA=/data
WORKDIR /app
RUN pip install --no-cache-dir reportlab==4.4.9
COPY guided_ssh.py guided_ssh_cli.py fleet_ssh_cli.py provision_relay.py maintenance_requests.py ssh_support.py hardware.py enrollment.py fleet.py fleet_sales.py ops_data.py ops_ui.py ops_import.py ops_pdf.py device_health.py receiver.py discovery.py fleet_ui.py fleet.css fleet.js /app/
USER 1000:1000
EXPOSE 8795
CMD ["python","/app/fleet.py"]

