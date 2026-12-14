---
name: broken-yaml-syntax
description: "This quote is never closed
tags: [one, two
---

Synthetic fixture: the frontmatter is not valid YAML. Claude Code still loads
such a skill, without any fields.
