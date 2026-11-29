from django.db.models import Q
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from contest.models import Contest
from judge.models import Submission
from problems.models import Problem


class SearchView(APIView):
    permission_classes = [AllowAny]
    result_limit = 20

    def get(self, request):
        term = request.query_params.get('m', '').strip()
        if not term:
            return Response(
                {'error': '搜索词参数 m 不能为空'},
                status=400,
            )

        contests = Contest.objects.filter(
            Q(title__icontains=term) | Q(description__icontains=term),
            is_public=True,
        ).order_by('-start_time')[:self.result_limit]
        problems = Problem.objects.filter(
            Q(title__icontains=term) | Q(description__icontains=term),
        ).order_by('id')[:self.result_limit]
        submissions = Submission.objects.filter(
            Q(code__icontains=term)
            | Q(problem__title__icontains=term)
            | Q(problem__description__icontains=term)
        ).select_related('problem', 'user').order_by('-created_at')[
            :self.result_limit
        ]

        return Response({
            'query': term,
            'contests': [
                {
                    'id': contest.id,
                    'title': contest.title,
                    'description': contest.description,
                    'start_time': contest.start_time,
                    'end_time': contest.end_time,
                    'status': contest.status,
                }
                for contest in contests
            ],
            'problems': [
                {
                    'id': problem.id,
                    'title': problem.title,
                    'description': problem.description,
                    'difficulty': problem.difficulty,
                }
                for problem in problems
            ],
            'submissions': [
                {
                    'id': submission.id,
                    'problem_id': submission.problem_id,
                    'problem_title': submission.problem.title,
                    'language': submission.language,
                    'status': submission.status,
                    'score': submission.score,
                    'username': (
                        submission.user.username if submission.user else None
                    ),
                    'created_at': submission.created_at,
                }
                for submission in submissions
            ],
        })
