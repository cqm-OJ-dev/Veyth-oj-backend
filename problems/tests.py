from io import BytesIO
import tempfile
import zipfile
from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from .admin import ProblemTestCaseSetForm
from .models import Problem, ProblemTestCaseSet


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
