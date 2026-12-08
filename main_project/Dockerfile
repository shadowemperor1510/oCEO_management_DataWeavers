FROM python:3.12-slim

# mysqlclient (used by Flask-MySQLdb) needs the MySQL client library to build
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential pkg-config default-libmysqlclient-dev \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# run as an unprivileged user, never root
RUN useradd --create-home --uid 10001 oceo && chown -R oceo /app
USER oceo

ENV PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8000
EXPOSE 8000
CMD ["python", "wsgi.py"]
