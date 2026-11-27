import json
import re
import stat
import zipfile


MAX_ARCHIVE_SIZE = 50 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_SIZE = 100 * 1024 * 1024
MAX_CASE_FILE_SIZE = 10 * 1024 * 1024
MAX_TEST_CASES = 2000
CASE_FILE_PATTERN = re.compile(r'^([1-9][0-9]*)\.(in|out)$')


def read_test_case_archive(file_obj):
    archive_size = getattr(file_obj, 'size', None)
    if archive_size is not None and archive_size > MAX_ARCHIVE_SIZE:
        raise ValueError('测试点 ZIP 文件不能大于 50 MiB。')

    try:
        with zipfile.ZipFile(file_obj) as archive:
            case_files = {}
            manifest_info = None
            total_size = 0
            for info in archive.infolist():
                if info.is_dir():
                    raise ValueError('ZIP 中不能包含目录，请直接放入测试点文件。')
                if info.flag_bits & 0x1:
                    raise ValueError('ZIP 中不能包含加密文件。')
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError('ZIP 中不能包含符号链接。')
                if info.file_size > MAX_CASE_FILE_SIZE:
                    raise ValueError('单个测试点文件不能大于 10 MiB。')

                total_size += info.file_size
                if total_size > MAX_TOTAL_UNCOMPRESSED_SIZE:
                    raise ValueError('ZIP 解压后的总大小不能大于 100 MiB。')

                if info.filename == 'manifest.json':
                    if manifest_info is not None:
                        raise ValueError('ZIP 中不能包含重复的 manifest.json。')
                    manifest_info = info
                    continue

                match = CASE_FILE_PATTERN.fullmatch(info.filename)
                if not match:
                    raise ValueError(
                        '测试文件必须按 1.in、1.out、2.in、2.out 命名；'
                        '可选的配置文件名为 manifest.json。'
                    )

                case_number = int(match.group(1))
                extension = match.group(2)
                case = case_files.setdefault(case_number, {})
                if extension in case:
                    raise ValueError(f'测试点 {case_number} 包含重复的 .{extension} 文件。')
                case[extension] = info

            if not case_files:
                raise ValueError('ZIP 中没有测试点文件。')
            if len(case_files) > MAX_TEST_CASES:
                raise ValueError(f'一个题目最多支持 {MAX_TEST_CASES} 个测试点。')
            if set(case_files) != set(range(1, len(case_files) + 1)):
                raise ValueError('测试点编号必须从 1 开始连续排列。')
            if any(set(files) != {'in', 'out'} for files in case_files.values()):
                raise ValueError('每个测试点都必须同时包含同编号的 .in 和 .out 文件。')

            manifest = []
            if manifest_info is not None:
                if manifest_info.file_size > MAX_CASE_FILE_SIZE:
                    raise ValueError('manifest.json 不能大于 10 MiB。')
                try:
                    manifest = json.loads(archive.read(manifest_info).decode('utf-8'))
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    raise ValueError('manifest.json 必须是有效的 UTF-8 JSON。') from error
                if not isinstance(manifest, list) or len(manifest) != len(case_files):
                    raise ValueError('manifest.json 必须是与测试点数量相同长度的 JSON 数组。')

            cases = []
            for case_number in range(1, len(case_files) + 1):
                try:
                    input_data = archive.read(case_files[case_number]['in']).decode('utf-8')
                    expected_output = archive.read(case_files[case_number]['out']).decode('utf-8')
                except (UnicodeDecodeError, zipfile.BadZipFile, RuntimeError) as error:
                    raise ValueError(f'测试点 {case_number} 文件必须是有效的 UTF-8 文本。') from error

                metadata = manifest[case_number - 1] if manifest else {}
                if not isinstance(metadata, dict):
                    raise ValueError(f'manifest.json 第 {case_number} 项必须是 JSON 对象。')

                test_case = {
                    'input_data': input_data,
                    'expected_output': expected_output,
                    'time_limit_ms': 0,
                    'memory_limit_mb': 0,
                    'score': 10,
                }
                for field in ('time_limit_ms', 'memory_limit_mb', 'score'):
                    value = metadata.get(field, test_case[field])
                    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                        raise ValueError(
                            f'manifest.json 第 {case_number} 项的 {field} 必须是非负整数。'
                        )
                    test_case[field] = value
                cases.append(test_case)

            return cases
    except zipfile.BadZipFile as error:
        raise ValueError('上传的测试点文件不是有效的 ZIP。') from error
