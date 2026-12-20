# Desktop file API

All routes require an authenticated user. Files and folders are isolated by
owner; IDs belonging to another user are treated as not found.

## List and create

`GET /api/system/desktop/files`

Lists root-level files and folders. To list a folder's immediate children,
pass its ID as `parent`:

```http
GET /api/system/desktop/files?parent=42
```

The response is `{"ok":true,"files":[...]}`. Invalid or inaccessible parents
return `404`; a malformed parent ID returns `400`.

`POST /api/system/desktop/files`

Create a file or folder:

```json
{
  "name": "Documents",
  "kind": "folder",
  "parent": null
}
```

`kind` is `file` or `folder` (default `file`); `parent` is an owned folder ID
or `null` for a root entry. Files may also have `content`, `x`, and `y`.
Response: `{"ok":true,"file":{...}}`. Sibling name collisions are resolved by
adding a numeric suffix.

## Read, update, move, and delete

`GET`, `PATCH`, `PUT`, or `DELETE /api/system/desktop/files/<file_id>`

GET returns `{"ok":true,"file":{...}}`. PATCH/PUT support `name`, `content`,
`x`, `y`, and `parent`. Set `parent` to an owned folder ID to move an item, or
`null` to move it to the root. Moving a folder into itself or any descendant
is rejected with `400`. A parent that is not an owned folder returns `404`.
Updating a file's text uses `{"content":"..."}`.

DELETE removes the selected file/folder; deleting a folder also deletes its
children. Operations on another user's ID return `404`.

## Deployment

`DesktopFile` is in the unmigrated `system` app. Follow the project schema
synchronization procedure when deploying:

```bash
python manage.py migrate --run-syncdb
```
