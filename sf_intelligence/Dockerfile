FROM saarathi-intelligence-base:1
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app PYTHONWARNINGS="ignore:Api key is used with an insecure connection:UserWarning"
WORKDIR /app
COPY --chown=1000:1000 sf_intelligence/ ./
# Saarathi's own name and number hiding, so nothing reaches an AI model without it
COPY --chown=1000:1000 saarathi/__init__.py saarathi/_detect.py saarathi/english.py saarathi/extract.py saarathi/loans.py saarathi/redaction.py ./saarathi/
COPY --chown=1000:1000 policy_brain/practice_circulars.json policy_brain/domains.json ./
RUN mkdir -p data/incoming_docs data/processed_docs data/quarantine && chown -R 1000:1000 data
USER 1000
EXPOSE 8000
