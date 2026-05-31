# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

视频人脸追踪系统 - 从视频中检测、识别人脸并统计出现时间段。用于会议记录、监控录像、课程录制等场景。

## 常用命令

### 后端 (FastAPI + Python)

```bash
cd backend

# 创建虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/Mac

# 安装依赖
pip install -r requirements.txt

# 启动开发服务器
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# API 文档
# http://localhost:8000/docs (Swagger UI)
# http://localhost:8000/redoc (ReDoc)
```

### 前端 (Vue 3 + Vite)

```bash
cd frontend

# 安装依赖
npm install

# 开发模式
npm run dev

# 生产构建
npm run build
```

### Docker 部署

```bash
cp .env.example .env  # 编辑配置
docker-compose up -d
```

## 架构

### 后端分层结构

```
backend/app/
├── main.py          # FastAPI 入口，CORS，生命周期管理
├── config.py        # pydantic-settings 配置（从 .env 加载）
├── database.py      # SQLAlchemy 异步引擎 + 会话工厂
├── api/             # 路由层 - 请求验证、响应格式化
│   ├── face.py      # /api/v1/face/*
│   ├── video.py     # /api/v1/video/*
│   └── task.py      # /api/v1/task/*
├── schemas/         # Pydantic 模式 - 请求/响应 DTO
├── services/        # 业务逻辑层
│   ├── face_service.py    # 人脸注册、特征提取
│   ├── video_service.py   # 视频分析流水线
│   └── stats_service.py   # 统计报告生成
├── core/            # 核心算法（无状态，纯计算）
│   ├── detector.py  # RetinaFace 人脸检测
│   ├── extractor.py # ArcFace 特征提取（512维向量）
│   ├── matcher.py   # 余弦相似度比对 + 动态阈值
│   ├── temporal.py  # 时序平滑、多帧投票、连续帧确认
│   └── quality.py   # 图像质量评估（清晰度/亮度/对比度）
└── models/          # SQLAlchemy ORM 模型
    ├── face.py      # 人脸注册表（embedding 存为 LargeBinary）
    ├── task.py      # 分析任务表
    └── result.py    # 分析结果表
```

### 前端结构

```
frontend/src/
├── views/           # 页面组件
│   ├── FaceRegister.vue    # 人脸注册（上传+预览+表单）
│   ├── VideoAnalysis.vue   # 视频分析（上传+选人+启动）
│   └── TaskResult.vue      # 结果查看（时间轴+图表）
├── components/      # 可复用组件
│   ├── FaceUpload.vue      # 人脸照片上传
│   ├── VideoUpload.vue     # 视频上传
│   ├── Timeline.vue        # 时间轴可视化
│   └── StatsChart.vue      # ECharts 统计图表
├── api/             # Axios HTTP 调用
├── router/          # Vue Router 4
├── stores/          # Pinia 状态管理
└── types/           # TypeScript 类型定义
```

### 核心处理流程

```
视频帧 → RetinaFace检测 → 人脸对齐 → ArcFace提取512维向量 → 余弦相似度比对 → 帧级结果
                                                                                      ↓
                                                              时序平滑 ← 多帧投票 ← 连续帧确认
                                                                                      ↓
                                                                              段时间统计输出
```

### 准确率提升策略

1. **质量评估过滤** - 过滤模糊、过暗/过亮帧
2. **多帧投票** - 滑动窗口投票消除单帧误检
3. **连续帧确认** - 填补短间隙，过滤短片段
4. **时序平滑** - 最小持续时间阈值 + 合并相邻段
5. **动态阈值** - 根据检测置信度和场景自适应调整

## API 响应格式

```json
{
    "code": 0,
    "message": "success",
    "data": { ... }
}
```

## 关键配置 (config.py)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| FACE_SIMILARITY_THRESHOLD | 0.5 | 人脸相似度阈值 |
| DEFAULT_SAMPLE_RATE | 5 | 视频采样帧率 |
| MIN_SEGMENT_DURATION | 0.5 | 最小段持续时间(秒) |
| VOTE_WINDOW_SIZE | 5 | 多帧投票窗口 |
| VOTE_THRESHOLD | 0.6 | 投票阈值 |
| MIN_QUALITY_SCORE | 0.4 | 最低图像质量分数 |

## 技术要点

- **异步数据库**: 使用 SQLAlchemy async + asyncpg，所有数据库操作需 await
- **特征向量存储**: 512维 float32 向量以 LargeBinary 存储在 PostgreSQL
- **InsightFace**: 集成 RetinaFace 检测 + ArcFace 识别，首次加载模型较慢
- **视频帧采样**: 不处理全部帧，按 sample_rate 采样以平衡精度和速度

## 项目级规则

### 服务启动规则

当启动服务时端口被占用，必须先强制杀掉占用端口的进程后再启动：

```bash
# 后端端口 8000 被占用时
taskkill //F //IM python.exe 2>/dev/null; sleep 2
# 然后再启动后端

# 前端端口被占用时（先杀掉 node 进程）
pkill -f "node.*vite" 2>/dev/null; sleep 2
# 然后再启动前端
```

或者使用端口查找方式：
```bash
# 查找并杀掉占用端口的进程
netstat -ano | findstr :8000  # 找到 PID
taskkill //F //PID <pid>
```
