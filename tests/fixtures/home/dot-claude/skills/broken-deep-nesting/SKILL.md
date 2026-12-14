---
name: broken-deep-nesting
description: Synthetic fixture with frontmatter nested 12 levels deep.
metadata:
  level1:
    level2:
      level3:
        level4:
          level5:
            level6:
              level7:
                level8:
                  level9:
                    level10:
                      leaf: value
---

The nesting depth (12 mappings, counting the top level) exceeds the limit of 10.
