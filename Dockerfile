FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY . .
RUN pip install .
RUN mkdir -p /app/projects && chown app:app /app/projects
USER app
VOLUME /app/projects
ENTRYPOINT ["storypipe"]
CMD ["--help"]
