# Brain: Python service that talks to the language model and tells the bridge what to send.
FROM python:3.12-slim

# Optional PyPI mirror, e.g. --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG PIP_INDEX_URL=
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    BRAIN_DATA=/data

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir ${PIP_INDEX_URL:+-i "$PIP_INDEX_URL"} -r /tmp/requirements.txt \
 && useradd --create-home --uid 1000 brain \
 && mkdir -p /data && chown brain:brain /data

# The code is also bind-mounted at /app by docker-compose during development,
# so editing it on Windows only needs a container restart.
COPY --chown=brain:brain . /app
WORKDIR /app
USER brain
EXPOSE 8800
CMD ["python", "/app/app.py"]
