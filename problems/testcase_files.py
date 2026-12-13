import json
import re
import stat
import zipfile
from pathlib import PurePosixPath

import yaml


MAX_ARCHIVE_SIZE = 50 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_SIZE = 100 * 1024 * 1024
MAX_CASE_FILE_SIZE = 10 * 1024 * 1024
MAX_TEST_CASES = 2000
CASE_FILE_PATTERN = re.compile(r'^([1-9][0-9]*)\.(in|out)$')
SUBTASK_TYPES = {'all', 'sum'}
SUBTASK_CONFIG_FIELDS = {
    'name',
    'score',
    'type',
    'time_limit_ms',
    'memory_limit_mb',
}


def _nonnegative_integer(value, field, context):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f'{context} 的 {field} 必须是非负整数。')
    return value


def _read_subtask_config(archive, info, folder_name):
    try:
        config = yaml.safe_load(archive.read(info).decode('utf-8'))
    except (UnicodeDecodeError, yaml.YAMLError, RuntimeError) as error:
        raise ValueError(
            f'{folder_name}/config.yml 必须是有效的 UTF-8 YAML。'
        ) from error
    if not isinstance(config, dict):
        raise ValueError(f'{folder_name}/config.yml 顶层必须是对象。')
    unknown_fields = set(config) - SUBTASK_CONFIG_FIELDS
    if unknown_fields:
        raise ValueError(
            f'{folder_name}/config.yml 包含不支持的字段：'
            f'{", ".join(sorted(unknown_fields))}。'
        )
    name = config.get('name', folder_name)
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f'{folder_name}/config.yml 的 name 必须是非空字符串。')
    score = _nonnegative_integer(config.get('score', 0), 'score', folder_name)
    subtask_type = config.get('type', 'all')
    if not isinstance(subtask_type, str) or subtask_type not in SUBTASK_TYPES:
        raise ValueError(
            f'{folder_name}/config.yml 的 type 只能是 all 或 sum。'
        )
    time_limit_ms = _nonnegative_integer(
        config.get('time_limit_ms', 0),
        'time_limit_ms',
        folder_name,
    )
    memory_limit_mb = _nonnegative_integer(
        config.get('memory_limit_mb', 0),
        'memory_limit_mb',
        folder_name,
    )
    if memory_limit_mb and not 17 <= memory_limit_mb < 2048:
        raise ValueError(
            f'{folder_name}/config.yml 的 memory_limit_mb 必须为 0 或 17 至 2047。'
        )
    return {
        'name': name.strip(),
        'score': score,
        'type': subtask_type,
        'time_limit_ms': time_limit_ms,
        'memory_limit_mb': memory_limit_mb,
    }


def read_test_case_archive(file_obj):
    archive_size = getattr(file_obj, 'size', None)
    if archive_size is not None and archive_size > MAX_ARCHIVE_SIZE:
        raise ValueError('测试点 ZIP 文件不能大于 50 MiB。')

    try:
        with zipfile.ZipFile(file_obj) as archive:
            groups = {'': {'cases': {}, 'config_info': None}}
            manifest_info = None
            total_size = 0
            seen_paths = set()

            for info in archive.infolist():
                filename = info.filename
                if '\\' in filename:
                    raise ValueError('ZIP 路径必须使用正斜杠分隔。')
                path = PurePosixPath(filename)
                if path.is_absolute() or '..' in path.parts or not path.parts:
                    raise ValueError('ZIP 中包含非法文件路径。')
                if filename in seen_paths:
                    raise ValueError(f'ZIP 中包含重复文件：{filename}。')
                seen_paths.add(filename)
                if info.flag_bits & 0x1:
                    raise ValueError('ZIP 中不能包含加密文件。')
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError('ZIP 中不能包含符号链接。')
                if info.file_size > MAX_CASE_FILE_SIZE:
                    raise ValueError('单个测试点文件不能大于 10 MiB。')

                total_size += info.file_size
                if total_size > MAX_TOTAL_UNCOMPRESSED_SIZE:
                    raise ValueError('ZIP 解压后的总大小不能大于 100 MiB。')
                if info.is_dir():
                    if len(path.parts) != 1:
                        raise ValueError('测试点子目录只能位于 ZIP 根目录。')
                    continue
                if len(path.parts) > 2:
                    raise ValueError('测试点子文件夹只允许一层目录。')
                folder = '' if len(path.parts) == 1 else path.parts[0]
                filename_only = path.name
                group = groups.setdefault(folder, {
                    'cases': {},
                    'config_info': None,
                })

                if folder == '' and filename_only == 'manifest.json':
                    if manifest_info is not None:
                        raise ValueError('ZIP 中不能包含重复的 manifest.json。')
                    manifest_info = info
                    continue
                if folder and filename_only == 'config.yml':
                    if group['config_info'] is not None:
                        raise ValueError(f'{folder} 中不能包含重复的 config.yml。')
                    group['config_info'] = info
                    continue

                match = CASE_FILE_PATTERN.fullmatch(filename_only)
                if not match:
                    raise ValueError(
                        '根目录测试文件必须按 1.in、1.out 命名；'
                        'subtask 子目录中必须包含 config.yml 及编号测试文件。'
                    )
                case_number = int(match.group(1))
                extension = match.group(2)
                case = group['cases'].setdefault(case_number, {})
                if extension in case:
                    raise ValueError(
                        f'{folder or "根目录"} 测试点 {case_number} '
                        f'包含重复的 .{extension} 文件。'
                    )
                case[extension] = info

            if not any(group['cases'] for group in groups.values()):
                raise ValueError('ZIP 中没有测试点文件。')

            for folder, group in groups.items():
                cases = group['cases']
                if not cases:
                    if folder:
                        raise ValueError(f'{folder} 子目录没有测试点。')
                    continue
                if folder and group['config_info'] is None:
                    raise ValueError(f'{folder} 子目录缺少 config.yml。')
                if set(cases) != set(range(1, len(cases) + 1)):
                    raise ValueError(
                        f'{folder or "根目录"} 测试点编号必须从 1 开始连续排列。'
                    )
                if any(set(files) != {'in', 'out'} for files in cases.values()):
                    raise ValueError(
                        f'{folder or "根目录"} 每个测试点都必须同时包含同编号的 .in 和 .out 文件。'
                    )

            total_cases = sum(len(group['cases']) for group in groups.values())
            if total_cases > MAX_TEST_CASES:
                raise ValueError(f'一个题目最多支持 {MAX_TEST_CASES} 个测试点。')

            configs = {}
            for folder, group in groups.items():
                if folder and group['config_info'] is not None:
                    configs[folder] = _read_subtask_config(
                        archive,
                        group['config_info'],
                        folder,
                    )

            root_cases = groups['']['cases']
            manifest = []
            if manifest_info is not None:
                try:
                    manifest = json.loads(archive.read(manifest_info).decode('utf-8'))
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    raise ValueError('manifest.json 必须是有效的 UTF-8 JSON。') from error
                if not isinstance(manifest, list) or len(manifest) != len(root_cases):
                    raise ValueError(
                        'manifest.json 必须是与根目录测试点数量相同长度的 JSON 数组。'
                    )

            test_cases = []
            for folder in sorted(groups):
                group = groups[folder]
                config = configs.get(folder)
                for case_number in range(1, len(group['cases']) + 1):
                    files = group['cases'][case_number]
                    try:
                        input_data = archive.read(files['in']).decode('utf-8')
                        expected_output = archive.read(files['out']).decode('utf-8')
                    except (UnicodeDecodeError, zipfile.BadZipFile, RuntimeError) as error:
                        raise ValueError(
                            f'{folder or "根目录"} 测试点 {case_number} '
                            '文件必须是有效的 UTF-8 文本。'
                        ) from error

                    metadata = manifest[case_number - 1] if folder == '' and manifest else {}
                    if not isinstance(metadata, dict):
                        raise ValueError(
                            f'manifest.json 第 {case_number} 项必须是 JSON 对象。'
                        )
                    limits = config or {}
                    test_case = {
                        'input_data': input_data,
                        'expected_output': expected_output,
                        'time_limit_ms': limits.get('time_limit_ms', 0),
                        'memory_limit_mb': limits.get('memory_limit_mb', 0),
                        'score': 10,
                    }
                    for field in ('time_limit_ms', 'memory_limit_mb', 'score'):
                        value = metadata.get(field, test_case[field])
                        test_case[field] = _nonnegative_integer(
                            value,
                            field,
                            f'manifest.json 第 {case_number} 项',
                        )
                    if test_case['memory_limit_mb'] and not (
                        17 <= test_case['memory_limit_mb'] < 2048
                    ):
                        raise ValueError(
                            f'manifest.json 第 {case_number} 项 memory_limit_mb '
                            '必须为 0 或 17 至 2047。'
                        )
                    if config:
                        test_case.update({
                            'subtask_id': folder,
                            'subtask_name': config['name'],
                            'subtask_score': config['score'],
                            'subtask_type': config['type'],
                            'subtask_case_count': len(group['cases']),
                            'subtask_case_index': case_number,
                        })
                    test_cases.append(test_case)

            return test_cases
    except zipfile.BadZipFile as error:
        raise ValueError('上传的测试点文件不是有效的 ZIP。') from error
