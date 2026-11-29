# 搜索 API

## 搜索比赛、题目和提交记录

`GET /search?m=<搜索词>`（也支持 `/search/?m=<搜索词>`）

无需身份认证。搜索词不区分大小写：

- 比赛：匹配公开比赛的标题或描述。
- 题目：匹配题目标题或描述。
- 提交记录：匹配提交源码、关联题目标题或题目描述。

每类最多返回 20 条。提交结果仅返回记录摘要，不包含源码。

### 请求示例

```http
GET /search?m=needle
```

### 成功响应

```json
{
  "query": "needle",
  "contests": [
    {
      "id": 1,
      "title": "Needle contest",
      "description": "A public contest",
      "start_time": "2026-11-29T04:00:00Z",
      "end_time": "2026-11-29T05:00:00Z",
      "status": "Running"
    }
  ],
  "problems": [
    {
      "id": 2,
      "title": "Number addition",
      "description": "Find the needle",
      "difficulty": "Easy"
    }
  ],
  "submissions": [
    {
      "id": 3,
      "problem_id": 2,
      "problem_title": "Number addition",
      "language": "python",
      "status": "Accepted",
      "score": 100,
      "username": "alice",
      "created_at": "2026-11-29T04:30:00Z"
    }
  ]
}
```

未提供搜索词或搜索词为空时返回 `400`：

```json
{
  "error": "搜索词参数 m 不能为空"
}
```
