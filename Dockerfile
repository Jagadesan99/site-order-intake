FROM python:3.12-slim
WORKDIR /store
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir state && chown 10001 state
COPY app.py matching.py index.html catalog.csv ./
USER 10001
EXPOSE 8000
CMD ["python","-m","uvicorn","app:create_app","--factory","--host","0.0.0.0","--port","8000"]
