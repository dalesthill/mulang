FROM python:3.11-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/muling

WORKDIR /opt/muling
COPY pyproject.toml ./
COPY mulingc ./mulingc
COPY examples ./examples

RUN adduser -D -u 1000 muling && chown -R muling:muling /opt/muling
USER muling

WORKDIR /work
ENTRYPOINT ["python3", "-m", "mulingc"]
CMD ["--help"]
