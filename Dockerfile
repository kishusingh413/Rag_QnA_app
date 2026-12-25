FROM python:3.10-slim

WORKDIR /app
COPY server/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY server/ .

EXPOSE 4000

ENV FLASK_APP=server:app
ENV FLASK_RUN_HOST=0.0.0.0
ENV FLASK_ENV=production

CMD ["sh", "-c", "if [ ! -d migrations ]; then flask db init && flask db migrate -m 'Initial migration'; fi && flask db upgrade && gunicorn -w 4 -b 0.0.0.0:4000 server:app"]