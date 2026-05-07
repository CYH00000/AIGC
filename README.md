# AIGC 视频生成平台

基于 Flask 的 AI 视频内容生产平台，支持**漫画剧**、**AI配图小说**、**图文带货**三种项目类型。通过 DeepSeek（剧本/分镜）、Seedream（图片生成）、Seedance（视频生成）API 实现全流程自动化。

## 工作流

```
剧本 → 角色设计 → 分镜+首尾帧视频生成
```

1. **剧本生成** — DeepSeek 根据主题生成分章节剧本
2. **角色 & 场景设计** — AI 生成角色外貌和场景，Seedream 生成参考图
3. **分镜+视频**（核心）— 每场景生成首帧图和尾帧图，Seedance 在首尾帧之间插值生成视频，尾帧自动链接到下一镜首帧

## 快速开始

### 环境要求

- Python 3.10+
- ffmpeg（视频合并用）

### 安装

```bash
git clone https://github.com/CYH00000/AIGC.git
cd AIGC
pip install -r requirements.txt
```

### 配置

复制 `.env.example` 为 `.env`，填入 API Key：

```env
SECRET_KEY=随机密钥
DEEPSEEK_API_KEY=sk-xxx          # DeepSeek API Key
ARK_API_KEY=xxx                  # 火山引擎 ARK API Key
```

也可以在启动后通过导航栏的 **🔑 Key** 按钮在网页中配置。

### 运行

```bash
python run.py
```

访问 `http://127.0.0.1:5000`，注册账号后即可使用。

## 项目类型

| 类型 | 说明 | 流程 |
|------|------|------|
| 漫画剧 | 有声动态漫、短视频剧集 | 剧本 → 角色 → 分镜+视频 |
| AI配图小说 | 小说推文、图文故事 | 故事 → AI配图 → 旁白视频 |
| 图文带货 | 电商带货、产品推广 | 商品信息 → 带货脚本 → 产品图 → 视频 |

## 技术栈

- **后端**：Python / Flask / SQLAlchemy / SQLite
- **AI 文本**：DeepSeek Chat API
- **AI 图片**：火山引擎 Seedream (doubao-seedream-4-5)
- **AI 视频**：火山引擎 Seedance (doubao-seedance-1-5-pro)
- **TTS**：Edge-TTS
- **视频处理**：ffmpeg
- **前端**：Bootstrap 5 / Vanilla JS

## 项目结构

```
├── app/
│   ├── models/          # 数据模型 (Project, Storyboard, Video, etc.)
│   ├── routes/          # 路由 (script, character, storyboard, video, novel, promo)
│   ├── services/        # AI 服务 (deepseek, image_gen, video_gen, tts)
│   ├── templates/       # Jinja2 模板
│   ├── static/          # CSS/JS
│   └── skills/          # AI 分镜 prompt 文档
├── config.py            # Flask 配置
├── run.py               # 入口
└── requirements.txt
```
