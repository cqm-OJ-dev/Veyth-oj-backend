# Problem test-case archive format

Problem test-case ZIP files are uploaded through the Django admin
`ProblemTestCaseSet` form or the team problem creation endpoint
`POST /teams/<team_id>/problems/add/`. A legacy flat archive remains supported:

```text
1.in
1.out
2.in
2.out
manifest.json  # optional
```

Every test point requires a matching `.in` and `.out` file. Numbering starts
at 1 and must be consecutive. `manifest.json`, when present, is a JSON array
with one object per root-level test point; supported optional fields are
`score`, `time_limit_ms`, and `memory_limit_mb`.

Subtasks are represented by one-level subdirectories. Each subtask directory
must contain a `config.yml` and its own consecutively numbered input/output
pairs:

```text
1.in
1.out
subtask-a/
  config.yml
  1.in
  1.out
  2.in
  2.out
subtask-b/
  config.yml
  1.in
  1.out
```

Supported YAML fields:

```yaml
name: Basic cases
score: 40
type: all
time_limit_ms: 1000
memory_limit_mb: 256
```

`name` defaults to the directory name; `score` defaults to 0; `type` defaults
to `all` and must be `all` or `sum`. `all` awards the configured score only
when every case in that subtask is accepted. `sum` awards the configured score
proportionally to accepted cases, using integer floor rounding. Time and
memory limits default to the problem's limits; memory must be 17–2047 MiB.
Case-level `manifest.json` settings apply only to root-level cases; subtask
limits and scores come from `config.yml`.

ZIPs may not exceed 50 MiB, 100 MiB uncompressed, 10 MiB per file, or 2000
total test cases. Encrypted files, symlinks, paths outside the archive root,
and paths deeper than one subdirectory are rejected. YAML is parsed with
`safe_load`.

After changing models, synchronize database tables with:

```bash
python manage.py migrate --run-syncdb
```
