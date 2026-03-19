# 飞书本地记账机器人

支持飞书群消息收发、GLM 自动分类、周预算（总预算+车辆预算双轨）、退款收入入账、统计查询、本地 SQLite 管理和安全防护。

## 1. 环境准备

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy app.env.example app.env
```

## 2. 配置

编辑 `app.env`：
- `FEISHU_APP_ID` / `FEISHU_APP_SECRET`
- `FEISHU_VERIFICATION_TOKEN` / `FEISHU_ENCRYPT_KEY`
- `ADMIN_USER_IDS`（管理员白名单）
- `FEISHU_ALLOWED_IPS`（可选，飞书来源IP白名单）

## 3. 加密配置 GLM Key（不明文）

1) 设置主密钥环境变量（一次即可）：

```powershell
$env:BOT_MASTER_KEY="替换成32字节base64url密钥"
```

2) 生成加密密钥文件：

```powershell
python scripts/encrypt_secrets.py --glm-api-key "你的GLM_KEY"
```

会生成 `secrets/secrets.enc`，服务运行时自动解密读取。

## 4. 启动

初始化数据库：

```powershell
python scripts/init_db.py
```

启动公网回调服务（仅飞书回调 + 业务）：

```powershell
python scripts/start_public.py
```

启动本地管理服务（仅 127.0.0.1）：

```powershell
python scripts/start_admin.py
```

一键后台启动（public + admin + ngrok）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_all.ps1
```
powershell -ExecutionPolicy Bypass -File scripts/start_all.ps1 -PythonPath "D:\hhy\app\conda\envs\geo39\python.exe"

查看状态：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/status_all.ps1
```

一键停止：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/stop_all.ps1
```

一键重启：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/restart_all.ps1
```

跨周结转测试（示例）：

```powershell
python scripts/test_cross_week.py --chat-id test_cross_week_001 --total-budget 800 --vehicle-budget 300 --total-spent 950 --total-income 100 --vehicle-spent 260 --vehicle-income 0
```

输出会展示“本周”和“下周（结转后）”两套预算，便于核对结余/超支是否按预期结转。
powershell -ExecutionPolicy Bypass -File scripts/stop_all.ps1
## 5. ngrok 暴露公网

```powershell
ngrok http 8000
```

将 HTTPS 地址配置到飞书事件订阅：
- 回调地址：`https://<你的域名>/feishu/webhook`
- 订阅事件：`im.message.receive_v1`

## 6. 常用命令

- 记账：直接自然语言（无需命令前缀），金额提取和分类均走 GLM，例如 `午饭 35`、`加油 260`、`退款 80`
- 帮助：`帮助`（或 `help`、`菜单`）
- 查询：`查询`（或 `预算 查询`、`状态`、`看板`）
- `预算 设置 800`
- `预算 车辆 设置 300`
- `统计 周`
- `统计 月 车辆`
- `管理 帮助`
- `管理 清理 2026-01-01`
- `管理 健康`

兼容英文无前缀命令：`budget set`、`budget vehicle set`、`stat`、`income`、`admin`

## 7. 管理接口（本机）

- `GET /admin/health`
- `POST /admin/db/cleanup?before=2026-03-01T00:00:00`
- `POST /admin/db/backup`
- `POST /admin/db/purge?confirm=PURGE_ALL`
- `GET /admin/audits?limit=50`

## 8. 安全策略

- 飞书回调签名验证 + 时间窗校验（防重放）
- 可配置来源 IP 白名单
- 事件幂等（event_id 去重）
- 双层限流（IP、chat）
- 请求体大小限制
- 管理 API 仅允许 localhost 调用
- 密钥加密存储（AES-GCM）
