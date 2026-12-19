FROM python:3.11-slim

# ffmpeg 是硬依赖；字体用于 Mock 占位板与字幕渲染
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY tests ./tests
ENV FRAMEFLOW_PROJECTS=/app/projects \
    PYTHONUNBUFFERED=1

EXPOSE 8000
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
