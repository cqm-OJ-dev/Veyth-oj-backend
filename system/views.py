import os

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status

from .models import DesktopIcon, DesktopFile


def _safe_name(name):
    """清理文件名：去路径分隔符、去首尾空白，保留常见字符。"""
    name = str(name or '').strip()
    name = name.replace('/', '').replace('\\', '').replace('\x00', '')
    return name[:255]


def _parse_parent_id(value):
    if value in (None, ''):
        return None
    try:
        parent_id = int(value)
    except (TypeError, ValueError):
        return False
    return parent_id if parent_id > 0 else False


def _serialize_desktop_file(file_obj):
    return {
        'id': file_obj.id,
        'name': file_obj.name,
        'kind': file_obj.kind,
        'parent': file_obj.parent_id,
        'content': file_obj.content if file_obj.kind == 'file' else '',
        'x': file_obj.x,
        'y': file_obj.y,
        'created_at': file_obj.created_at.isoformat(),
        'updated_at': file_obj.updated_at.isoformat(),
    }


def _parse_position(value, field):
    try:
        return int(value or 0)
    except (TypeError, ValueError) as error:
        raise ValueError(f'{field} must be an integer') from error


def _would_create_parent_cycle(file_obj, parent):
    ancestor = parent
    while ancestor is not None:
        if ancestor.pk == file_obj.pk:
            return True
        ancestor = ancestor.parent
    return False


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def desktop_icons(request):
    """GET 返回当前用户所有图标位置 {key: {x,y}}；POST 批量保存位置。"""
    user = request.user
    if request.method == 'GET':
        data = {
            i.key: {'x': i.x, 'y': i.y}
            for i in DesktopIcon.objects.filter(user=user)
        }
        return Response({'ok': True, 'icons': data})

    items = request.data.get('icons')
    if not isinstance(items, list):
        return Response({'ok': False, 'error': 'icons must be a list'},
                        status=status.HTTP_400_BAD_REQUEST)
    saved = []
    for item in items:
        if not isinstance(item, dict):
            continue
        key = _safe_name(item.get('key'))
        if not key:
            continue
        try:
            x = int(item.get('x', 0))
            y = int(item.get('y', 0))
        except (TypeError, ValueError):
            continue
        obj, _ = DesktopIcon.objects.update_or_create(
            user=user, key=key, defaults={'x': x, 'y': y}
        )
        saved.append({'key': obj.key, 'x': obj.x, 'y': obj.y})
    return Response({'ok': True, 'saved': saved})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def desktop_files(request):
    """GET 列出当前用户桌面文件；POST 新建文件/文件夹。"""
    user = request.user
    if request.method == 'GET':
        parent_id = _parse_parent_id(request.query_params.get('parent'))
        if parent_id is False:
            return Response(
                {'ok': False, 'error': 'invalid parent folder'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        qs = DesktopFile.objects.filter(user=user)
        if parent_id is None:
            qs = qs.filter(parent__isnull=True)
        else:
            parent = DesktopFile.objects.filter(
                id=parent_id,
                user=user,
                kind='folder',
            ).first()
            if parent is None:
                return Response(
                    {'ok': False, 'error': 'parent folder not found'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            qs = qs.filter(parent=parent)
        files = [_serialize_desktop_file(file_obj) for file_obj in qs]
        return Response({'ok': True, 'files': files})

    name = _safe_name(request.data.get('name'))
    kind = request.data.get('kind', 'file')
    if not name:
        return Response({'ok': False, 'error': 'name is required'},
                        status=status.HTTP_400_BAD_REQUEST)
    if kind not in ('file', 'folder'):
        return Response({'ok': False, 'error': 'invalid kind'},
                        status=status.HTTP_400_BAD_REQUEST)

    parent_id = _parse_parent_id(request.data.get('parent'))
    if parent_id is False:
        return Response(
            {'ok': False, 'error': 'invalid parent folder'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    parent = None
    if parent_id is not None:
        parent = DesktopFile.objects.filter(id=parent_id, user=user, kind='folder').first()
        if not parent:
            return Response({'ok': False, 'error': 'parent folder not found'},
                            status=status.HTTP_404_NOT_FOUND)

    # 同名冲突自动加序号（Windows 风格：新建文本文档 (2)）
    base = name
    n = 2
    while DesktopFile.objects.filter(user=user, parent=parent, name=name).exists():
        stem, ext = os.path.splitext(base)
        name = f'{stem} ({n}){ext}'
        n += 1

    content = request.data.get('content', '')
    if not isinstance(content, str):
        return Response(
            {'ok': False, 'error': 'content must be a string'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        x = _parse_position(request.data.get('x', 0), 'x')
        y = _parse_position(request.data.get('y', 0), 'y')
    except ValueError as error:
        return Response(
            {'ok': False, 'error': str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    file_obj = DesktopFile.objects.create(
        user=user,
        name=name,
        kind=kind,
        parent=parent,
        content='' if kind == 'folder' else content,
        x=x,
        y=y,
    )
    return Response(
        {'ok': True, 'file': _serialize_desktop_file(file_obj)}
    )


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def desktop_file_detail(request, file_id):
    """单个桌面文件的读取 / 改名 / 存内容 / 移动位置 / 删除。"""
    user = request.user
    file_obj = DesktopFile.objects.filter(id=file_id, user=user).first()
    if not file_obj:
        return Response({'ok': False, 'error': 'not found'},
                        status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(
            {'ok': True, 'file': _serialize_desktop_file(file_obj)}
        )

    if request.method == 'DELETE':
        file_obj.delete()  # 级联删除子文件
        return Response({'ok': True})

    # PUT / PATCH：部分更新
    if 'name' in request.data:
        nm = _safe_name(request.data.get('name'))
        if not nm:
            return Response(
                {'ok': False, 'error': 'name is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        file_obj.name = nm
    if 'content' in request.data and file_obj.kind == 'file':
        content = request.data.get('content')
        if not isinstance(content, str):
            return Response(
                {'ok': False, 'error': 'content must be a string'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        file_obj.content = content
    if 'parent' in request.data:
        parent_id = _parse_parent_id(request.data.get('parent'))
        if parent_id is False:
            return Response(
                {'ok': False, 'error': 'invalid parent folder'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        parent = None
        if parent_id is not None:
            parent = DesktopFile.objects.filter(
                id=parent_id,
                user=user,
                kind='folder',
            ).first()
            if parent is None:
                return Response(
                    {'ok': False, 'error': 'parent folder not found'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if file_obj.kind == 'folder' and _would_create_parent_cycle(
                file_obj,
                parent,
            ):
                return Response(
                    {'ok': False, 'error': 'cannot move a folder into itself or its descendants'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        file_obj.parent = parent
    if 'x' in request.data:
        try:
            file_obj.x = _parse_position(request.data.get('x'), 'x')
        except (TypeError, ValueError):
            return Response(
                {'ok': False, 'error': 'x must be an integer'},
                status=status.HTTP_400_BAD_REQUEST,
            )
    if 'y' in request.data:
        try:
            file_obj.y = _parse_position(request.data.get('y'), 'y')
        except (TypeError, ValueError):
            return Response(
                {'ok': False, 'error': 'y must be an integer'},
                status=status.HTTP_400_BAD_REQUEST,
            )
    file_obj.save()
    return Response(
        {'ok': True, 'file': _serialize_desktop_file(file_obj)}
    )


@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def desktop_preference(request):
    """当前用户的桌面偏好（壁纸）。GET 读取，PUT/PATCH 保存。"""
    from .models import DesktopPreference
    pref, _ = DesktopPreference.objects.get_or_create(user=request.user)
    if request.method == 'GET':
        return Response({'ok': True, 'wallpaper': pref.wallpaper or 'default'})
    wallpaper = request.data.get('wallpaper')
    if wallpaper is None:
        return Response({'ok': False, 'error': 'wallpaper is required'},
                        status=status.HTTP_400_BAD_REQUEST)
    pref.wallpaper = str(wallpaper)[:200]
    pref.save()
    return Response({'ok': True, 'wallpaper': pref.wallpaper})


@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([AllowAny])
def site_settings(request):
    """站点设置（公开读，superuser 写）：管理平台开关与加载动画自定义 Logo。"""
    from .models import SiteSettings

    try:
        s = SiteSettings.get_solo()
    except Exception:
        if request.method == 'GET':
            return Response({'ok': True, 'admin_enabled': True, 'loading_logo': ''})
        return Response({'ok': False, 'error': '站点设置未就绪'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    if request.method == 'GET':
        return Response({
            'ok': True,
            'admin_enabled': bool(s.admin_enabled),
            'loading_logo': getattr(s, 'loading_logo', '') or '',
        })

    if not (request.user and getattr(request.user, 'is_superuser', False)):
        return Response({'ok': False, 'error': '仅超级管理员可修改站点设置'},
                        status=status.HTTP_403_FORBIDDEN)

    if 'admin_enabled' in request.data:
        s.admin_enabled = bool(request.data.get('admin_enabled'))
    if 'loading_logo' in request.data:
        logo = str(request.data.get('loading_logo') or '').strip()[:500]
        if logo and not (logo.startswith(('http://', 'https://', '/', 'data:image/'))):
            return Response({'ok': False, 'error': 'Logo 需为 http(s) 链接、站内路径或 data:image'},
                            status=status.HTTP_400_BAD_REQUEST)
        s.loading_logo = logo
    s.save()
    return Response({'ok': True, 'admin_enabled': bool(s.admin_enabled), 'loading_logo': s.loading_logo})
