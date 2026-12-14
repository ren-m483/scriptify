# Hand calculation for file-inventory

Byte counts are of the exact bytes written (no line-ending conversion: see
.gitattributes). `\n` is 1 byte. Hidden entries are never counted.

- fi-01: Makefile `all:\n` 5, data/archive.tar.gz `not really gzip\n` 16,
  data/report.CSV `a,b\n1,2\n` 8, readme.txt `hello\n` 6. `.hidden-note` skipped.
  Total 5 + 16 + 8 + 6 = 35. Extensions: Makefile → "", archive.tar.gz → ".gz",
  report.CSV → ".csv", readme.txt → ".txt". Sorted by code point: `M` < `d` < `r`.
- fi-02: only `.gitkeep` → 0 files.
- fi-03: UPPER.TXT `abc` 3, a/b/c/d/深い.md `x\n` 2, `space name.txt` empty 0.
  `.cache/` skipped. Total 5. `U` (0x55) < `a` (0x61) < `s` (0x73).
- fi-04: not_found. fi-05: not_a_directory.
- fi-06: real.txt `data\n` 5; link.txt is a symlink → skipped.
- fi-07: Notes.MD `N\n` 2, logs/2026-12-01.log `ok\n` 3, logs/2026-12-02.log
  `ok\nok\n` 6, notes `n\n` 2. logs/.rotated/ skipped. Total 13.
  `N` (0x4E) < `l` (0x6C) < `n` (0x6E).
- fi-08: dotted.name.txt `12345` 5, no_ext_file `z` 1, sub/visible.json `{}\n` 3.
  sub/.hidden skipped. Total 9.
