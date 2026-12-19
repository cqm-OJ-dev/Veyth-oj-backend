import asyncio
import base64
import json
import logging
import re
import uuid
from urllib.parse import urlencode

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.core.asgi import get_asgi_application


MAX_REQUEST_BYTES = 10 * 1024 * 1024
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
logger = logging.getLogger(__name__)
HTTP_METHODS = {'GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD'}
FORBIDDEN_HEADERS = {
    'connection',
    'content-length',
    'host',
    'keep-alive',
    'proxy-authenticate',
    'proxy-authorization',
    'te',
    'trailer',
    'transfer-encoding',
    'upgrade',
}
TOKEN_RE = re.compile(r'^[!#$%&\'*+.^_`|~0-9A-Za-z-]+$')

django_asgi_application = get_asgi_application()


class ResponseTooLarge(Exception):
    pass


class APIWebSocketConsumer(AsyncJsonWebsocketConsumer):
    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            await self._send_error(None, 'invalid_request', '消息必须是 JSON 对象。')
            return

        request_id = content.get('id')
        try:
            request_scope, request_body = self._build_request(content)
        except (ValueError, TypeError) as error:
            await self._send_error(request_id, 'invalid_request', str(error))
            return

        try:
            response_status, response_headers, response_body = (
                await self._call_django(request_scope, request_body)
            )
            response = self._format_response(
                request_id,
                response_status,
                response_headers,
                response_body,
            )
            await self.send_json(response)
        except ResponseTooLarge as error:
            await self._send_error(
                request_id,
                'response_too_large',
                str(error),
                status=413,
            )
        except Exception:
            logger.exception('Unhandled error while proxying a WebSocket API request.')
            await self._send_error(
                request_id,
                'internal_error',
                '处理 WebSocket API 请求时发生服务端错误。',
                status=500,
            )

    def _build_request(self, content):
        method = content.get('method')
        if not isinstance(method, str) or method.upper() not in HTTP_METHODS:
            raise ValueError(f'method 必须是以下之一：{", ".join(sorted(HTTP_METHODS))}。')
        method = method.upper()

        path = content.get('path')
        if (
            not isinstance(path, str)
            or not path.startswith('/')
            or path.startswith('//')
            or '?' in path
            or '#' in path
            or '\\' in path
            or any(segment == '..' for segment in path.split('/'))
            or path.startswith('/ws/')
        ):
            raise ValueError('path 必须是站内 HTTP API 路径，query 请单独传入。')

        query = content.get('query', '')
        if isinstance(query, dict):
            query_string = urlencode(query, doseq=True)
        elif isinstance(query, str):
            query_string = query.lstrip('?')
        else:
            raise ValueError('query 必须是字符串或对象。')
        if '#' in query_string:
            raise ValueError('query 不能包含 URL fragment。')

        headers = self._build_headers(content.get('headers', {}))
        headers.extend(self._connection_headers(headers))
        body, content_type = self._build_body(
            content.get('body'),
            content.get('body_base64'),
            content.get('body_format', 'json'),
            headers,
        )
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError('请求体不能超过 10 MiB。')
        if content_type and not any(name == b'content-type' for name, _ in headers):
            headers.append((b'content-type', content_type.encode('latin-1')))
        headers.append((b'content-length', str(len(body)).encode('ascii')))

        scheme = 'https' if self.scope.get('scheme') == 'wss' else 'http'
        return ({
            'type': 'http',
            'asgi': {'version': '3.0', 'spec_version': '2.3'},
            'http_version': '1.1',
            'method': method,
            'scheme': scheme,
            'path': path,
            'raw_path': path.encode('utf-8'),
            'query_string': query_string.encode('utf-8'),
            'root_path': '',
            'headers': headers,
            'client': self.scope.get('client'),
            'server': self.scope.get('server'),
            'extensions': {},
        }, body)

    def _connection_headers(self, request_headers):
        names = {name for name, _ in request_headers}
        connection_headers = []
        for name, value in self.scope.get('headers', []):
            if name in (b'host', b'cookie') and name not in names:
                connection_headers.append((name, value))
        if b'host' not in names and not any(
            name == b'host' for name, _ in connection_headers
        ):
            server = self.scope.get('server')
            if server:
                host, port = server
                host_value = host if port in (80, 443) else f'{host}:{port}'
                connection_headers.append((b'host', host_value.encode('latin-1')))
        return connection_headers

    def _build_headers(self, headers):
        if isinstance(headers, dict):
            items = headers.items()
        elif isinstance(headers, list):
            items = []
            for entry in headers:
                if (
                    not isinstance(entry, (list, tuple))
                    or len(entry) != 2
                ):
                    raise ValueError(
                        'headers 数组的每一项必须是 [name, value]。'
                    )
                items.append(entry)
        else:
            raise ValueError('headers 必须是对象或 [name, value] 数组。')
        result = []
        for name, value in items:
            if not isinstance(name, str) or not TOKEN_RE.fullmatch(name):
                raise ValueError('请求头名称无效。')
            normalized_name = name.lower()
            if normalized_name in FORBIDDEN_HEADERS:
                raise ValueError(f'不允许手动设置 {name} 请求头。')
            if not isinstance(value, str) or '\r' in value or '\n' in value:
                raise ValueError(f'{name} 请求头值无效。')
            try:
                result.append((
                    normalized_name.encode('ascii'),
                    value.encode('latin-1'),
                ))
            except UnicodeEncodeError as error:
                raise ValueError(f'{name} 请求头必须使用 Latin-1 字符。') from error
        return result

    def _build_body(self, body, body_base64, body_format, headers):
        if body is not None and body_base64 is not None:
            raise ValueError('body 和 body_base64 不能同时提供。')
        if body_base64 is not None:
            if not isinstance(body_base64, str):
                raise ValueError('body_base64 必须是 Base64 字符串。')
            try:
                raw_body = base64.b64decode(body_base64, validate=True)
            except (ValueError, base64.binascii.Error) as error:
                raise ValueError('body_base64 格式无效。') from error
            return raw_body, None

        if body is None:
            return b'', None
        if body_format == 'multipart' and any(
            name == b'content-type' for name, _ in headers
        ):
            raise ValueError('multipart 的 Content-Type 会自动生成，不要手动设置。')
        if body_format == 'json':
            return json.dumps(body, ensure_ascii=False).encode('utf-8'), 'application/json'
        if body_format == 'form':
            if not isinstance(body, dict):
                raise ValueError('form body 必须是对象。')
            return urlencode(body, doseq=True).encode('utf-8'), (
                'application/x-www-form-urlencoded'
            )
        if body_format == 'multipart':
            return self._encode_multipart(body)
        raise ValueError('body_format 仅支持 json、form 或 multipart。')

    def _encode_multipart(self, body):
        if not isinstance(body, dict):
            raise ValueError('multipart body 必须是对象。')
        boundary = f'----CopilotWS{uuid.uuid4().hex}'
        chunks = []
        for field_name, value in body.items():
            if not isinstance(field_name, str) or not field_name:
                raise ValueError('multipart 字段名必须是非空字符串。')
            self._validate_multipart_token(field_name, 'multipart 字段名')
            values = value if isinstance(value, list) else [value]
            for item in values:
                chunks.append(f'--{boundary}\r\n'.encode('ascii'))
                if isinstance(item, dict) and 'base64' in item:
                    filename = item.get('filename', 'upload.bin')
                    content_type = item.get('content_type', 'application/octet-stream')
                    if not isinstance(filename, str) or '\r' in filename or '\n' in filename:
                        raise ValueError('上传文件名无效。')
                    if not isinstance(content_type, str) or '\r' in content_type or '\n' in content_type:
                        raise ValueError('上传文件 content_type 无效。')
                    try:
                        file_data = base64.b64decode(item['base64'], validate=True)
                    except (ValueError, base64.binascii.Error) as error:
                        raise ValueError(f'{field_name} 文件的 base64 无效。') from error
                    chunks.append(
                        f'Content-Disposition: form-data; name="{field_name}"; '
                        f'filename="{filename}"\r\n'.encode('utf-8')
                    )
                    chunks.append(
                        f'Content-Type: {content_type}\r\n\r\n'.encode('latin-1')
                    )
                    chunks.append(file_data)
                else:
                    if isinstance(item, (dict, list)):
                        raise ValueError(
                            f'{field_name} multipart 字段必须是字符串、数字或文件对象。'
                        )
                    disposition = (
                        f'Content-Disposition: form-data; name="{field_name}"'
                        '\r\n\r\n'
                    ).encode('utf-8')
                    chunks.append(disposition)
                    chunks.append(str(item).encode('utf-8'))
                chunks.append(b'\r\n')
        chunks.append(f'--{boundary}--\r\n'.encode('ascii'))
        return b''.join(chunks), f'multipart/form-data; boundary={boundary}'

    @staticmethod
    def _validate_multipart_token(value, label):
        if any(char in value for char in ('"', '\r', '\n')):
            raise ValueError(f'{label}无效。')

    async def _call_django(self, scope, request_body):
        request_sent = False
        response_status = None
        response_headers = []
        response_chunks = []
        response_size = 0

        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {
                    'type': 'http.request',
                    'body': request_body,
                    'more_body': False,
                }
            await asyncio.Future()

        async def send(message):
            nonlocal response_status, response_headers, response_size
            if message['type'] == 'http.response.start':
                response_status = message['status']
                response_headers = message.get('headers', [])
            elif message['type'] == 'http.response.body':
                chunk = message.get('body', b'')
                response_size += len(chunk)
                if response_size > MAX_RESPONSE_BYTES:
                    raise ResponseTooLarge(
                        '响应体超过 20 MiB，不能通过 WebSocket 返回。'
                    )
                response_chunks.append(chunk)

        await django_asgi_application(scope, receive, send)
        if response_status is None:
            raise RuntimeError('Django 未返回 HTTP 响应。')
        return response_status, response_headers, b''.join(response_chunks)

    def _format_response(self, request_id, response_status, raw_headers, body):
        headers = [
            [name.decode('latin-1'), value.decode('latin-1')]
            for name, value in raw_headers
        ]
        content_type = next(
            (
                value
                for name, value in headers
                if name.lower() == 'content-type'
            ),
            '',
        )
        response = {
            'type': 'response',
            'id': request_id,
            'status': response_status,
            'headers': headers,
        }
        if 'application/json' in content_type:
            try:
                response['body'] = json.loads(body.decode('utf-8'))
                return response
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass
        try:
            response['body'] = body.decode('utf-8')
        except UnicodeDecodeError:
            response['body_base64'] = base64.b64encode(body).decode('ascii')
        return response

    async def _send_error(self, request_id, code, detail, status=400):
        await self.send_json({
            'type': 'response',
            'id': request_id,
            'status': status,
            'error': {'code': code, 'detail': detail},
        })
