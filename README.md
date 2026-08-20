# pystudy

Python /java 蜡笔小新主题的微信小程序 混合学习项目，一个简单的旅行记录应用。

## 项目结构

```
pystudy/
├── 模块.py                 # Flask 后端（登录/注册/旅行记录，MySQL）
├── text.py                 # 数据库操作封装
├── travel/                 # Java Spring Boot 后端（Maven）
│   └── src/main/resources/application.yml
├── miniprogram/            # 微信小程序前端
├── demo01/                 # 数据库建表 SQL
├── templates/              # HTML 模板
└── static/                 # 静态资源与上传文件
```

## 环境变量

生产环境请通过环境变量传入，不要硬编码在代码中：

| 变量 | 说明 |
|------|------|
| `DB_HOST` | 数据库地址 |
| `DB_NAME` | 数据库名 |
| `DB_USER` | 数据库用户名 |
| `DB_PASS` | 数据库密码 |
| `FLASK_SECRET` | Flask Session 密钥 |
| `AMAP_WEB_SERVICE_KEY` | 高德地图 Web 服务 Key |

Spring Boot 项目同样通过 `${DB_PASS:CHANGE_ME}` 等占位符读取环境变量。

## 声明

本项目为个人学习项目，仅供学习交流使用。
