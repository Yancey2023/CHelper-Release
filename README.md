# CommandLab AutoPatch

CHelper APK 与补丁托管、分支发布和下载统计服务。

- `/download`：公开下载页，列出正式版和测试版。
- `/admin`：仅 CommandLab Tier 3/4 可通过 SSO 访问的发布、补丁与令牌后台。
- `/api/updates`：公开的客户端更新检查接口，无需凭据。
- `/api/v1/*`：管理员 API，供 CI 与脚本调用。
- `/releases/*`、`/patches/*`：由 Caddy 直接提供产物，并由腾讯云 EdgeOne 缓存。
- Caddy JSON 日志由 `scripts/ingest_caddy_logs.py` 聚合为源站回源请求和字节统计。

## 本地运行

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 56110
```

本地 SQLite 仅用于开发。生产环境必须配置 PostgreSQL `DATABASE_URL`，并使用 `deploy/` 中的 systemd 和 Caddy 配置部署。

## SSO 边界

AutoPatch 不读取 CommandLab 用户数据库，也不共享其 JWT 签名密钥。管理员登录通过 CommandLab 签发的 60 秒、单次使用授权码完成，AutoPatch 后端使用独立共享密钥兑换最小身份信息。

## 补丁分发

补丁与 APK 是两类并列的产物，各自按 `stable` / `beta` 分支管理，同一分支同时只有一个补丁处于分发状态。

- 上传时可指定**适用 APK 版本**（`target_version`）。留空表示对所有版本生效；填了就只发给版本号完全匹配的客户端。
- 文件名形如 `CHelper-patch-stable-1.2.0-a1b2c3d4e5f6.zip`，前缀是内容摘要，因此 CDN 按 `immutable` 长期缓存是安全的——改内容必然换文件名。
- 接受的扩展名：`.zip .bin .dat .patch .diff .7z .tar .gz .xz .json`，单个文件默认上限 512 MB（`MAX_PATCH_UPLOAD_BYTES`）。
- 补丁的回源流量并入所属分支的统计，不单独分列。

客户端自助升级：

```bash
curl "https://autopatch.lansn.icu/api/updates?channel=stable&current_version=1.2.0"
```

```json
{
  "status": 0,
  "data": {
    "channel": "stable",
    "latest_version": "1.3.0",
    "update_available": true,
    "release": { "version": "1.3.0", "sha256": "…", "download_path": "/releases/…apk" },
    "patch": { "version": "1.2.0-hotfix1", "target_version": "1.2.0", "download_path": "/patches/…zip" }
  }
}
```

## API 令牌

在 `/admin` 的「API 令牌」面板生成。**明文只在创建时显示一次**，数据库里只留 SHA-256 摘要，丢了只能重新签发。

三个作用域按需勾选，互不隐含：

| 作用域 | 能做什么 |
| --- | --- |
| `release:read` | 查询发布、补丁与统计 |
| `release:write` | 上传 APK 与补丁 |
| `release:activate` | 切换当前分发版本、下线 |

有效期可选 30 / 90 / 365 天或永不过期，随时可在后台撤销，撤销后立即失效。所有写操作都会记进 `admin_audits`，并标明来自网页还是某个令牌。

## 管理员 API

带上 `Authorization: Bearer <令牌>` 调用。后台 session 也能访问同一批路由，Tier 3/4 管理员视为拥有全部作用域；两者同时存在时以 Bearer 令牌为准。

| 方法 | 路径 | 作用域 |
| --- | --- | --- |
| GET | `/api/v1/releases?channel=&active_only=` | `release:read` |
| POST | `/api/v1/releases` | `release:write` |
| POST | `/api/v1/releases/{id}/activate` | `release:activate` |
| POST | `/api/v1/releases/{id}/deactivate` | `release:activate` |
| GET | `/api/v1/patches?channel=&active_only=` | `release:read` |
| POST | `/api/v1/patches` | `release:write` |
| POST | `/api/v1/patches/{id}/activate` | `release:activate` |
| POST | `/api/v1/patches/{id}/deactivate` | `release:activate` |
| GET | `/api/v1/current?channel=` | `release:read` |
| GET | `/api/v1/stats?days=30` | `release:read` |

响应统一为 `{"status": 0, "data": …}`。凭据无效或过期返回 401，凭据有效但作用域不足返回 403。

发一个版本并立即上线：

```bash
curl -X POST https://autopatch.lansn.icu/api/v1/releases \
  -H "Authorization: Bearer $AUTOPATCH_TOKEN" \
  -F channel=stable \
  -F version=1.3.0 \
  -F release_notes="修复启动闪退" \
  -F activate=true \
  -F apk=@CHelper-release.apk
```

上传一个只给 1.2.0 用的补丁，先不上线：

```bash
curl -X POST https://autopatch.lansn.icu/api/v1/patches \
  -H "Authorization: Bearer $AUTOPATCH_TOKEN" \
  -F channel=stable \
  -F version=1.2.0-hotfix1 \
  -F target_version=1.2.0 \
  -F patch=@hotfix.zip
```

