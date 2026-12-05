FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY tests ./tests
ENV 数据目录=/data
EXPOSE 12940
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "12940"]
