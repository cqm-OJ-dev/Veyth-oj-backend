import logging

import requests
from django.conf import settings
from django.utils.html import escape


logger = logging.getLogger(__name__)


class EmailConfigurationError(Exception):
    pass


class EmailDeliveryError(Exception):
    pass


def send_verification_email(email, code):
    api_key = settings.RESEND_API_KEY
    from_email = settings.RESEND_FROM_EMAIL
    if not api_key or not from_email:
        logger.error('Resend email service is missing RESEND_API_KEY or RESEND_FROM_EMAIL')
        raise EmailConfigurationError

    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width, initial-scale=1.0"/><title>您的cqm-studio验证码</title></head><body style="margin:0;padding:0;background-color:#f5f7fa;font-family:Arial,'Microsoft YaHei',sans-serif;"><table width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;margin:20px auto;background-color:#ffffff;border:1px solid #e1e4e8;"><tr><td style="padding:25px 20px;text-align:center;background-color:#667eea;"><h1 style="margin:0;color:#ffffff;font-size:20px;font-weight:600;letter-spacing:1px;">cqm-studio 身份验证</h1></td></tr><tr><td style="padding:40px 30px;"><p style="margin:0 0 20px;font-size:16px;color:#333333;line-height:1.6;">您好！</p><p style="margin:0 0 30px;font-size:15px;color:#555555;line-height:1.6;">您正在进行账号验证操作，本次操作的验证码如下：</p><div style="padding:20px;background-color:#f0f4ff;border-left:4px solid #667eea;text-align:center;margin-bottom:30px;"><span style="font-size:32px;font-weight:700;letter-spacing:8px;color:#333333;">{{验证码}}</span></div><p style="margin:0 0 20px;font-size:14px;color:#666666;line-height:1.6;">该验证码<strong style="color:#e74c3c;">接收后10分钟内有效</strong>，请尽快完成验证。</p><p style="margin:0;font-size:14px;color:#999999;line-height:1.6;">如非本人操作，请忽略此邮件。请勿将验证码泄露给他人。</p></td></tr><tr><td style="padding:20px;text-align:center;background-color:#fafafa;border-top:1px solid #eeeeee;"><p style="margin:0 0 5px;font-size:12px;color:#999999;">此邮件由 cqm-studio 系统自动发送</p><p style="margin:0;font-size:12px;color:#cccccc;">© 2026 cqm-studio</p></td></tr></table></body></html>"""
    payload = {
        'from': from_email,
        'to': [email],
        'subject': '您的cqm-studio验证码',
        'html': html.replace('{{验证码}}', escape(code)),
    }

    try:
        response = requests.post(
            'https://api.resend.com/emails',
            json=payload,
            headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
            timeout=10,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        logger.exception('Resend failed to deliver an email verification code')
        raise EmailDeliveryError from error
