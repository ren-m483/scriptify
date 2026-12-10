# scriptify

[![test](https://github.com/ren-m483/scriptify/actions/workflows/test.yml/badge.svg)](https://github.com/ren-m483/scriptify/actions/workflows/test.yml)

[日本語](README.md) ｜ English

**A set of skills that finds the routine work your AI agent repeats every time, and replaces it with scripts.**
When an agent reads a long instruction file and runs the same commands one by one, you pay for it in tokens on every run, and the results still vary. scriptify moves the fixed steps into scripts and leaves only judgement and writing to the AI.

Works with the Claude apps (chat and Cowork), Claude Code and Codex. The skills and the generated scripts write their messages in Japanese.

---

## When it helps

- You have skills you use often, and the agent re-reads the same steps every time
- You want routine tasks ("look up the date, fill a template, draft an email") to run the same way every time
- You want to turn a workflow into scripts, starting from a proper design document

## What it does

| Stage | Example request | Result |
|---|---|---|
| 1. Audit | "Audit my skills and find what can become scripts" | A ranked list of candidates |
| 2. Design | "Write the detailed design for skill X" | A detailed design document |
| 3. Plan | "Write the implementation plan from this design" | An implementation plan |
| 4. Build | "Implement it as planned" | Working scripts and a much shorter skill |

You decide at the end of each stage whether to go on. Everything produced so far is kept if you stop.

You can also ask for:

| Example request | What happens |
|---|---|
| "Make my own version of this third-party skill" | Checks the license, copies it under a new name with attribution, and can later tell you when the original changes |
| "Find requests I keep making" | Counts similar requests in your conversation history (only after you agree) and suggests new skills |
| "Compare with the last audit" | Shows skills added or removed and new candidates; can run monthly as a scheduled task |

### Measured effect (example)

Two superpowers skills (creating and finishing a git worktree branch) were turned into scripts with this process. The text loaded each time the skill is used went from **3,549 to 371 tokens** (about 90% less). The audit report, design, plan and scripts are in [examples/git-workspace/](examples/).

---

## Install

### Claude apps (chat and Cowork)

**Option A: add from GitHub (receives updates)**

1. Open **Customize** → **Plugins** in the left menu
2. Choose **Add marketplace** and enter `ren-m483/scriptify`
3. Install **scriptify** from the list

**Option B: add from a file**

1. Download `scriptify.plugin` from [Releases](https://github.com/ren-m483/scriptify/releases)
2. In **Customize** → **Plugins**, choose upload and select the file

> The skills run code. Turn on "Code execution and file creation" in **Settings → Capabilities** (on Team and Enterprise plans an admin may need to allow it).

### Claude Code

```
/plugin marketplace add ren-m483/scriptify
/plugin install scriptify@scriptify
```

### Codex

```
codex plugin marketplace add ren-m483/scriptify
codex plugin add scriptify
```

---

## Usage

### Start with an audit

> Audit my skills and find what can become scripts

The agent runs a scanner over your installed skills (it does not read every SKILL.md itself) and proposes the candidates with the largest effect.

| Column | Meaning |
|---|---|
| Owner / Editable | Whether you wrote the skill. Third-party skills are copied into your own version first |
| Type | Procedure (good for scripts), discipline (leave to the AI), reference, or mixed |
| On use | Tokens loaded each time the skill is used |
| Max saving per use | Upper bound of tokens a script could save per use |
| Uses | Recent uses (counted only when you ask) |
| Candidate | High / Medium / Low |

Ask for "all skills" for a full review or "top 5 only" for a quick one (in Claude Code: `/scriptify:auditing-skills-for-scripts quick`).

### Design, plan and build

Pick one candidate and say "go ahead with X". The agent writes the design, then the plan, then the scripts, and you review each. Documents are saved to `docs/scriptify/` in your working folder.

### How the generated scripts are organized

```
L4 Scheduler    scheduler/          run at fixed times (register / unregister)
L3 Run all      run_all.py          runs the steps below in order
L2 Check/notify 03_check_….py       checks the result and notifies you
L1 Parts        01_….py / 02_….ps1  one job per file
L0 Config       config/             recipients, templates, times — the only place you normally edit
```

```bash
python3 run_all.py --dry-run    # trial run, touches nothing outside
python3 run_all.py              # run (no sending or deleting)
python3 run_all.py --execute    # also send or delete
python3 run_all.py --from 2     # resume from step 2
```

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | Success | Continue as shown |
| 1 | Needs your review | Check what was shown, fix `config/`, run again |
| 2 | Error | See today's log in `logs/` |

---

## Safety promises

- **Sending and deleting happen only with `--execute`.** By default the scripts stop at a draft and tell you what they did not do
- **Running twice on the same day does not repeat the work** (use `--rerun` to redo)
- **Your existing skills are not overwritten.** The original is kept as `SKILL.old.md`; third-party skills are copied under a new name
- **No passwords or API keys in files.** Use the OS credential store or environment variables
- **Conversation history is read only with your consent**, only your own requests are read, and results stay in local files

## Requirements

- Python 3.9 or later (the scripts use only the standard library)
- Scripts that drive apps such as Outlook run on Windows or macOS (classic Outlook on Windows)

## FAQ

**Can every skill become a script?**
No. Skills whose value is writing or case-by-case judgement stay with the AI. Only steps that give the same result every time are scripted.

**How do I mark skills as mine?**
Put your author name in `~/.config/scriptify/config.json`, e.g. `{"my_names": ["your-name"]}`. Plugins with that author are shown as yours.

**How is the behavior tested?**
Unit tests run on Windows, macOS and Linux. Behavior tests that run Claude Code with and without scriptify are in [tests/skill-evals/](tests/skill-evals/) (they need a signed-in Claude Code).

---

Contributing: see [CONTRIBUTING.md](CONTRIBUTING.md) (in Japanese). Changes: [CHANGELOG.md](CHANGELOG.md).

License: MIT / Author: ren-webstep
