# ============================================
# 视频人脸追踪系统 - 后端 Dockerfile
# ============================================
FROM python:3.10-slim

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 设置工作目录
WORKDIR /app

# 安装系统依赖（libgl1 替代 libgl1-mesa-glx，添加 g++ 用于编译 insightface）
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# 先复制依赖文件，利用 Docker 缓存层
COPY requirements.txt .

# 安装 Python 依赖（先安装 numpy 以利用 wheel 缓存，最后安装修复版本的 onnxruntime）
RUN pip install --no-cache-dir numpy==1.26.2 && \
    pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir onnxruntime>=1.17.0

# 复制项目代码
COPY . .

# 创建上传目录
RUN mkdir -p /app/uploads

# 暴露端口
EXPOSE 8000

# 启动命令（单 worker 避免多进程问题）
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
