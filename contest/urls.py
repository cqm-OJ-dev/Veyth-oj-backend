from django.urls import path

from .views import (
    ContestDetailView,
    ContestListCreateView,
    ContestProblemListView,
    ContestProblemManageView,
    ContestRegistrationView,
    CurrentUserContestRegistrationsView,
    ContestStandingView,
    ContestSubmissionListView,
    ContestSubmissionDetailView,
    ContestSubmitView,
)

app_name = 'contest'

urlpatterns = [
    path('', ContestListCreateView.as_view(), name='contest-list'),
    path('<int:pk>/', ContestDetailView.as_view(), name='contest-detail'),
    path(
        'my-registrations/',
        CurrentUserContestRegistrationsView.as_view(),
        name='my-registrations',
    ),
    path('<int:pk>/register/', ContestRegistrationView.as_view(), name='contest-register'),
    path('<int:pk>/problems/', ContestProblemListView.as_view(), name='contest-problems'),
    path('<int:pk>/problems/manage/', ContestProblemManageView.as_view(), name='contest-problems-manage'),
    path('<int:pk>/problems/<int:problem_id>/', ContestProblemManageView.as_view(), name='contest-problem-delete'),
    path('<int:pk>/submit/', ContestSubmitView.as_view(), name='contest-submit'),
    path('<int:pk>/submissions/', ContestSubmissionListView.as_view(), name='contest-submissions'),
    path('<int:pk>/submissions/<int:submission_id>/', ContestSubmissionDetailView.as_view(), name='contest-submission-detail'),
    path('<int:pk>/standing/', ContestStandingView.as_view(), name='contest-standing'),
]
