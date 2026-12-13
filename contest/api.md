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

Contest fields include `title`, `description`, `start_time`, `end_time`,
`contest_format` (`OI`, `ICPC`, `IOI`, `LEDOU`), `access_type` (`public`,
`team_invite`), `team_id`, `is_public`, and `require_registration`. Status is
`Upcoming`, `Running`, or `Ended`. A team contest is created through
`POST /teams/<team_id>/contests/`; staff can create a regular contest through
`POST /contest/`.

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

Scoring behavior:

- `ICPC`: rank by accepted problem count, then penalty. Each unsuccessful
  attempt before an accepted submission adds 20 minutes; solve time is minutes
  since contest start.
- `OI`: each user's latest submission score for a problem is used.
- `IOI` and `LEDOU`: each user's highest submission score per problem is used.
  `LEDOU` currently uses the same score aggregation as `IOI`.

The score-based standings include rank, user ID, username, total score, solved
count, and per-problem score/status. CSV export includes rank, user, solved
count, score, and penalty where applicable.

## Deployment

Contest tables are synchronized with the repository's deployment command:

```bash
python manage.py migrate --run-syncdb
```
