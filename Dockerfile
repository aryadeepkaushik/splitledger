FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /data /app/uploads

EXPOSE 5000
ENV PORT=5000 FLASK_DEBUG=0 HOST=0.0.0.0 SPLITLEDGER_DB=/data/expense_splitter.db

CMD ["gunicorn", "-w", "1", "--threads", "4", "-b", "0.0.0.0:5000", "app:app"]
