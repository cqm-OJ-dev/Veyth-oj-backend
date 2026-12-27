# Notifications API

所有接口前缀为 `/notifications/`。除管理员接口外，都要求登录；收件箱查询和修改只作用于当前用户。

JWT 请求头同时支持：

```text
Authorization: Bearer <access_token>
Authorization: Token <access_token>
```

## 用户通知

| 方法 | 路径 | 功能 |
|---|---|---|
| `GET` | `/notifications/` | 分页获取当前用户通知收件箱 |
| `GET` | `/notifications/?unread=true` | 只获取未读通知 |
| `GET` | `/notifications/?unread=false` | 只获取已读通知 |
| `GET` | `/notifications/unread-count/` | 获取未读数量 |
| `POST` | `/notifications/<recipient_id>/read/` | 将一条通知标记为已读 |
| `POST` | `/notifications/read-all/` | 将当前用户所有通知标记为已读 |
| `DELETE` | `/notifications/<recipient_id>/` | 从当前用户收件箱移除一条通知 |

收件箱使用项目默认分页格式，通知项包含 `id`、`user_id`、`username`、`title`、`body`、`link`、`sender`、`sent_at`、`created_at`、`read_at` 和 `is_read`。

未读数量响应：

```json
{"unread_count": 3}
```

标记已读响应：

```json
{"id": 42, "is_read": true, "read_at": "2026-11-28T10:00:00Z"}
```

批量已读响应：

```json
{"marked_read": 3}
```

`recipient_id` 是收件箱条目 ID，不是通知公告 ID。访问或修改其他用户的收件箱条目返回 `404`。删除只影响当前用户，不影响其他收件人。

## 管理员通知发送与查询

需要 `is_staff=true`。

| 方法 | 路径 | 功能 |
|---|---|---|
| `POST` | `/notifications/admin/send/` | 创建通知并发送给指定的一个或多个用户 |
| `GET` | `/notifications/admin/` | 分页查询通知发送记录与接收/未读数量 |
| `GET` | `/notifications/admin/<notification_id>/recipients/` | 分页查询通知接收人及已读状态 |

发送请求：

```json
{
  "title": "系统维护通知",
  "body": "今晚 22:00 开始维护。",
  "link": "https://example.com/status",
  "user_ids": [7, 8, 9]
}
```

收件人可通过 `user_ids` 或 `usernames` 指定，也可同时提供两者并合并收件人：

```json
{
  "title": "个人通知",
  "body": "请查看你的私信。",
  "usernames": ["alice", "bob"]
}
```

`link` 可省略或为空。`user_ids` 和 `usernames` 各自最多包含 10000 项，至少提供其中一个非空数组。重复 ID 或用户名自动去重；同时提供时，同一用户也只会收到一条。所有目标都必须存在且已启用；若有任一用户无效或已停用，整个请求返回 `400`，不会部分发送。响应中的 `recipient_count` 是最终去重后的接收人数。

成功返回：

```json
{
  "id": 15,
  "title": "系统维护通知",
  "recipient_count": 3,
  "created_at": "2026-11-28T10:00:00Z"
}
```
