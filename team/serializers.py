from rest_framework import serializers

from problems.testcase_files import read_test_case_archive

from .models import Team, TeamMembership


class TeamMemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source='user.id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    nickname = serializers.CharField(source='user.nickname', read_only=True)
    avatar = serializers.CharField(source='user.avatar', read_only=True)

    class Meta:
        model = TeamMembership
        fields = [
            'user_id',
            'username',
            'nickname',
            'avatar',
            'role',
            'manage_members',
            'manage_problems',
            'manage_problem_sets',
            'manage_assignments',
            'manage_contests',
            'joined_at',
        ]
        read_only_fields = fields


class TeamSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(read_only=True)
    is_member = serializers.BooleanField(read_only=True)

    class Meta:
        model = Team
        fields = [
            'id',
            'name',
            'description',
            'is_public',
            'join_policy',
            'owner',
            'member_count',
            'is_member',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'owner',
            'member_count',
            'is_member',
            'created_at',
            'updated_at',
        ]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('团队名称不能为空。')
        queryset = Team.objects.filter(name__iexact=value)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError('团队名称已存在。')
        return value


class TeamJoinRequestSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source='user.id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        from .models import TeamJoinRequest
        model = TeamJoinRequest
        fields = ['id', 'team_id', 'user_id', 'username', 'status', 'created_at']
        read_only_fields = fields


class CreateInvitationSerializer(serializers.Serializer):
    max_uses = serializers.IntegerField(min_value=1, max_value=100, default=1)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


class TeamProblemCreateSerializer(serializers.Serializer):
    problem_id = serializers.IntegerField(min_value=1, required=False)
    title = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False, allow_blank=False)
    difficulty = serializers.ChoiceField(
        choices=['Easy', 'Medium', 'Hard'],
        required=False,
    )
    time_limit_ms = serializers.IntegerField(min_value=1, required=False)
    memory_limit_mb = serializers.IntegerField(min_value=17, max_value=2047, required=False)
    test_case_file = serializers.FileField(
        required=False,
        allow_empty_file=False,
    )

    def validate(self, attrs):
        if 'problem_id' in attrs:
            content_fields = {
                'title',
                'description',
                'difficulty',
                'time_limit_ms',
                'memory_limit_mb',
                'test_case_file',
            }
            if content_fields.intersection(attrs):
                raise serializers.ValidationError(
                    '引用公共题目时不能同时提交新题目内容。'
                )
        elif not all(
            key in attrs
            for key in ('title', 'description', 'test_case_file')
        ):
            raise serializers.ValidationError(
                '创建题目必须提供 title、description 和 test_case_file，或只提供 problem_id。'
            )
        test_case_file = attrs.get('test_case_file')
        if test_case_file:
            position = test_case_file.tell()
            try:
                read_test_case_archive(test_case_file)
            except ValueError as error:
                raise serializers.ValidationError({
                    'test_case_file': str(error),
                }) from error
            finally:
                test_case_file.seek(position)
        return attrs


class TeamProblemListSerializer(serializers.ModelSerializer):
    problem_id = serializers.IntegerField(source='problem.id', read_only=True)
    title = serializers.CharField(source='problem.title', read_only=True)
    difficulty = serializers.CharField(source='problem.difficulty', read_only=True)

    class Meta:
        from .models import TeamProblem
        model = TeamProblem
        fields = ['id', 'problem_id', 'title', 'difficulty', 'copied_from', 'created_at']
        read_only_fields = fields


class TeamProblemListCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=150)
    description = serializers.CharField(required=False, allow_blank=True, default='')


class TeamProblemListEntrySerializer(serializers.Serializer):
    team_problem_id = serializers.IntegerField(min_value=1)
    order = serializers.IntegerField(min_value=0, required=False, default=0)


class TeamAssignmentSerializer(serializers.ModelSerializer):
    problem_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        write_only=True,
        required=False,
    )

    class Meta:
        from .models import TeamAssignment
        model = TeamAssignment
        fields = [
            'id', 'title', 'description', 'starts_at', 'due_at',
            'problem_ids', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']

    def validate(self, attrs):
        starts_at = attrs.get('starts_at')
        due_at = attrs.get('due_at')
        if starts_at and due_at and due_at <= starts_at:
            raise serializers.ValidationError('due_at 必须晚于 starts_at。')
        return attrs


class TeamContestCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    start_time = serializers.DateTimeField()
    end_time = serializers.DateTimeField()
    contest_format = serializers.ChoiceField(
        choices=['OI', 'ICPC', 'IOI', 'LEDOU'],
        default='ICPC',
    )
    access_type = serializers.ChoiceField(
        choices=['public', 'team_invite'],
        default='team_invite',
    )
    require_registration = serializers.BooleanField(default=True)

    def validate(self, attrs):
        if attrs['end_time'] <= attrs['start_time']:
            raise serializers.ValidationError('end_time 必须晚于 start_time。')
        return attrs


class AddTeamMemberSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=150,
        allow_blank=False,
        trim_whitespace=True,
    )
