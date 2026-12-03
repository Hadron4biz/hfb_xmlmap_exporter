ARG ODOO_VERSION=20
FROM odoo:${ODOO_VERSION}
USER root
# Zależności modułu hfb_xmlmap_exporter (requirements.txt) - brakujące w obrazie; coverage - pomiar pokrycia
RUN pip3 install --no-cache-dir --break-system-packages qrcode cryptography requests coverage \
    || pip3 install --no-cache-dir qrcode cryptography requests coverage
USER odoo
