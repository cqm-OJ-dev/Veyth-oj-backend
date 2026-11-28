from django.contrib import admin

from .models import Contest, ContestProblem, ContestRegistration, ContestSubmission


class ContestProblemInline(admin.TabularInline):
    model = ContestProblem
    extra = 1
    autocomplete_fields = ('problem',)


@admin.register(Contest)
class ContestAdmin(admin.ModelAdmin):
    list_display = ('title', 'start_time', 'end_time', 'is_public', 'require_registration')
    list_filter = ('is_public', 'require_registration')
    search_fields = ('title', 'description')
    inlines = (ContestProblemInline,)


@admin.register(ContestRegistration)
class ContestRegistrationAdmin(admin.ModelAdmin):
    list_display = ('contest', 'user', 'created_at')
    list_filter = ('contest',)
    search_fields = ('contest__title', 'user__username')


@admin.register(ContestSubmission)
class ContestSubmissionAdmin(admin.ModelAdmin):
    list_display = ('contest', 'contest_problem', 'submission', 'created_at')
    list_filter = ('contest',)
