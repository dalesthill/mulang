FROM python:3.11-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/mulang

WORKDIR /opt/mulang
COPY pyproject.toml ./
COPY mulangc ./mulangc
COPY examples ./examples

RUN adduser -D -u 1000 mulang && chown -R mulang:mulang /opt/mulang
USER mulang

WORKDIR /work
ENTRYPOINT ["python3", "-m", "mulangc"]
CMD ["--help"]
