# 视频人脸追踪系统

基于人脸识别技术的视频分析系统，支持从视频中检测、提取、比对人脸，并进行时序分析。

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | Vue 3 + Vite + TypeScript |
| 后端 | FastAPI + SQLAlchemy + Uvicorn |
| 数据库 | PostgreSQL 15 |
| 缓存 | Redis 7 |
| 人脸识别 | InsightFace + ONNX Runtime + OpenCV |
| 部署 | Docker + Nginx |

## 快速开始

### 方式一：Docker 部署（推荐）

```bash
# 1. 克隆项目
git clone <repository-url>
cd face_analysis

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 修改数据库密码等配置

# 3. 启动所有服务
docker-compose up -d

# 4. 访问应用
# 前端：http://localhost
# 后端 API：http://localhost:8000
# API 文档：http://localhost:8000/docs
```

### 方式二：手动部署

#### 后端

```bash
cd backend

# 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp ../.env.example .env
# 编辑 .env 修改数据库连接等配置

# 启动服务
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 前端

```bash
cd frontend

# 安装依赖
npm install

# 开发模式
npm run dev

# 生产构建
npm run build
```

#### 数据库

需要提前安装并启动：
- PostgreSQL 15+
- Redis 7+

## API 文档

启动后端服务后访问：

| 地址 | 说明 |
|------|------|
| `http://localhost:8000/docs` | Swagger UI 交互式文档 |
| `http://localhost:8000/redoc` | ReDoc 文档 |

### 主要接口

| 模块 | 端点 | 说明 |
|------|------|------|
| 人脸管理 | `POST /api/faces/upload` | 上传人脸图片 |
| | `GET /api/faces` | 获取人脸列表 |
| | `DELETE /api/faces/{id}` | 删除人脸 |
| 视频处理 | `POST /api/tasks/create` | 创建分析任务 |
| | `GET /api/tasks/{id}` | 查询任务状态 |
| | `GET /api/tasks` | 获取任务列表 |
| 结果查询 | `GET /api/results/{task_id}` | 获取分析结果 |
| | `GET /api/results/{task_id}/timeline` | 获取时序数据 |
| 统计分析 | `GET /api/stats/overview` | 系统概览统计 |

## 项目结构

```
face_analysis/
├── backend/                    # 后端服务
│   ├── app/
│   │   ├── config.py          # 配置管理
│   │   ├── database.py        # 数据库连接
│   │   ├── models/            # 数据模型
│   │   │   ├── face.py        # 人脸模型
│   │   │   ├── task.py        # 任务模型
│   │   │   └── result.py      # 结果模型
│   │   ├── schemas/           # Pydantic 模式
│   │   ├── services/          # 业务逻辑
│   │   ├── routers/           # API 路由
│   │   └── algorithms/        # 人脸识别算法
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/                   # 前端应用
│   ├── src/
│   │   ├── views/             # 页面组件
│   │   ├── components/        # 通用组件
│   │   ├── api/               # API 调用
│   │   └── stores/            # 状态管理
│   ├── Dockerfile
│   └── nginx.conf
├── docker-compose.yml          # Docker 编排
├── .env.example                # 环境变量示例
└── README.md
```

## 配置说明

### 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `POSTGRES_DB` | face_tracker | 数据库名 |
| `POSTGRES_USER` | postgres | 数据库用户 |
| `POSTGRES_PASSWORD` | postgres | 数据库密码 |
| `REDIS_PASSWORD` | - | Redis 密码 |
| `DEBUG` | false | 调试模式 |
| `BACKEND_PORT` | 8000 | 后端端口 |
| `FRONTEND_PORT` | 80 | 前端端口 |

### 人脸识别参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `FACE_DETECTION_MODEL` | retinaface | 人脸检测模型 |
| `FACE_RECOGNITION_MODEL` | arcface | 人脸识别模型 |
| `FACE_SIMILARITY_THRESHOLD` | 0.5 | 相似度阈值 |
| `DEFAULT_SAMPLE_RATE` | 5 | 视频采样帧率 |

## 许可证

MIT License
