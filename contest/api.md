# Contest API

所有接口前缀为 `/contest/`。

## 比赛管理与查询

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `GET` | `/contest/` | 公开 | 查询公开比赛列表 |
| `POST` | `/contest/` | 管理员 | 创建比赛 |
| `GET` | `/contest/<contest_id>/` | 公开 | 查询比赛详情 |
| `PATCH` | `/contest/<contest_id>/` | 管理员 | 修改比赛 |
| `DELETE` | `/contest/<contest_id>/` | 管理员 | 删除比赛 |

创建/修改比赛请求字段：

```json
{
  "title": "周赛",
  "description": "比赛说明",
  "start_time": "2026-12-01T10:00:00Z",
  "end_time": "2026-12-01T12:00:00Z",
  "is_public": true,
  "require_registration": true
}
```

比赛详情返回 `status`：`Upcoming`、`Running` 或 `Ended`。

## 报名

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `POST` | `/contest/<contest_id>/register/` | 登录用户 | 报名比赛 |
| `DELETE` | `/contest/<contest_id>/register/` | 登录用户 | 取消报名 |
| `GET` | `/contest/my-registrations/` | 登录用户 | 获取当前用户的比赛报名信息 |

报名成功：`201 {"message":"报名成功","registered":true}`。

获取我的报名列表成功时返回分页结构，每项包含报名 ID、比赛 ID/标题、比赛状态、比赛开始和结束时间以及报名时间。该接口只返回认证用户自己的报名（包括其报名的非公开比赛）：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 8,
      "contest_id": 12,
      "contest_title": "周赛",
      "contest_status": "Running",
      "start_time": "2026-12-01T10:00:00Z",
      "end_time": "2026-12-01T12:00:00Z",
      "created_at": "2026-12-01T09:30:00Z"
    }
  ]
}
```

## 比赛题目

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `GET` | `/contest/<contest_id>/problems/` | 公开 | 查询比赛题目 |
| `POST` | `/contest/<contest_id>/problems/manage/` | 管理员 | 添加题目 |
| `DELETE` | `/contest/<contest_id>/problems/<problem_id>/` | 管理员 | 移除题目 |

添加题目请求：

```json
{
  "problem_id": 123,
  "label": "A",
  "order": 1
}
```

题目号必须在同一比赛中唯一。

## 比赛提交与评测

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `POST` | `/contest/<contest_id>/submit/` | 登录用户 | 提交代码并评测 |
| `GET` | `/contest/<contest_id>/submissions/` | 公开 | 查询比赛提交列表 |
| `GET` | `/contest/<contest_id>/submissions/<submission_id>/` | 公开 | 查询提交详情和各测试点结果 |

比赛提交请求：

```json
{
  "problem_id": 123,
  "language": "cpp",
  "code": "#include <iostream>\nint main() {}"
}
```

提交前端必须满足：

- 比赛已经开始且尚未结束。
- 启用报名时，用户必须已报名。
- `problem_id` 必须属于该比赛。
- C/C++ 评测复用评测环境的 `reusecode`；评测逻辑复用 `judge` 应用。

成功返回提交详情，结构与普通提交一致，并包含 `case_results`。

## 排行榜

| 方法 | 路径 | 权限 | 功能 |
|---|---|---|---|
| `GET` | `/contest/<contest_id>/standing/` | 公开 | 查询 ACM 排行榜 |

排行榜按通过题数降序、罚时升序、用户名升序排列。每题首次 AC 前的失败提交数按每次 20 分钟计算；耗时按比赛开始到首次 AC 的分钟数计算。
