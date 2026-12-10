#!/usr/bin/env node
// scriptify-skills: scriptify のスキルを、Claude Code・Codex のスキルの場所に入れる／Claude のアプリ用の zip を作る。
//
// 使い方:
//   npx scriptify-skills install [--target claude|codex|both] [--project] [--skills 名前,名前] [--force] [--dry-run]
//   npx scriptify-skills list    [--target ...] [--project]
//   npx scriptify-skills uninstall [--target ...] [--project] [--yes]
//   npx scriptify-skills zip     [--out フォルダ]      （Claude のアプリにアップロードする zip をスキルごとに作る）
//   公開前は npx github:ren-m483/scriptify <コマンド> で同じことができる
// 入れる場所: Claude Code = ~/.claude/skills（--project なら ./.claude/skills）
//             Codex       = ~/.agents/skills（--project なら ./.agents/skills）
// 終了コード: 0=成功 / 1=確認が必要（同じ名前のスキルがある、--yes がない） / 2=エラー
// 外部のパッケージは使わない（Node.js 18 以上の標準機能だけ）。

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import zlib from "node:zlib";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const EXIT_OK = 0;
const EXIT_REVIEW = 1;
const EXIT_ERROR = 2;
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SKILLS_DIR = path.join(ROOT, "skills");
const MARKER = ".scriptify-installed"; // このツールが入れたスキルの目印。目印のないフォルダは消さない・上書きしない
const SKIP = new Set(["__pycache__", ".DS_Store", MARKER]);
const VERSION = JSON.parse(fs.readFileSync(path.join(ROOT, "package.json"), "utf8")).version;

class UserError extends Error {
  constructor(message, hint = "", code = EXIT_ERROR) {
    super(message);
    this.hint = hint;
    this.code = code;
  }
}

function parseArgs(argv) {
  const [command = "help", ...rest] = argv;
  const options = { command, target: "both", project: false, skills: null, force: false, dryRun: false, yes: false, out: "dist/skills" };
  for (let i = 0; i < rest.length; i++) {
    const arg = rest[i];
    const value = () => {
      if (i + 1 >= rest.length) throw new UserError(`${arg} の値がありません。`, "例: --target claude");
      return rest[++i];
    };
    if (arg === "--target") options.target = value();
    else if (arg === "--project") options.project = true;
    else if (arg === "--skills") options.skills = value().split(",").map((s) => s.trim()).filter(Boolean);
    else if (arg === "--force") options.force = true;
    else if (arg === "--dry-run") options.dryRun = true;
    else if (arg === "--yes") options.yes = true;
    else if (arg === "--out") options.out = value();
    else throw new UserError(`「${arg}」は分からないオプションです。`, "npx scriptify-skills help で使い方を確認してください。");
  }
  if (!["claude", "codex", "both"].includes(options.target)) {
    throw new UserError(`--target は claude・codex・both のどれかです（指定: ${options.target}）。`);
  }
  return options;
}

function availableSkills() {
  return fs.readdirSync(SKILLS_DIR).filter((name) => fs.existsSync(path.join(SKILLS_DIR, name, "SKILL.md"))).sort();
}

function chosenSkills(options) {
  const all = availableSkills();
  if (!options.skills) return all;
  const unknown = options.skills.filter((s) => !all.includes(s));
  if (unknown.length) throw new UserError(`見つからないスキル: ${unknown.join(", ")}`, `入れられるスキル: ${all.join(", ")}`);
  return options.skills;
}

function destinations(options) {
  const base = options.project ? process.cwd() : os.homedir();
  const places = { claude: path.join(base, ".claude", "skills"), codex: path.join(base, ".agents", "skills") };
  return options.target === "both" ? [["claude", places.claude], ["codex", places.codex]] : [[options.target, places[options.target]]];
}

function filesOf(folder, prefix = "") {
  const result = [];
  for (const entry of fs.readdirSync(folder, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    if (SKIP.has(entry.name)) continue;
    const full = path.join(folder, entry.name);
    const relative = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) result.push(...filesOf(full, relative));
    else if (entry.isFile()) result.push([relative, full]);
  }
  return result;
}

function copySkill(name, destination) {
  const target = path.join(destination, name);
  fs.rmSync(target, { recursive: true, force: true });
  for (const [relative, full] of filesOf(path.join(SKILLS_DIR, name))) {
    const out = path.join(target, ...relative.split("/"));
    fs.mkdirSync(path.dirname(out), { recursive: true });
    fs.copyFileSync(full, out);
  }
  fs.copyFileSync(path.join(ROOT, "LICENSE"), path.join(target, "LICENSE"));
  fs.writeFileSync(path.join(target, MARKER), JSON.stringify({ package: "scriptify-skills", version: VERSION }) + "\n");
}

function installedVersion(folder) {
  try {
    return JSON.parse(fs.readFileSync(path.join(folder, MARKER), "utf8")).version || "?";
  } catch {
    return null;
  }
}

function warnIfNoPython() {
  for (const command of process.platform === "win32" ? ["py", "python"] : ["python3", "python"]) {
    const found = spawnSync(command, ["--version"], { encoding: "utf8" });
    if (found.status === 0) return;
  }
  console.log("注意: Python が見つかりません。スキルのスクリプトは Python 3.9 以上で動きます（https://www.python.org/）。");
}

function install(options) {
  const skills = chosenSkills(options);
  let blocked = 0;
  for (const [agent, destination] of destinations(options)) {
    console.log(`${agent === "claude" ? "Claude Code" : "Codex"}: ${destination}`);
    for (const name of skills) {
      const target = path.join(destination, name);
      const current = fs.existsSync(target) ? installedVersion(target) : undefined;
      if (current === null && !options.force) {
        console.log(`  × ${name}: 同じ名前のスキルがすでにあります（scriptify が入れたものではないため、上書きしません）`);
        blocked++;
        continue;
      }
      const action = current === undefined ? "追加" : current === VERSION ? `入れ直し（${VERSION}）` : `更新（${current} → ${VERSION}）`;
      if (options.dryRun) {
        console.log(`  [dry-run] ${name}: ${action}`);
        continue;
      }
      fs.mkdirSync(destination, { recursive: true });
      copySkill(name, destination);
      console.log(`  ✓ ${name}: ${action}`);
    }
  }
  if (blocked) {
    console.log("→ 上書きしてよい場合は --force を付けてください。残したい場合は、そのスキルの名前を変えてから入れ直してください。");
    return EXIT_REVIEW;
  }
  if (!options.dryRun) {
    warnIfNoPython();
    console.log("Claude Code・Codex を起動し直すと使えます。まずは「スキルを棚卸しして」と頼んでみてください。");
  }
  return EXIT_OK;
}

function list(options) {
  for (const [agent, destination] of destinations(options)) {
    console.log(`${agent === "claude" ? "Claude Code" : "Codex"}: ${destination}`);
    for (const name of availableSkills()) {
      const target = path.join(destination, name);
      const version = fs.existsSync(target) ? installedVersion(target) : undefined;
      const state = version === undefined ? "未インストール" : version === null ? "同じ名前の別のスキルあり" : `入っています（${version}）`;
      console.log(`  ${name}: ${state}`);
    }
  }
  return EXIT_OK;
}

function uninstall(options) {
  const targets = [];
  for (const [, destination] of destinations(options)) {
    for (const name of availableSkills()) {
      const target = path.join(destination, name);
      if (fs.existsSync(target) && installedVersion(target) !== null) targets.push(target);
    }
  }
  if (!targets.length) {
    console.log("scriptify が入れたスキルは見つかりませんでした。");
    return EXIT_OK;
  }
  for (const target of targets) console.log(`  ${target}`);
  if (!options.yes) {
    console.log("[確認モード] 上のフォルダは削除していません。");
    console.log("→ 削除するには --yes を付けてください（scriptify が入れたフォルダだけを消します）。");
    return EXIT_REVIEW;
  }
  for (const target of targets) fs.rmSync(target, { recursive: true, force: true });
  console.log(`${targets.length} 個のフォルダを削除しました。`);
  return EXIT_OK;
}

// ---- zip（Claude のアプリは「<スキル名>/SKILL.md」を最上位のフォルダに持つ zip を求める）----
const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(buffer) {
  let c = 0xffffffff;
  for (const byte of buffer) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function zipEntries(entries) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  for (const [name, data] of entries) {
    const nameBytes = Buffer.from(name, "utf8");
    const packed = zlib.deflateRawSync(data);
    const crc = crc32(data);
    const header = Buffer.alloc(30);
    header.writeUInt32LE(0x04034b50, 0);
    header.writeUInt16LE(20, 4);
    header.writeUInt16LE(0x0800, 6); // ファイル名は UTF-8
    header.writeUInt16LE(8, 8); // deflate
    header.writeUInt32LE(0x00210000, 10); // 日時は固定（1980-01-01）。同じ内容なら同じ zip になる
    header.writeUInt32LE(crc, 14);
    header.writeUInt32LE(packed.length, 18);
    header.writeUInt32LE(data.length, 22);
    header.writeUInt16LE(nameBytes.length, 26);
    locals.push(header, nameBytes, packed);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(8, 10);
    central.writeUInt32LE(0x00210000, 12);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(packed.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(nameBytes.length, 28);
    central.writeUInt32LE(offset, 42);
    centrals.push(central, nameBytes);
    offset += header.length + nameBytes.length + packed.length;
  }
  const centralSize = centrals.reduce((sum, b) => sum + b.length, 0);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralSize, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, ...centrals, end]);
}

function buildZips(options) {
  const out = path.resolve(options.out);
  fs.mkdirSync(out, { recursive: true });
  for (const name of chosenSkills(options)) {
    const entries = filesOf(path.join(SKILLS_DIR, name)).map(([relative, full]) => [`${name}/${relative}`, fs.readFileSync(full)]);
    entries.push([`${name}/LICENSE`, fs.readFileSync(path.join(ROOT, "LICENSE"))]);
    const file = path.join(out, `${name}.zip`);
    fs.writeFileSync(file, zipEntries(entries));
    console.log(`  ✓ ${file}`);
  }
  console.log("Claude のアプリでは、カスタマイズ → スキル から zip を1つずつアップロードしてください（6つすべてを入れると、棚卸しから実装まで続けて使えます）。");
  return EXIT_OK;
}

function help() {
  const text = fs.readFileSync(fileURLToPath(import.meta.url), "utf8").split("\n").slice(1, 14);
  console.log(text.map((line) => line.replace(/^\/\/ ?/, "")).join("\n"));
  return EXIT_OK;
}

function main() {
  try {
    const options = parseArgs(process.argv.slice(2));
    const commands = { install, list, uninstall, zip: buildZips, help, "--help": help, "-h": help };
    const command = commands[options.command];
    if (!command) throw new UserError(`「${options.command}」は分からないコマンドです。`, "使えるコマンド: install / list / uninstall / zip / help");
    return command(options);
  } catch (error) {
    if (error instanceof UserError) {
      console.error(error.hint ? `${error.message}\n→ ${error.hint}` : error.message);
      return error.code;
    }
    console.error(`予期しないエラーが発生しました: ${error.message}`);
    return EXIT_ERROR;
  }
}

process.exitCode = main();
