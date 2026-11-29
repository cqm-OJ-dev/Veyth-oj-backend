import os

from django.contrib import admin
from django import forms
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html

from .models import Example, Problem, ProblemTestCaseSet
from .testcase_files import read_test_case_archive

class ExampleInline(admin.StackedInline):
    model = Example
    extra = 1
    ordering = ('order',)

class ProblemTestCaseSetForm(forms.ModelForm):
    test_case_file = forms.FileField(
        label='测试点 ZIP 文件',
        help_text='ZIP：1.in/1.out、2.in/2.out 配对，可选 manifest.json 配置分值和限制。',
        widget=forms.FileInput,
    )

    class Meta:
        model = ProblemTestCaseSet
        fields = '__all__'

    def clean_test_case_file(self):
        test_case_file = self.cleaned_data['test_case_file']
        if test_case_file:
            position = test_case_file.tell()
            try:
                read_test_case_archive(test_case_file)
            except ValueError as error:
                raise forms.ValidationError(str(error)) from error
            finally:
                test_case_file.seek(position)
        return test_case_file


class ProblemTestCaseSetAdmin(admin.ModelAdmin):
    form = ProblemTestCaseSetForm
    list_display = ('problem', 'test_case_file_link', 'updated_at')
    readonly_fields = ('download_link',)
    search_fields = ('problem__title',)
    autocomplete_fields = ('problem',)

    def get_urls(self):
        custom_urls = [
            path(
                '<path:object_id>/download/',
                self.admin_site.admin_view(self.download_test_case_file),
                name='problems_problemtestcaseset_download',
            ),
        ]
        return custom_urls + super().get_urls()

    def download_url(self, obj):
        return reverse(
            'admin:problems_problemtestcaseset_download',
            args=[obj.pk],
        )

    @admin.display(description='测试点 ZIP 文件')
    def test_case_file_link(self, obj):
        if not obj.test_case_file:
            return '未上传'
        return format_html(
            '<a href="{}">下载 ZIP</a>',
            self.download_url(obj),
        )

    @admin.display(description='当前测试点文件')
    def download_link(self, obj):
        if not obj or not obj.test_case_file:
            return '尚未上传测试点文件'
        return format_html(
            '<a href="{}">下载当前测试点 ZIP</a>',
            self.download_url(obj),
        )

    def download_test_case_file(self, request, object_id):
        obj = get_object_or_404(
            self.get_queryset(request),
            pk=object_id,
        )
        if not self.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        if not obj.test_case_file or not obj.test_case_file.storage.exists(
            obj.test_case_file.name
        ):
            raise Http404('测试点文件不存在')
        return FileResponse(
            obj.test_case_file.open('rb'),
            as_attachment=True,
            filename=os.path.basename(obj.test_case_file.name),
        )

    def save_model(self, request, obj, form, change):
        old_file_name = None
        if change:
            old_file_name = type(obj).objects.filter(pk=obj.pk).values_list(
                'test_case_file',
                flat=True,
            ).first()
        super().save_model(request, obj, form, change)
        if old_file_name and old_file_name != obj.test_case_file.name:
            obj.test_case_file.storage.delete(old_file_name)

class ProblemAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'difficulty', 'time_limit_ms', 'memory_limit_mb',
                    'accepted', 'submissions', 'created_at', 'updated_at')
    search_fields = ('title', 'description', 'difficulty')
    list_filter = ('difficulty', 'created_at', 'updated_at')
    inlines = [ExampleInline]

admin.site.register(Problem, ProblemAdmin)
admin.site.register(ProblemTestCaseSet, ProblemTestCaseSetAdmin)
