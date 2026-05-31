# ============================================
# 视频人脸追踪系统 - 前端 Dockerfile
# 多阶段构建：node 构建 + nginx 部署
# 支持通过 --build-arg 配置镜像源，适配国内网络环境
# ============================================

# ---- 镜像源参数（构建时可通过 --build-arg 覆盖）----
ARG NODE_MIRROR=https://registry.npmmirror.com
ARG ALPINE_MIRROR=mirrors.aliyun.com

# ==================== 构建阶段 ====================
FROM node:18-alpine AS builder

# 从 ARG 重新声明才能在 RUN 中使用
ARG NODE_MIRROR
ARG ALPINE_MIRROR

WORKDIR /app

# 配置 Alpine 包管理镜像源
RUN sed -i "s/dl-cdn.alpinelinux.org/${ALPINE_MIRROR}/g" /etc/apk/repositories

# 通过 .npmrc 配置 npm 镜像源（比 npm config set 更规范，COPY 前设置）
RUN echo "registry=${NODE_MIRROR}" > /app/.npmrc

# 安装构建所需的系统依赖（canvas 等原生模块可能需要）
RUN apk add --no-cache python3 make g++

# 复制依赖文件
COPY package.json package-lock.json* yarn.lock* pnpm-lock.yaml* ./

# 安装依赖（优先使用 lock 文件）
RUN if [ -f pnpm-lock.yaml ]; then \
      corepack enable && pnpm install --frozen-lockfile; \
    elif [ -f yarn.lock ]; then \
      yarn install --frozen-lockfile; \
    else \
      npm ci; \
    fi

# 复制源码
COPY . .

# 清理 .npmrc（避免泄露到最终镜像）
RUN rm -f /app/.npmrc

# 构建生产版本
RUN if [ -f pnpm-lock.yaml ]; then \
      pnpm build; \
    elif [ -f yarn.lock ]; then \
      yarn build; \
    else \
      npm run build; \
    fi

# 安装调试工具（可选，仅用于容器内调试）
RUN apk add --no-cache curl

# 预构建 nginx 缓存层：打包 dist 为压缩包，便于缓存和传输
RUN tar czf /app/dist-cache.tar.gz -C /app/dist .

# ==================== 部署阶段 ====================
FROM nginx:1.25-alpine

ARG ALPINE_MIRROR

# 配置 Alpine 镜像源（部署阶段也需要，虽然主要用 nginx 镜像自带的内容）
RUN sed -i "s/dl-cdn.alpinelinux.org/${ALPINE_MIRROR}/g" /etc/apk/repositories 2>/dev/null || true

# 移除默认配置
RUN rm /etc/nginx/conf.d/default.conf

# 复制自定义 nginx 配置
COPY nginx.conf /etc/nginx/conf.d/default.conf

# 从构建阶段复制压缩包并解压（Layer Cache 优化：减少层数，压缩传输）
COPY --from=builder /app/dist-cache.tar.gz /tmp/dist-cache.tar.gz
RUN mkdir -p /usr/share/nginx/html && \
    tar xzf /tmp/dist-cache.tar.gz -C /usr/share/nginx/html && \
    rm /tmp/dist-cache.tar.gz

# 暴露端口
EXPOSE 80

# 启动 nginx
CMD ["nginx", "-g", "daemon off;"]
