# 用户 API

认证接口统一位于 `/api/` 下。需要登录的接口使用 JWT：

```http
Authorization: Bearer <access_token>
```

也兼容 `Authorization: Token <access_token>`。

## 管理员注销用户会话

在 Django 管理后台的“用户”列表中选择一个或多个用户，然后使用“注销所选用户的所有有效会话”操作。此操作会立即使这些用户已签发的访问令牌失效，并将对应登录会话标记为已注销；列表中的“有效会话数”可用于确认当前登录状态。新登录会创建独立会话，未选中的用户不受影响。

会话表由项目当前的 `migrate --run-syncdb` 部署流程创建。切换到会话校验后，已部署版本签发、未包含会话标识的旧 JWT 需要重新登录。

## 当前用户个人资料

### 获取个人资料

`GET /api/me/profile/`

只返回当前登录用户的资料：

```json
{
  "id": 12,
  "username": "alice",
  "email": "alice@example.com",
  "nickname": "Alice",
  "avatar": "https://example.com/avatar.png",
  "bio": "Hello!",
  "school": "Example University",
  "organization": "OJ Club",
  "country": "CN"
}
```

### 更新个人资料

`PATCH /api/me/profile/`（也支持 `PUT`）

允许修改 `nickname`、`avatar`、`bio`、`school`、`organization` 和 `country`。`username`、`email` 与 `id` 为只读字段。

```json
{
  "nickname": "Alice",
  "avatar": "https://example.com/avatar.png",
  "bio": "Hello!",
  "school": "Example University",
  "organization": "OJ Club",
  "country": "CN"
}
```

成功时返回更新后的完整个人资料，HTTP 状态码为 `200`。

## 当前用户偏好设置

### 获取设置

`GET /api/me/settings/`

首次读取时会创建默认设置：

```json
{
  "theme": "system",
  "language": "zh-hans",
  "updated_at": "2026-11-29T07:00:00Z"
}
```

### 更新设置

`PATCH /api/me/settings/`（也支持 `PUT`）

支持以下字段：

| 字段 | 可选值 | 默认值 |
| --- | --- | --- |
| `theme` | `system`、`light`、`dark` | `system` |
| `language` | `zh-hans`、`en` | `zh-hans` |

`PATCH` 可只提交需要更改的字段：

```json
{
  "theme": "dark",
  "language": "en"
}
```

成功时返回完整设置，HTTP 状态码为 `200`。不支持的选项返回 `400`。

上述个人资料和设置接口均要求身份认证，只能读取或修改当前登录用户自己的数据；未认证请求返回 `401`。

新增用户偏好模型后，部署时按项目现有流程运行 `python manage.py migrate --run-syncdb`，以同步创建未迁移应用的数据表。
