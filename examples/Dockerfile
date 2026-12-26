FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
ENTRYPOINT ["llm-gateway-doctor"]
# docker run --rm -e OPENAI_API_KEY llm-gateway-doctor --base-url https://gw.example/v1 --model auto
