---
name: file-inventory
description: List the files under a folder with sizes and counts by extension. Use when the user asks what is in a folder.
---

# File inventory

Synthetic fixture for Scriptfy tests (type A: every step is deterministic).

## Input

The path of a folder.

## Steps

1. If the path does not exist, stop with error `not_found`. If it is not a
   folder (or is a symbolic link), stop with error `not_a_directory`. Do not
   include the path itself in the output.
2. Walk the folder recursively. Skip every entry whose name starts with `.`
   (hidden files and hidden folders, with everything inside them). Do not list
   skipped hidden entries anywhere.
3. Do not follow symbolic links. List each one under `skipped` with reason
   `symlink`.
4. For each regular file, record its path relative to the folder (with `/`
   separators) and its size in bytes.
5. The extension of a file is the text from the last `.` in its name, in lower
   case, when that `.` is neither the first nor the last character of the name.
   Otherwise the extension is the empty string.

## Output

JSON. `files` and `skipped` are sorted by path in Unicode code point order.
`by_extension` keys are sorted the same way.

```json
{
  "status": "ok",
  "file_count": 1,
  "total_bytes": 6,
  "by_extension": {".txt": 1},
  "files": [{"path": "readme.txt", "bytes": 6}],
  "skipped": []
}
```

Errors: `{"status": "error", "error": {"code": "not_found"}}` or
`{"status": "error", "error": {"code": "not_a_directory"}}`.
