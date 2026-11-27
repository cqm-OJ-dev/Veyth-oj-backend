先自我吐槽一下，原开发者@cqiming不太行，导致后端程序docker部分bug多多 ：）

评测系统不太完整，请大家发挥想象修改它，可以添加或改bug

删除请先在 [Veyth OJ开发论坛](https://nightly.paw.msgbyte.com/main/group/68bbe16d716fc6a38f88ea86/68bbe16d716fc6a38f88ea82) 上报告,得到管理员同意后再删除文件

## 题目测试点

在 Django 管理后台的“题目测试点集合”中为每道题创建一条记录并上传 ZIP 文件。压缩包根目录放置按编号配对的 UTF-8 文本文件：`1.in` / `1.out`、`2.in` / `2.out`，编号从 1 开始且连续。

```json
testcases.zip
├── 1.in
├── 1.out
├── 2.in
├── 2.out
└── manifest.json  (可选)
```

可选的 `manifest.json` 是与测试点编号顺序对应的 JSON 数组，用于设置单点限制和分数；省略字段或填 `0` 时采用题目默认限制，分数默认 `10`：

```json
[
  {"score": 2},
  {"time_limit_ms": 500, "memory_limit_mb": 256, "score": 3}
]
```

后台会检查测试点配对和配置格式。ZIP 最大 50 MiB、解压后最大 100 MiB、单个测试文件最大 10 MiB、每题最多 2000 个测试点。上传的压缩包存放在服务器 `MEDIA_ROOT/problem_testcases/`；若题目尚未上传压缩包，评测仍会读取旧版逐测试点记录。

部署包含此改动后，运行 `python manage.py migrate --run-syncdb` 创建测试点集合表。
