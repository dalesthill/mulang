FROM python:3.11-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/inhabit

WORKDIR /opt/inhabit
COPY pyproject.toml ./
COPY inhabitc ./inhabitc
COPY examples ./examples

RUN adduser -D -u 1000 inhabit && chown -R inhabit:inhabit /opt/inhabit
USER inhabit

WORKDIR /work
ENTRYPOINT ["python3", "-m", "inhabitc"]
CMD ["--help"]
