FROM python:3.11-slim

ENV EMBED_MODEL=BAAI/bge-small-zh-v1.5 \
    EMBED_DIR=/models \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple \
        onnxruntime==1.19.2 tokenizers==0.20.3 flask==3.0.3 numpy==1.26.4

# 构建期预下载 ONNX 模型（slim 镜像无 curl，用 python urllib），运行期无需外网
COPY download_model.py /tmp/download_model.py
RUN python /tmp/download_model.py && ls -lh /models

WORKDIR /app
COPY app.py /app/app.py

EXPOSE 8000
CMD ["python", "/app/app.py"]
