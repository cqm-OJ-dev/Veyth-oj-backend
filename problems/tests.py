from io import BytesIO
import tempfile
import zipfile
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .admin import ProblemTestCaseSetForm
from .models import Problem, ProblemTestCaseSet
from .testcase_files import read_test_case_archive


def make_archive(entries, name='testcases.zip'):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for path, content in entries:
            archive.writestr(path, content)
    return SimpleUploadedFile(
        name,
        buffer.getvalue(),
        content_type='application/zip',
    )


class ProblemTestCaseSetTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.problem = Problem.objects.create(
            title='Sum',
            description='Add two numbers',
        )

    def test_admin_can_upload_test_case_files_with_optional_manifest(self):
        form = ProblemTestCaseSetForm(data={
            'problem': self.problem.pk,
        }, files={
            'test_case_file': make_archive([
                ('1.in', '2 3'),
                ('1.out', '5'),
                ('2.in', '4 5'),
                ('2.out', '9'),
                ('manifest.json', '[{"score":5},{"time_limit_ms":250}]'),
            ]),
        })

        self.assertTrue(form.is_valid(), form.errors)
        test_case_set = form.save()
        self.assertEqual(test_case_set.problem, self.problem)
        self.assertTrue(test_case_set.test_case_file.name.startswith('problem_testcases/'))
        self.assertTrue(admin.site.is_registered(ProblemTestCaseSet))

    def test_admin_rejects_invalid_or_unpaired_test_case_files(self):
        invalid_zip = ProblemTestCaseSetForm(data={
            'problem': self.problem.pk,
        }, files={
            'test_case_file': SimpleUploadedFile(
                'broken.zip',
                b'not a zip file',
                content_type='application/zip',
            ),
        })
        unpaired_files = ProblemTestCaseSetForm(data={
            'problem': self.problem.pk,
        }, files={
            'test_case_file': make_archive([('1.in', '2 3')]),
        })

        self.assertFalse(invalid_zip.is_valid())
        self.assertIn('test_case_file', invalid_zip.errors)
        self.assertFalse(unpaired_files.is_valid())
        self.assertIn('test_case_file', unpaired_files.errors)

    def test_subtask_directories_parse_config_and_numbered_cases(self):
        archive = make_archive([
            ('basics/config.yml', 'name: Basics\nscore: 40\ntype: all'),
            ('basics/1.in', '1'),
            ('basics/1.out', '1'),
            ('basics/2.in', '2'),
            ('basics/2.out', '2'),
        ])

        test_cases = read_test_case_archive(archive)

        self.assertEqual(len(test_cases), 2)
        self.assertEqual(test_cases[0]['subtask_name'], 'Basics')
        self.assertEqual(test_cases[0]['subtask_score'], 40)
        self.assertEqual(test_cases[0]['subtask_type'], 'all')
        self.assertEqual(test_cases[0]['subtask_case_count'], 2)
        self.assertEqual(test_cases[1]['subtask_case_index'], 2)

    def test_subtask_directory_requires_valid_config_and_rejects_deep_paths(self):
        missing_config = make_archive([
            ('group/1.in', '1'),
            ('group/1.out', '1'),
        ])
        deep_path = make_archive([
            ('group/config.yml', 'score: 10'),
            ('group/nested/1.in', '1'),
            ('group/nested/1.out', '1'),
        ])

        with self.assertRaisesRegex(ValueError, '缺少 config.yml'):
            read_test_case_archive(missing_config)
        with self.assertRaisesRegex(ValueError, '一层目录'):
            read_test_case_archive(deep_path)

    def test_each_problem_can_have_only_one_test_case_set(self):
        test_case_set = ProblemTestCaseSet.objects.create(
            problem=self.problem,
            test_case_file=make_archive([
                ('1.in', '2 3'),
                ('1.out', '5'),
            ]),
        )
        stored_file = test_case_set.test_case_file
        self.assertTrue(stored_file.storage.exists(stored_file.name))

        with self.assertRaises(IntegrityError), transaction.atomic():
            ProblemTestCaseSet.objects.create(
                problem=self.problem,
                test_case_file=make_archive([
                    ('1.in', '2 3'),
                    ('1.out', '5'),
                ]),
            )

        self.problem.delete()
        self.assertFalse(stored_file.storage.exists(stored_file.name))

    def test_test_case_archive_download_is_available_only_to_admin_users(self):
        test_case_set = ProblemTestCaseSet.objects.create(
            problem=self.problem,
            test_case_file=make_archive([
                ('1.in', '2 3'),
                ('1.out', '5'),
            ]),
        )
        url = reverse(
            'admin:problems_problemtestcaseset_download',
            args=[test_case_set.pk],
        )
        client = Client()

        anonymous_response = client.get(url)
        self.assertEqual(anonymous_response.status_code, 302)

        staff_user = get_user_model().objects.create_user(
            username='archive-staff',
            email='staff@example.com',
            password='Strong-pass-123!',
            is_staff=True,
        )
        client.force_login(staff_user)
        forbidden_response = client.get(url)
        self.assertEqual(forbidden_response.status_code, 403)

        admin_user = get_user_model().objects.create_superuser(
            username='archive-admin',
            email='admin@example.com',
            password='Strong-pass-123!',
        )
        client.force_login(admin_user)
        changelist = client.get(
            reverse('admin:problems_problemtestcaseset_changelist'),
        )
        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, url)
        response = client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn('zip', response['Content-Type'])
        self.assertIn('attachment;', response['Content-Disposition'])
        archive_content = b''.join(response.streaming_content)
        response.close()
        with zipfile.ZipFile(BytesIO(archive_content)) as archive:
            self.assertEqual(archive.read('1.in'), b'2 3')
            self.assertEqual(archive.read('1.out'), b'5')
