# Scriptfy commands (v0.1)

Read this when you are about to run `scriptfy`. `<ROOTS>` stands for the folder options the user
typed, copied as they are: `--personal-root DIR`, `--project-root DIR`, `--add-dir DIR`,
`--plugin-root DIR`, `--state-dir DIR`. `--state-dir` is accepted only by `classify` and
`analyze`: leave it out of `inventory` and `status`. `<SKILL_ID>` is the ID the user gave, such as
`personal:0123456789ab/my-skill`. `<WORD>` is the frequency the user stated.

## Commands you may run

```
scriptfy inventory <ROOTS> --format table
scriptfy status <ROOTS> --format table
scriptfy classify <ROOTS> --format table
scriptfy analyze <SKILL_ID> <ROOTS> --format json
```

## Handing an analysis back

Save the analysis document with the Write tool to the path in `analysis.write_to` of the answer of
`scriptfy analyze`, and nowhere else. Then name that path as `<ANALYSIS_FILE>`:

```
scriptfy classify <ROOTS> --skill-id <SKILL_ID> --analysis <ANALYSIS_FILE> --format table
```

If, and only if, the user stated how often they use the skill, add the option
`--frequency <SKILL_ID>=<WORD>`, where the word is `daily`, `weekly`, `monthly`, `quarterly`,
`yearly` or `rarely`:

```
scriptfy classify <ROOTS> --skill-id <SKILL_ID> --analysis <ANALYSIS_FILE> --frequency <SKILL_ID>=<WORD> --format table
```

## What the exit code means

| Code | Meaning | What you do |
|---|---|---|
| `0` | Done | Show the output |
| `2` | The input is wrong (an option, an ID, a folder, or the analysis document) | Show the message. Fix an analysis document once at most; never change an ID or a folder |
| `3` | The gate refused, or the analysis was not accepted | Show the reason. Stop. Never try another route |
| `5` | A ledger could not be used | Show the message and stop |
| `8` | The output is too large, or the command is not available in this version | For `inventory`, run `status`. Otherwise name fewer folders or one skill |

## What you never do

Never run `scriptfy approve`, `scriptfy declare` or `scriptfy authorize`. Never add an option the
user did not type, except `--format`. Never run a skill's own scripts. Never save the analysis anywhere
but `analysis.write_to`, and never inside a skills folder.
