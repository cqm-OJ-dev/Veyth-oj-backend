# Contest API

All routes use `/contest/`. Contest lists and details are public for public
contests. Team invitation contests are visible to team members and registered
participants. Authenticated endpoints require:

```http
Authorization: Bearer <access_token>
```

## Contest management and visibility

| Method | Path | Access |
|---|---|---|
| `GET` | `/contest/` | Public contests; team members and registered users also see applicable team contests |
| `POST` | `/contest/` | Staff |
| `GET` | `/contest/<contest_id>/` | Visible contest |
| `PATCH`, `DELETE` | `/contest/<contest_id>/` | Staff, team owner, or member with `manage_contests` |
| `GET` | `/contest/<contest_id>/problems/` | Visible contest |
| `POST` | `/contest/<contest_id>/problems/manage/` | Staff, team owner, or `manage_contests` |
| `DELETE` | `/contest/<contest_id>/problems/<problem_id>/` | Staff, team owner, or `manage_contests` |

Regular contests can set their format on creation and update it later:

```json
{
  "title": "Weekly OI",
  "description": "Open programming contest",
  "start_time": "2026-12-20T10:00:00Z",
  "end_time": "2026-12-20T12:00:00Z",
  "contest_format": "OI",
  "access_type": "public",
  "is_public": true,
  "require_registration": true
}
```

`contest_format` accepts `OI`, `ICPC`, or `IOI` and defaults to
`ICPC`. It is writable in both `POST /contest/` and `PATCH
/contest/<contest_id>/`. The regular contest endpoint is staff-only and
supports public contests. Team invitation contests must be created with
`POST /teams/<team_id>/contests/`, which also accepts `contest_format`.
Available contest fields are `title`, `description`, `start_time`, `end_time`,
`contest_format`, `access_type` (`public` or `team_invite`), `is_public`, and
`require_registration`; `team_id` is returned read-only. End time must be
later than start time. Status is `Upcoming`, `Running`, or `Ended`.

Add a contest problem with `{"problem_id":123,"label":"A","order":1}`. Labels
must be unique within the contest. Contest problem responses include its ID,
label, order, problem ID, title, and difficulty.

## Registration and invitations

| Method | Path | Access |
|---|---|---|
| `POST`, `DELETE` | `/contest/<contest_id>/register/` | Authenticated; team invitation contests require team membership |
| `GET` | `/contest/my-registrations/` | Authenticated; only the current user's registrations |
| `POST` | `/contest/<contest_id>/invitations/` | Staff, team owner, or `manage_contests` |
| `POST` | `/contest/invitations/<code>/register/` | Authenticated |

Registration is unavailable after the contest ends. The personal registration
endpoint uses the standard page-number pagination response (`count`, `next`,
`previous`, `results`); each result has registration ID, contest ID/title,
contest status, start/end times, and registration time.

Create an invitation with optional `max_uses` (1–100, default 1) and
`expires_at` (optional future datetime). The response contains the invitation
ID, code, limit, and expiration. A successful invitation registration returns
`201 {"contest_id":12,"registered":true}`. Invitation use is counted only
when the account is newly registered.

## Submissions and standings

| Method | Path | Access |
|---|---|---|
| `POST` | `/contest/<contest_id>/submit/` | Authenticated participant |
| `GET` | `/contest/<contest_id>/submissions/` | Visible contest |
| `GET` | `/contest/<contest_id>/submissions/<submission_id>/` | Visible contest |
| `GET` | `/contest/<contest_id>/standing/` | Visible contest |
| `GET` | `/contest/<contest_id>/standing/export.csv` | Staff, team owner, or `manage_contests` |

Submission body:

```json
{"problem_id":123,"language":"cpp","code":"int main() {}"}
```

The contest must be running; if registration is required, the participant
must be registered, and the problem must belong to the contest. Evaluation
uses the judge service one test case per request and returns submission data
with per-case results.

Scoring and publication behavior:

- `ICPC`: rank by accepted problem count, then penalty. Each rejected, completed
  attempt before an accepted submission adds 20 minutes; solve time is minutes
  since contest start. The first accepted submission for each problem is
  reported in `first_bloods`, and its participant's problem cell has
  `first_blood: true`. Pending, judging, and internal-error submissions do not
  add penalty.
- `OI`: each user's latest submission score for a problem is used. Before
  `end_time`, the public standings return `scoreboard_visible: false` and an
  empty `standing`; contest submission list/detail endpoints also hide results.
  General submission list/detail endpoints also hide these submissions from
  other users while allowing the submitter to view their own results. Final
  scores and standings become visible at contest end.
- `IOI`: each user's highest submission score per problem is used and standings
  are visible during the contest.

ICPC standings include rank, user ID, username, solved count, penalty, and
per-problem solved flag, attempts, solve penalty, and first-blood flag. Score-based
standings include rank, user ID, username, total score, solved count, and
per-problem score/status. Scoreboard responses include `scoreboard_visible`.
CSV export includes rank, user, solved count, score, and penalty where
applicable; an OI export requested before the contest ends contains no rows.

## Deployment

Contest tables are synchronized with the repository's deployment command:

```bash
python manage.py migrate --run-syncdb
```

Older contest rows using the removed `LEDOU` value are interpreted as `IOI`
for existing records and API responses. To normalize stored values once during
deployment, run:

```bash
python manage.py shell -c "from contest.models import Contest; Contest.objects.filter(contest_format='LEDOU').update(contest_format='IOI')"
```
