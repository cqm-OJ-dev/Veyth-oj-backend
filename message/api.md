# 私信 API

所有接口前缀为 `/messages/`，均要求登录。JWT 请求头支持 `Authorization: Bearer <access_token>` 和 `Authorization: Token <access_token>`。所有会话和消息操作仅对会话参与者开放；非参与者访问会话返回 `404`。

## 私信会话列表

`GET /messages/`

分页返回当前用户参与的会话，按最近消息时间倒序。响应使用项目默认分页格式：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 5,
      "peer": {
        "id": 8,
        "username": "bob",
        "nickname": "Bob",
        "avatar": ""
      },
      "latest_message": "你好",
      "latest_message_at": "2026-12-01T10:00:00Z",
      "unread_count": 1,
      "created_at": "2026-12-01T09:59:00Z",
      "updated_at": "2026-12-01T10:00:00Z"
    }
  ]
}
```

## 发送私信

`POST /messages/send/`

向有效用户发送私信。可使用 `recipient_username` 通过用户名指定收件人，也可继续使用 `recipient_id`。两者必须且只能提供一个。系统按用户对复用唯一的一对一会话；如果还没有会话，则自动创建。

请求：

```json
{
  "recipient_username": "bob",
  "body": "你好"
}
```

也兼容 ID 形式：

```json
{
  "recipient_id": 8,
  "body": "你好"
}
```

`body` 必须为非空字符串，长度不超过 10000 个字符；不能向自己发送消息。无效或已停用的收件人返回 `404`。成功返回 `201` 和消息对象：

```json
{
  "id": 27,
  "conversation_id": 5,
  "sender_id": 3,
  "sender_username": "alice",
  "sender_nickname": "Alice",
  "body": "你好",
  "created_at": "2026-12-01T10:00:00Z",
  "read_at": null
}
```

## 获取会话消息

`GET /messages/conversations/<conversation_id>/`

分页返回会话消息，按创建时间倒序。只有会话参与者可以查看。

## 标记会话为已读

`POST /messages/conversations/<conversation_id>/read/`

将当前用户收到的未读消息标记为已读，不改变自己发出的消息。

```json
{"marked_read": 2}
```

## 未读消息数量

`GET /messages/unread-count/`

```json
{"unread_count": 4}
```

部署后按项目当前流程运行 `python manage.py migrate --run-syncdb`，以创建私信会话和消息数据表。

# 群组私信

群组接口同样位于 `/messages/` 下，均要求登录。群主角色为 `owner`，普通成员角色为 `member`。

## 群组列表与创建

| 方法 | 路径 | 功能 |
|---|---|---|
| `GET` | `/messages/groups/` | 分页获取当前用户所在的群组 |
| `POST` | `/messages/groups/` | 创建群组并可选添加初始成员 |
| `GET` | `/messages/groups/<group_id>/` | 获取群组详情 |
| `PATCH` | `/messages/groups/<group_id>/` | 群主修改群名称或描述 |
| `DELETE` | `/messages/groups/<group_id>/` | 群主解散群组 |

创建请求可使用用户 ID 或用户名；两组字段可同时使用，重复用户自动去重：

```json
{
  "name": "周赛讨论群",
  "description": "比赛交流",
  "member_ids": [8, 9],
  "member_usernames": ["bob"]
}
```

成功创建返回群组详情：

```json
{
  "id": 3,
  "name": "周赛讨论群",
  "description": "比赛交流",
  "owner": 5,
  "member_count": 4,
  "members": [
    {
      "id": 5,
      "username": "alice",
      "nickname": "Alice",
      "avatar": "",
      "role": "owner",
      "joined_at": "2026-12-12T10:00:00Z"
    }
  ],
  "created_at": "2026-12-12T10:00:00Z",
  "updated_at": "2026-12-12T10:00:00Z"
}
```

## 群成员管理

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `POST` | `/messages/groups/<group_id>/members/` | 群主 | 添加成员 |
| `DELETE` | `/messages/groups/<group_id>/members/` | 群主 | 移除成员 |
| `POST` | `/messages/groups/<group_id>/leave/` | 普通成员 | 退出群组 |

添加或移除成员时，使用 `user_id` 或 `username`，且只能提供一个：

```json
{"username": "bob"}
```

群主不能移除自己；群主退出或解散需使用解散接口。

## 群消息

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `GET` | `/messages/groups/<group_id>/messages/` | 群成员 | 分页获取群消息 |
| `POST` | `/messages/groups/<group_id>/messages/` | 群成员 | 发送群消息 |
| `POST` | `/messages/groups/<group_id>/read/` | 群成员 | 将该群标记为已读 |
| `GET` | `/messages/groups/unread-count/` | 群成员 | 获取所有群组未读消息总数 |

发送请求：

```json
{"body": "大家好"}
```

群消息按创建时间倒序返回，消息包含 `id`、`group`、`sender_id`、`sender_username`、`sender_nickname`、`body` 和 `created_at`。

标记已读响应：

```json
{"marked_read_at": "2026-12-12T10:00:00Z"}
```

未读数量响应：

```json
{"unread_count": 4}
```

All existing REST APIs are also available over WebSocket at `/ws/api/`.
See [`websocket_api.md`](../websocket_api.md) for the request/response
protocol, authentication, multipart file upload, and ASGI deployment details.
