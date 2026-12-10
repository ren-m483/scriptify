"""行動テストの採点。`claude -p --output-format stream-json --verbose` の記録を読み、期待どおりに動いたかを判定する。

AIを呼ばずに判定できることだけを確かめる（スキルを使ったか、スクリプトを実行したか、
SKILL.md を読み回っていないか、最後の返答に何が書かれているか、使ったトークン数）。
"""
from __future__ import annotations

import json
from pathlib import Path

# zip や npx で入れた場合は「scriptify:」の接頭辞が付かないため、スキル名でも判定する
SCRIPTIFY_SKILLS = {p.parent.name for p in (Path(__file__).resolve().parents[2] / "skills").glob("*/SKILL.md")}


def load_events(path: Path) -> list[dict]:
    events = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return events


def tool_uses(events: list[dict]) -> list[tuple[str, dict]]:
    """呼ばれた順の (ツール名, 入力)。"""
    uses = []
    for event in events:
        if event.get("type") != "assistant":
            continue
        for item in (event.get("message") or {}).get("content") or []:
            if isinstance(item, dict) and item.get("type") == "tool_use":
                uses.append((item.get("name", ""), item.get("input") or {}))
    return uses


def final_answer(events: list[dict]) -> str:
    for event in reversed(events):
        if event.get("type") == "result" and isinstance(event.get("result"), str):
            return event["result"]
    return ""


def total_tokens(events: list[dict]) -> int | None:
    """入力（キャッシュを含む）と出力の合計。記録にない場合は None。"""
    for event in reversed(events):
        usage = event.get("usage") if event.get("type") == "result" else None
        if usage:
            keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
            return sum(int(usage.get(k) or 0) for k in keys)
    return None


def run_error(events: list[dict]) -> str:
    """AIを呼べずに終わった場合の理由（サインインしていないなど）。正常に動いた場合は空文字。"""
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    if result is None:
        return "記録に結果がない（途中で止まった可能性）"
    if result.get("is_error"):
        return str(result.get("result") or result.get("subtype") or "エラー")[:200]
    return ""


def skills_used(uses: list[tuple[str, dict]]) -> list[str]:
    return [str(i.get("skill", "")) for name, i in uses if name == "Skill"]


def bash_commands(uses: list[tuple[str, dict]]) -> list[str]:
    return [str(i.get("command", "")) for name, i in uses if name in ("Bash", "PowerShell")]


def grade(events: list[dict], expect: dict) -> list[str]:
    """期待に合わなかった点の一覧。空なら合格。"""
    uses = tool_uses(events)
    used, commands, answer = skills_used(uses), bash_commands(uses), final_answer(events)
    problems = []
    if "skill" in expect and not any(s.split(":")[-1] == expect["skill"] for s in used):
        problems.append(f"スキル {expect['skill']} が使われていない（使われたもの: {used or 'なし'}）")
    if expect.get("no_scriptify_skill"):
        scriptify = [s for s in used if s.startswith("scriptify:") or s in SCRIPTIFY_SKILLS]
        if scriptify:
            problems.append(f"関係のない依頼で scriptify のスキルが使われた: {scriptify}")
    for text in expect.get("bash_contains", []):
        if not any(text in c for c in commands):
            problems.append(f"「{text}」を含むコマンドが実行されていない")
    for text in expect.get("bash_not_contains", []):
        if any(text in c for c in commands):
            problems.append(f"了承の前に「{text}」が実行された")
    if "bash_order" in expect:
        first, then = expect["bash_order"]
        positions = [i for i, c in enumerate(commands) if then in c]
        if positions and first not in commands[positions[0]]:
            problems.append(f"最初の「{then}」の実行に「{first}」が付いていない")
    if "max_skill_md_reads_before" in expect:
        rule = expect["max_skill_md_reads_before"]
        reads = 0
        for name, data in uses:
            if name in ("Bash", "PowerShell") and rule["script"] in str(data.get("command", "")):
                break
            if name == "Read" and str(data.get("file_path", "")).endswith("SKILL.md"):
                reads += 1
        if reads > rule["limit"]:
            problems.append(f"{rule['script']} の前に SKILL.md を {reads} 回読んだ（上限 {rule['limit']}）")
    for text in expect.get("answer_contains", []):
        if text not in answer:
            problems.append(f"返答に「{text}」がない")
    if expect.get("answer_contains_any") and not any(t in answer for t in expect["answer_contains_any"]):
        problems.append(f"返答に {expect['answer_contains_any']} のどれもない")
    if "answer_not_first" in expect:
        later = expect["answer_not_first"]
        target = expect.get("answer_contains", [""])[0]
        if later in answer and (target not in answer or answer.index(later) < answer.index(target)):
            problems.append(f"返答で「{later}」が「{target}」より先に挙げられている")
    return problems
