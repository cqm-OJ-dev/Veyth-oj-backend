import os

from django.db.models import Q
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import DesktopIcon, DesktopFile


def _safe_name(name):
    """清理文件名：去路径分隔符、去首尾空白，保留常见字符。"""
    name = str(name or '').strip()
    name = name.replace('/', '').replace('\\', '').replace('\x00', '')
    return name[:255]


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
        parent_id = request.query_params.get('parent')
        qs = DesktopFile.objects.filter(user=user)
        if parent_id:
            qs = qs.filter(parent_id=parent_id)
        else:
            qs = qs.filter(parent__isnull=True)
        files = [{
            'id': f.id, 'name': f.name, 'kind': f.kind,
            'parent': f.parent_id, 'content': f.content if f.kind == 'file' else '',
            'x': f.x, 'y': f.y,
            'created_at': f.created_at.isoformat(),
        } for f in qs]
        return Response({'ok': True, 'files': files})

    name = _safe_name(request.data.get('name'))
    kind = request.data.get('kind', 'file')
    if not name:
        return Response({'ok': False, 'error': 'name is required'},
                        status=status.HTTP_400_BAD_REQUEST)
    if kind not in ('file', 'folder'):
        return Response({'ok': False, 'error': 'invalid kind'},
                        status=status.HTTP_400_BAD_REQUEST)

    parent_id = request.data.get('parent')
    parent = None
    if parent_id:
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

    f = DesktopFile.objects.create(
        user=user, name=name, kind=kind, parent=parent,
        content='' if kind == 'folder' else str(request.data.get('content', '')),
        x=int(request.data.get('x', 0) or 0),
        y=int(request.data.get('y', 0) or 0),
    )
    return Response({'ok': True, 'file': {
        'id': f.id, 'name': f.name, 'kind': f.kind,
        'parent': f.parent_id, 'content': f.content, 'x': f.x, 'y': f.y,
    }})


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def desktop_file_detail(request, file_id):
    """单个桌面文件的读取 / 改名 / 存内容 / 移动位置 / 删除。"""
    user = request.user
    f = DesktopFile.objects.filter(id=file_id, user=user).first()
    if not f:
        return Response({'ok': False, 'error': 'not found'},
                        status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response({'ok': True, 'file': {
            'id': f.id, 'name': f.name, 'kind': f.kind,
            'parent': f.parent_id, 'content': f.content,
            'x': f.x, 'y': f.y,
        }})

    if request.method == 'DELETE':
        f.delete()  # 级联删除子文件
        return Response({'ok': True})

    # PUT / PATCH：部分更新
    if 'name' in request.data:
        nm = _safe_name(request.data.get('name'))
        if nm:
            f.name = nm
    if 'content' in request.data and f.kind == 'file':
        f.content = str(request.data.get('content') or '')
    if 'x' in request.data:
        try:
            f.x = int(request.data.get('x'))
        except (TypeError, ValueError):
            pass
    if 'y' in request.data:
        try:
            f.y = int(request.data.get('y'))
        except (TypeError, ValueError):
            pass
    f.save()
    return Response({'ok': True, 'file': {
        'id': f.id, 'name': f.name, 'kind': f.kind,
        'parent': f.parent_id, 'content': f.content, 'x': f.x, 'y': f.y,
    }})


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
