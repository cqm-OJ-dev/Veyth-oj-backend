# Team API

All routes use the `/teams/` prefix and require an authenticated user:

```http
Authorization: Bearer <access_token>
```

The default page size is 20. A team is visible in the team directory if it is
public or the current user is a member. Team creation also creates a private
message group with the same name. Every team membership addition or removal,
including bulk membership changes, automatically adds or removes the matching
message-group membership.

## Teams and members

| Method | Path | Access |
|---|---|---|
| `GET` | `/teams/` | Authenticated; public teams and the user's teams |
| `POST` | `/teams/` | Authenticated |
| `GET` | `/teams/<team_id>/` | Authenticated; public team or member |
| `PATCH` | `/teams/<team_id>/` | Owner |
| `DELETE` | `/teams/<team_id>/` | Owner |
| `POST` | `/teams/<team_id>/join/` | Authenticated; public team |
| `POST` | `/teams/<team_id>/leave/` | Team member; owner cannot leave |
| `GET` | `/teams/<team_id>/members/` | Team member |
| `POST` | `/teams/<team_id>/members/add/` | Owner or member with `manage_members` |
| `POST` | `/teams/<team_id>/members/batch/` | Owner or member with `manage_members` |
| `DELETE` | `/teams/<team_id>/members/<user_id>/` | Owner or member with `manage_members` |
| `PATCH` | `/teams/<team_id>/members/<user_id>/permissions/` | Owner only |

Create a team with `name` (required), `description` (optional), `is_public`
(default `true`), and `join_policy` (`open`, `approval`, or `closed`; default
`open`). The team name is case-insensitively unique. The response includes
`id`, `name`, `description`, `is_public`, `join_policy`, `owner`,
`member_count`, `is_member`, `created_at`, and `updated_at`.

The owner is automatically a member. Team owners bypass member permission
flags. Members can be granted these Boolean flags by `PATCH`ing one or more
fields: `manage_members`, `manage_problems`, `manage_problem_sets`,
`manage_assignments`, and `manage_contests`. The same flags are returned in
member objects. Batch add accepts `{"usernames":["alice","bob"]}` (1–250
active accounts); it is all-or-nothing if any username is invalid. Single add
accepts `{"username":"alice"}`.

For `join_policy: open`, joining a public team immediately returns
`201 {"team_id":12,"joined":true}`. `approval` creates a pending request and
returns `202 {"team_id":12,"status":"pending"}`. `closed` rejects direct join.
Non-public teams cannot be joined through that route. Owners or members with
`manage_members` can review pending requests:

| Method | Path | Access |
|---|---|---|
| `GET` | `/teams/<team_id>/join-requests/` | Owner or `manage_members` |
| `POST` | `/teams/<team_id>/join-requests/<request_id>/review/` | Owner or `manage_members` |

Review request body: `{"decision":"approved"}` or `{"decision":"rejected"}`.
Approval creates team and message-group memberships. Rejected users may
reapply.

Invitations can also be used to join a team, including a non-public team:

| Method | Path | Access |
|---|---|---|
| `POST` | `/teams/<team_id>/invitations/` | Owner or `manage_members` |
| `DELETE` | `/teams/<team_id>/invitations/<invitation_id>/` | Owner or `manage_members` |
| `POST` | `/teams/invites/<code>/join/` | Authenticated |

Create invitation body: `{"max_uses":1,"expires_at":null}`. `max_uses` is
1–100; `expires_at` is optional and must be in the future. The create response
includes `id`, `code`, `max_uses`, and `expires_at`. Deletion revokes the
invitation; successful use returns `201 {"team_id":12,"joined":true}`.

## Team problems and problem lists

| Method | Path | Access |
|---|---|---|
| `GET` | `/teams/<team_id>/problems/` | Team member |
| `POST` | `/teams/<team_id>/problems/add/` | Owner or `manage_problems` |
| `GET` | `/teams/<team_id>/problem-lists/` | Team member |
| `POST` | `/teams/<team_id>/problem-lists/` | Owner or `manage_problem_sets` |
| `GET`, `PATCH`, `DELETE` | `/teams/<team_id>/problem-lists/<list_id>/` | Member for GET; owner or `manage_problem_sets` for changes |
| `POST` | `/teams/<team_id>/problem-lists/<list_id>/entries/` | Owner or `manage_problem_sets` |
| `DELETE` | `/teams/<team_id>/problem-lists/<list_id>/entries/<entry_id>/` | Owner or `manage_problem_sets` |

Add an existing problem by referencing its ID. This request is JSON:

```json
{"problem_id": 123}
```

Or create a team-owned problem with `multipart/form-data`. The `test_case_file`
field must be a ZIP archive:

```http
POST /teams/<team_id>/problems/add/
Content-Type: multipart/form-data
```

Multipart fields: `title`, `description`, `test_case_file` (required), and
optional `difficulty`, `time_limit_ms`, `memory_limit_mb`. The ZIP must contain
numbered `.in`/`.out` pairs, and may include `manifest.json` or subtask
directories with `config.yml`; the same format, score/limit options, and
archive restrictions documented in `problems/api.md` apply. Invalid archives
return `400` and do not create a problem. The response contains the team
problem ID, source problem ID, title, difficulty, and creation time.

Problem-list creation accepts `title` and optional `description`. Entry
creation accepts `{"team_problem_id":1,"order":0}`. List details return the
ordered `problems` array with team problem ID, problem ID, title, and order.

## Assignments

| Method | Path | Access |
|---|---|---|
| `GET` | `/teams/<team_id>/assignments/` | Team member |
| `POST` | `/teams/<team_id>/assignments/` | Owner or `manage_assignments` |
| `POST` | `/teams/<team_id>/assignments/<assignment_id>/submit/` | Team member |
| `GET` | `/teams/<team_id>/assignments/<assignment_id>/export.csv` | Owner or `manage_assignments` |

Create an assignment with `title`, optional `description`, optional
`starts_at`/`due_at`, and optional `problem_ids` (team problem IDs). A due
time, if supplied with a start time, must be later than the start time.
Submissions use the same `problem_id`, `language`, and `code` fields as
contest submissions, and the problem must be included in that assignment.
The CSV export contains username, problem, status, score, and submission time.

## Team contests

| Method | Path | Access |
|---|---|---|
| `GET` | `/teams/<team_id>/contests/` | Team member |
| `POST` | `/teams/<team_id>/contests/` | Owner or `manage_contests` |

Create body fields: `title`, optional `description`, `start_time`, `end_time`,
`contest_format` (`OI`, `ICPC`, `IOI`, `LEDOU`; default `ICPC`),
`access_type` (`public` or `team_invite`; default `team_invite`), and
`require_registration` (default `true`). End time must be later than start
time. Team contest problem management, registration, submissions, standings,
invitation codes, and score export use the `/contest/` endpoints described in
`contest/api.md`.

## Deployment

This repository ignores migration files for these apps. Synchronize their
database tables during deployment with:

```bash
python manage.py migrate --run-syncdb
```
