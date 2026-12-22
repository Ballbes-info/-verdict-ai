FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home app && mkdir -p /data && chown app /data
USER app
ENV DB_PATH=/data/blogs.db BEHIND_PROXY=1 PORT=8000
EXPOSE 8000
# Один процесс: счётчики ограничений живут в памяти, а SQLite не любит много писателей.
# Модель может думать дольше минуты, поэтому таймаут большой
CMD exec gunicorn --workers 1 --threads 16 --timeout 180 --bind 0.0.0.0:$PORT main:app
