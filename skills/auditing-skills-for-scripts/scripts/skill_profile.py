"""skill_profile: 1つのスキル（SKILL.md）を読み、棚卸しに使う情報をまとめる。

scan_skills.py と outline_skill.py から使う。SKILL.md を読むだけで、中の処理は実行しない。

  持ち主        自作か、Anthropic か、他の作者か。書き換えられるかどうか
  種類          手順型（決まった手順を実行する）／心構え型（AIの進め方を縛る）／参照型（資料）／混合
  コマンド行数  シェルの例ではなく、実行するためのコマンドの行数（bash・PowerShell などのコードブロック）
  削減の上限    スクリプト化で減らせるトークンの上限の目安（式は references/judgement-criteria.md）
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

# ---------------------------------------------------------------- frontmatter

FRONTMATTER = re.compile(r"^---\n(.*?)\n---\n?", re.S)
TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")
BLOCK_SCALAR = re.compile(r"^[>|][+-]?$")


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_frontmatter(block: str) -> dict[str, str]:
    """frontmatter の最上位のキーを読む。複数行の値（> と |、字下げした続きの行）にも対応する簡易版。"""
    meta: dict[str, str] = {}
    lines = block.splitlines()
    i = 0
    while i < len(lines):
        match = TOP_LEVEL_KEY.match(lines[i])
        i += 1
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        continuation = []
        while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
            continuation.append(lines[i].strip())
            i += 1
        while continuation and not continuation[-1]:
            continuation.pop()
        if BLOCK_SCALAR.match(value):
            if value.startswith("|"):
                meta[key] = "\n".join(continuation)
            else:  # > は改行を空白にする（空行は段落の区切りとして残す）
                meta[key] = "\n".join(" ".join(part.split("\n")) for part in "\n".join(continuation).split("\n\n"))
        else:
            meta[key] = _unquote(" ".join([value] + [line for line in continuation if line]))
    return meta


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER.match(text)
    if not match:
        return {}, text
    return parse_frontmatter(match.group(1)), text[match.end():]


def est_tokens(text: str) -> int:
    """おおよそのトークン数（UTF-8のバイト数 ÷ 4）。日本語は1文字がおよそ1トークンになる。"""
    return -(-len(text.encode("utf-8")) // 4) if text else 0


# ---------------------------------------------------------------- 本文の分析

CODE_FENCE = re.compile(r"```([\w+-]*)[^\n]*\n(.*?)```", re.S)
COMMAND_LANGS = {"bash", "sh", "shell", "zsh", "console", "powershell", "ps1", "pwsh", "cmd", "bat", "batch"}
NUMBERED_STEP = re.compile(r"^\s*(\d+[.)]|Step\s*\d+|ステップ\s*\d+|手順\s*\d+)", re.M | re.I)
HEADING = re.compile(r"^#{1,4}\s+\S", re.M)
DISCIPLINE = re.compile(
    r"\bMUST\b|\bNEVER\b|\bIron Law\b|\bNo exceptions\b|rationali[sz]|\bRed Flags?\b|\bnon-negotiable\b|"
    r"必ず|絶対|禁止|例外なく|言い訳", re.I)

# 決まった処理を示す語（スクリプト化しやすい）と、AIの判断を示す語（スクリプト化しにくい）
DETERMINISTIC = [
    "run", "execute", "fetch", "download", "copy", "move", "rename", "convert", "parse",
    "extract", "format", "validate", "check", "count", "list", "open", "launch", "create",
    "generate", "replace", "merge", "split", "export", "import", "schedule", "today", "date",
    "template", "csv", "json", "excel", "outlook", "pdf",
    "取得", "実行", "起動", "変換", "抽出", "整形", "検証", "確認", "集計", "一覧", "作成",
    "生成", "置換", "結合", "分割", "出力", "保存", "コピー", "移動", "日時", "曜日", "定期", "テンプレート",
]
JUDGEMENT = [
    "judge", "decide", "evaluate", "assess", "summarize", "write", "draft", "creative",
    "tone", "style", "interpret", "recommend", "review", "brainstorm", "explain",
    "判断", "評価", "要約", "考察", "提案", "文章", "執筆", "解釈", "推奨", "レビュー", "説明",
]


def _compile(terms: list[str]) -> list[re.Pattern]:
    """英語は単語単位（checklist を check と数えない）、日本語は区切りがないため部分一致で探す。"""
    return [re.compile(rf"\b{re.escape(t)}\b", re.I) if t.isascii() else re.compile(re.escape(t)) for t in terms]


DETERMINISTIC_PATTERNS = _compile(DETERMINISTIC)
JUDGEMENT_PATTERNS = _compile(JUDGEMENT)

# 削減の上限の式に使う値（references/judgement-criteria.md の「削減量の見積もり」と同じ）
NEW_SKILL_TOKENS = 300        # スクリプト化したあとの短い SKILL.md の想定量
TOKENS_PER_TOOL_CALL = 200    # AIがコマンドを1回実行するときのやり取りの想定量


def count_terms(text: str, patterns: list[re.Pattern]) -> int:
    """同じ行に同じ語が何度出ても1回と数え、長い説明文で点数が膨らまないようにする。"""
    return sum(1 for line in text.splitlines() for pattern in patterns if pattern.search(line))


def command_lines(body: str) -> tuple[int, int]:
    """(実行するコマンドの行数, 例として載せたコードの行数)。言語名のないブロックは出力例とみなし、数えない。"""
    commands = examples = 0
    for lang, code in CODE_FENCE.findall(body):
        lines = [line for line in code.splitlines() if line.strip() and not line.strip().startswith(("#", "//", "REM "))]
        if lang.lower() in COMMAND_LANGS:
            commands += len(lines)
        elif lang:
            examples += len(lines)
    return commands, examples


def skill_type(body: str, commands: int, steps: int) -> str:
    lines = max(1, len(body.splitlines()))
    discipline_per_100 = 100 * len(DISCIPLINE.findall(body)) / lines
    if discipline_per_100 >= 4 and commands < 15:
        return "心構え型"
    if commands >= 3 or steps >= 5:
        return "手順型"
    if len(HEADING.findall(body)) >= 8 and steps < 3:
        return "参照型"
    return "混合"


def score_skill(kind: str, commands: int, steps: int, deterministic: int, judgement: int, body_tokens: int,
                has_scripts: bool) -> int:
    """スクリプト化に向いているかの目安（0〜100）。判定ではない。"""
    score = min(30, commands)                       # 実行するコマンド（例のコードは数えない）
    score += min(25, steps * 5)                     # 手順を順にこなす形か
    total = deterministic + judgement
    score += int(25 * deterministic / total) if total else 0
    score += min(20, body_tokens // 250)            # 大きいほど減らせる量が多い
    if has_scripts:
        score -= 10                                 # すでに一部スクリプト化されている
    if kind == "心構え型":
        score -= 30                                 # AIの進め方を縛るスキルは、スクリプトにしても意味が薄い
    return max(0, min(100, score))


TYPE_WEIGHT = {"手順型": 1.0, "混合": 0.7, "参照型": 0.5, "心構え型": 0.3}


def priority_value(kind: str, upper_bound: int, existing_scripts: int) -> int:
    """利用回数が分からないときの並べ替えの値。種類と、すでにあるスクリプトの数で上限を割り引く。"""
    weight = TYPE_WEIGHT.get(kind, 0.7) * (0.5 if existing_scripts >= 3 else 1.0)
    return int(upper_bound * weight)


def savings_upper_bound(body_tokens: int, commands: int) -> int:
    """1回あたりの削減の上限の目安 = (本文 − 新しい短い SKILL.md) + コマンド行数 × 1回の実行のやり取り。"""
    return max(0, body_tokens - NEW_SKILL_TOKENS) + commands * TOKENS_PER_TOOL_CALL


# ---------------------------------------------------------------- 持ち主

def my_names() -> set[str]:
    """自分の名前の一覧（環境変数 SCRIPTIFY_MY_NAMES のカンマ区切り、または ~/.config/scriptify/config.json の my_names）。"""
    names = {n.strip().lower() for n in os.environ.get("SCRIPTIFY_MY_NAMES", "").split(",") if n.strip()}
    config = Path.home() / ".config" / "scriptify" / "config.json"
    try:
        names |= {str(n).strip().lower() for n in json.loads(config.read_text(encoding="utf-8")).get("my_names", [])}
    except (OSError, ValueError, AttributeError):
        pass
    return names


def _find_upwards(start: Path, base: Path, relative: str) -> Path | None:
    for folder in start.parents:
        candidate = folder / relative
        if candidate.is_file():
            return candidate
        if folder == base or folder == folder.parent:
            break
    return None


def plugin_info(skill_md: Path, base: Path) -> tuple[str, str]:
    """(プラグイン名, 作者名)。プラグインでなければ空。"""
    manifest = _find_upwards(skill_md, base, ".claude-plugin/plugin.json")
    if not manifest:
        return "", ""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", ""
    author = data.get("author") or {}
    return str(data.get("name", "")), str(author.get("name", "") if isinstance(author, dict) else author)


def synced_source(skill_md: Path, base: Path, name: str) -> str:
    """アカウントから同期されたスキルの出どころ（manifest.json の source。anthropic-example など）。"""
    manifest = _find_upwards(skill_md, base, "manifest.json")
    if not manifest:
        return ""
    try:
        skills = json.loads(manifest.read_text(encoding="utf-8")).get("skills", [])
    except (OSError, ValueError, AttributeError):
        return ""
    candidates = {name, skill_md.parent.name}  # frontmatter の名前とフォルダ名が違う場合があるため両方で探す
    for entry in skills:
        if entry.get("name") in candidates or entry.get("skillId") in candidates:
            return str(entry.get("source", ""))
    return ""


def ownership(skill_md: Path, base: Path, name: str, plugin: str, author: str, license_text: str) -> tuple[str, str]:
    """(持ち主, 書き換え)。書き換えは「できる」「できない（自分用の版を作る）」「要確認」のいずれか。"""
    mine = my_names()
    is_synced = "synced" in skill_md.parts
    if plugin:
        if author and author.lower() in mine:
            owner = "自作"
        elif author:
            owner = "Anthropic" if author.lower() == "anthropic" else author
        else:
            owner = "不明（作者の記載なし）"
    else:
        source = synced_source(skill_md, base, name)
        if source.startswith("anthropic") or "proprietary" in license_text.lower():
            owner = "Anthropic"
        elif source:
            owner = "自作（アカウントに追加）"
        else:
            owner = "自作" if not is_synced else "不明"
    if owner.startswith("自作"):
        return owner, "できる（同期された写しではなく元のファイルで直す）" if is_synced else "できる"
    if owner.startswith("不明"):
        return owner, "要確認"
    return owner, "できない（自分用の版を作る）"


# ---------------------------------------------------------------- まとめ

def profile(skill_md: Path, source: str, base: Path) -> dict:
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    meta, body = split_frontmatter(text)
    name = meta.get("name") or skill_md.parent.name
    plugin, author = plugin_info(skill_md, base)
    owner, editable = ownership(skill_md, base, name, plugin, author, meta.get("license", ""))
    commands, examples = command_lines(body)
    steps = len(NUMBERED_STEP.findall(body))
    kind = skill_type(body, commands, steps)
    deterministic = count_terms(body, DETERMINISTIC_PATTERNS)
    judgement = count_terms(body, JUDGEMENT_PATTERNS)
    body_tokens = est_tokens(body)
    scripts_dir = skill_md.parent / "scripts"
    existing_scripts = sorted(p.name for p in scripts_dir.iterdir()) if scripts_dir.is_dir() else []
    score = score_skill(kind, commands, steps, deterministic, judgement, body_tokens, bool(existing_scripts))
    return {
        "name": name,
        "qualified_name": f"{plugin}:{name}" if plugin else name,  # 会話記録ではプラグインのスキルは "plugin:skill" で呼ばれる
        "description": meta.get("description", "")[:200],
        "source": source,
        "path": str(skill_md),
        "owner": owner,
        "editable": editable,
        "type": kind,
        "description_tokens": est_tokens(meta.get("description", "")),
        "body_tokens": body_tokens,
        "numbered_steps": steps,
        "command_lines": commands,
        "example_code_lines": examples,
        "existing_scripts": existing_scripts,
        "deterministic_terms": deterministic,
        "judgement_terms": judgement,
        "savings_upper_bound": savings_upper_bound(body_tokens, commands),
        "priority_value": priority_value(kind, savings_upper_bound(body_tokens, commands), len(existing_scripts)),
        "score": score,
        "candidate_level": "High" if score >= 55 else "Medium" if score >= 35 else "Low",
        "usage_count": None,
    }
