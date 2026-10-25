先自我吐槽一下，原开发者@cqiming不太行，导致后端程序docker部分bug多多 ：）

评测系统不太完整，请大家发挥想象修改它，可以添加或改bug

删除请先在 [Veyth OJ开发论坛](https://nightly.paw.msgbyte.com/main/group/68bbe16d716fc6a38f88ea86/68bbe16d716fc6a38f88ea82) 上报告,得到管理员同意后再删除文件

## 注册邮箱验证

部署时通过后端运行环境设置 `RESEND_API_KEY` 和 `RESEND_FROM_EMAIL`；前者是 Resend API key，后者必须是已在 Resend 验证的发件人地址。密钥只由后端读取，不要放入前端环境变量或构建产物。执行 Django 数据库迁移后即可启用。

先调用 `POST /api/auth/email-verification/send/`，请求 JSON 为 `{"email":"name@example.com"}`。成功返回 `202 {"message":"验证码已发送，请查收邮件"}`。同一邮箱每分钟最多发送一次；格式错误或已注册邮箱返回 `400 {"error":"..."}`，频率过高返回 `429 {"error":"请求过于频繁，请稍后再试"}`，邮件配置缺失或 Resend 投递失败返回 `503 {"error":"邮件服务暂不可用，请稍后重试"}`。

注册调用 `POST /api/auth/register/`，JSON 必须包含 `username`、`email`、`password` 和 `verification_code`（6 位数字）。成功仍返回 `201 {"message":"注册成功"}`；字段无效、验证码错误/过期/已使用或用户名/邮箱已存在返回 `400 {"error":"..."}`。验证码 10 分钟有效，错误尝试最多 5 次，并且仅在注册成功时消费。
