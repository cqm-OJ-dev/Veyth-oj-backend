from django.contrib import admin
from django import forms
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
    list_display = ('problem', 'test_case_file', 'updated_at')
    search_fields = ('problem__title',)
    autocomplete_fields = ('problem',)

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
