from django.db import models


class SiteSettings(models.Model):
    """站点级别的设置（单例模型）。"""
    admin_enabled = models.BooleanField('管理平台启用', default=True)
    # 加载动画中央 Logo：留空则使用 OJ 默认 Logo（/logo.png）。支持 URL 或 data:image/...
    loading_logo = models.CharField('加载动画Logo', max_length=500, blank=True, default='')
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    def __str__(self):
        return f"SiteSettings(admin_enabled={self.admin_enabled})"

    @classmethod
    def get_solo(cls):
        obj, created = cls.objects.get_or_create(pk=1)
        return obj

    class Meta:
        verbose_name = '站点设置'
        verbose_name_plural = '站点设置'


class DesktopIcon(models.Model):
    """桌面图标位置（按用户 + 图标 key 持久化）。"""
    user = models.ForeignKey(
        'user.User', on_delete=models.CASCADE, related_name='desktop_icons'
    )
    key = models.CharField('图标标识', max_length=100)
    x = models.IntegerField('横坐标', default=0)
    y = models.IntegerField('纵坐标', default=0)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '桌面图标位置'
        verbose_name_plural = '桌面图标位置'
        constraints = [
            models.UniqueConstraint(fields=['user', 'key'], name='uniq_desktop_icon_user_key'),
        ]

    def __str__(self):
        return f'{self.user_id}:{self.key}@{self.x},{self.y}'


class DesktopFile(models.Model):
    """桌面上的虚拟文件/文件夹（按用户，支持文件夹层级）。"""
    KIND_CHOICES = [('file', '文本文件'), ('folder', '文件夹')]

    user = models.ForeignKey(
        'user.User', on_delete=models.CASCADE, related_name='desktop_files'
    )
    name = models.CharField('名称', max_length=255)
    kind = models.CharField('类型', max_length=10, choices=KIND_CHOICES, default='file')
    parent = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='children'
    )
    content = models.TextField('文本内容', blank=True, default='')
    x = models.IntegerField('横坐标', default=0)
    y = models.IntegerField('纵坐标', default=0)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '桌面文件'
        verbose_name_plural = '桌面文件'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user_id}:{self.name}({self.kind})'


class DesktopPreference(models.Model):
    """桌面个性化设置（按用户单例）：壁纸等。"""
    user = models.OneToOneField(
        'user.User', on_delete=models.CASCADE, related_name='desktop_preference'
    )
    wallpaper = models.CharField('壁纸', max_length=200, blank=True, default='default')

    class Meta:
        verbose_name = '桌面偏好'
        verbose_name_plural = '桌面偏好'

    def __str__(self):
        return f'{self.user_id}:{self.wallpaper}'
