#!/usr/bin/env bash
# Install this workflow into ~/.claude on the current machine. Safe to re-run.
# - symlinks skills/* into ~/.claude/skills (existing real dirs are moved to a dated backup) and
#   removes the links it left for renamed or deleted skills
# - symlinks profiles/*.md (except TEMPLATE.md) into ~/.claude/profiles
# - with --overlay <dir>: does the same for that private repo's skills/, profiles/ and agents/, and links its
#   <dir>/ledger/LESSONS.md to ~/.claude/retro/LESSONS.md, and records <dir> in ~/.claude/claude-workflow-overlay
# - a real profile or ledger file is replaced by a link only when its content is identical to the repo's
# - adds an @import of this repo's CLAUDE.md to ~/.claude/CLAUDE.md (never overwrites the file)
# - links hooks/red_first_guard.py into ~/.claude/hooks (the ckore-builder agent runs it; other hooks are wired by hand)
# - with --codex: also links the skills into ~/.agents/skills for OpenAI Codex, minus the Claude-only ones;
#   writes a marked block into ~/.codex/AGENTS.md and the custom agents into ~/.codex/agents, with the models from
#   ~/.codex/ckore-models.conf (created once, then yours); prints the config.toml lines to add, never edits that file
# - installs the Modern Web Guidance plugin if it's missing; a failure there only prints a note
set -euo pipefail

# Git Bash on Windows copies instead of linking unless asked for native symlinks.
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) export MSYS=winsymlinks:nativestrict ;;
esac

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
CODEX_SKILLS="$HOME/.agents/skills"
# Built on Claude Code's transcripts or agent runtime, so Codex doesn't get them.
CLAUDE_ONLY=" ckore-retro ckore-context-trim ckore-nightwatch ckore-night-council "
STAMP="$(date +%Y%m%d-%H%M%S)"

OVERLAY=""
CODEX=""
while [ $# -gt 0 ]; do
  case "$1" in
    --overlay) OVERLAY="$(cd "${2:?--overlay needs a path}" && pwd)"; shift 2 ;;
    --codex) CODEX=1; shift ;;
    *) echo "usage: install.sh [--overlay <private repo>] [--codex]" >&2; exit 2 ;;
  esac
done

mkdir -p "$CLAUDE_DIR/skills" "$CLAUDE_DIR/profiles" "$CLAUDE_DIR/handoffs" "$CLAUDE_DIR/retro"

# Link <from>/* into <to>, except the names in <skip>, then drop the links <from> left for skills that
# were renamed or deleted (e.g. resume -> ckore-resume). Only links into <from>/ that weren't just
# linked go; anything else is left alone.
link_skills() {
  local from="$1" to="$2" skip="${3:-}" label="${4:-skill  }" src name dest linked=" "
  local backup="$to.bak-$STAMP"
  for src in "$from"/*/; do
    [ -d "$src" ] || continue
    name="$(basename "$src")"
    case "$skip" in *" $name "*) continue ;; esac
    # A renamed skill's old folder can survive a pull holding only ignored files (__pycache__).
    [ -n "$(find "$src" -mindepth 1 -maxdepth 1 ! -name __pycache__ -print -quit)" ] || continue
    linked="$linked$name "
    dest="$to/$name"
    if [ -e "$dest" ] && [ ! -L "$dest" ]; then
      mkdir -p "$backup"
      mv "$dest" "$backup/$name"
      echo "backed up $dest -> $backup/$name"
    fi
    ln -sfn "${src%/}" "$dest"
    echo "$label $name"
  done
  for dest in "$to"/*; do
    [ -L "$dest" ] || continue
    case "$linked" in *" $(basename "$dest") "*) continue ;; esac
    case "$(readlink "$dest")" in
      "$from"/*) rm "$dest"; echo "removed stale link $(basename "$dest")" ;;
    esac
  done
}

# Link one file. A real (non-link) file already there is replaced only when it holds exactly what
# the source holds (the switch-over case: the home copy was moved into the repo); otherwise it stays.
link_file() {
  local src="$1" dest="$2" label="$3"
  if [ "$src" -ef "$dest" ]; then  # already the same file, e.g. ~/.claude/retro links to the repo's folder
    echo "$label"
    return
  fi
  if [ -e "$dest" ] && [ ! -L "$dest" ]; then
    if ! cmp -s "$src" "$dest"; then
      echo "skip    $label: $dest is a real file that differs from $src. Copy it over the repo file (or delete it) and re-run to link."
      return
    fi
    rm "$dest"
  fi
  ln -sfn "$src" "$dest"
  echo "$label"
}

link_profiles() {
  local src name
  for src in "$1"/profiles/*.md; do
    [ -e "$src" ] || continue
    name="$(basename "$src")"
    [ "$name" = "TEMPLATE.md" ] && continue
    link_file "$src" "$CLAUDE_DIR/profiles/$name" "profile $name"
  done
}

# Custom agent types (e.g. the night council's slim Hat and Merge agents) live in <root>/agents.
link_agents() {
  local src
  for src in "$1"/agents/*.md; do
    [ -e "$src" ] || continue
    mkdir -p "$CLAUDE_DIR/agents"
    link_file "$src" "$CLAUDE_DIR/agents/$(basename "$src")" "agent   $(basename "$src" .md)"
  done
}

# One value from ~/.codex/ckore-models.conf (a Windows editor may have saved it with CRLF).
codex_conf() {
  tr -d '\r' < "$CODEX_DIR/ckore-models.conf" | sed -n "s/^$1=[[:space:]]*\([A-Za-z0-9._:\/-]*\)[[:space:]]*\$/\1/p" | tail -n 1
}

# A path as Codex sees it: C:/... on Windows.
native_path() { cygpath -m "$1" 2>/dev/null || echo "$1"; }

# A path ready for the right side of sed's s|..|..| (a folder may be called R&D).
sed_path() { native_path "$1" | sed 's/[&|\\]/\\&/g'; }

# Print files with the models and paths filled in.
codex_render() {
  cat "$@" | tr -d '\r' | sed -e "s|@STRONG@|$STRONG|g" -e "s|@WORKER@|$WORKER|g" \
    -e "s|@REPO@|$(sed_path "$REPO")|g" -e "s|@CODEX_DIR@|$(sed_path "$CODEX_DIR")|g"
}

# Codex has no @import, so the rules are copied into a marked block. Text outside it is the user's.
write_codex_agents_md() {
  local file="$CODEX_DIR/AGENTS.md" start="<!-- claude-workflow:start -->" end="<!-- claude-workflow:end -->"
  local order="" crlf="" part parts=("$REPO/CLAUDE.md" "$REPO/codex/TOOLS.md")
  [ "$(codex_conf confirmed)" = "yes" ] || parts=("$REPO/codex/FIRST-USE.md" "${parts[@]}")
  if [ "$file" -ef "$CLAUDE_DIR/CLAUDE.md" ]; then
    echo "skip    codex AGENTS.md: $file is a link to $CLAUDE_DIR/CLAUDE.md, and Claude Code must not read the Codex rules. Replace the link with a file and re-run."
    return
  fi
  if [ -e "$file" ]; then
    [ "$(tr -cd '\r' < "$file" | wc -c)" -eq 0 ] || crlf=1  # not grep: Git Bash's hides the \r
    order="$(tr -d '\r' < "$file" | grep -xF -e "$start" -e "$end" || true)"
    if [ -n "$order" ] && [ "$order" != "$start"$'\n'"$end" ]; then
      echo "skip    codex AGENTS.md: $file doesn't have exactly one start and one end marker. Fix or delete the claude-workflow block and re-run."
      return
    fi
  fi
  # The block goes back where it was, or to the end the first time.
  {
    if [ -s "$file" ]; then
      tr -d '\r' < "$file" | awk -v s="$start" '$0==s{exit} {print}'
      [ -n "$order" ] || echo
    fi
    echo "$start"
    echo "<!-- Written by ckore-workflow install.sh --codex. Edits in this block are lost on the next run. -->"
    for part in "${parts[@]}"; do echo; codex_render "$part"; done
    echo "$end"
    [ -z "$order" ] || tr -d '\r' < "$file" | awk -v e="$end" 'after{print} $0==e{after=1}'
  } | awk -v crlf="$crlf" '{printf "%s%s", $0, (crlf ? "\r\n" : "\n")}' > "$file.tmp"
  cat "$file.tmp" > "$file"  # not mv: the file may be a link into the user's dotfiles
  rm "$file.tmp"
  echo "codex   AGENTS.md"
}

write_codex_agents() {
  local src dest name
  mkdir -p "$CODEX_DIR/agents"
  for src in "$REPO"/codex/agents/*.toml; do
    [ -e "$src" ] || continue
    name="$(basename "$src" .toml)"
    dest="$CODEX_DIR/agents/$name.toml"
    if [ -e "$dest" ] && ! grep -qE '^# Generated by (ckore|claude)-workflow' "$dest"; then
      echo "skip    codex agent $name: $dest is your own file. Rename it and re-run to get this one."
      continue
    fi
    codex_render "$src" > "$dest"
    echo "codex   agent $name"
  done
}

install_codex() {
  local conf="$CODEX_DIR/ckore-models.conf"
  mkdir -p "$CODEX_DIR" "$CODEX_SKILLS" "$CLAUDE_DIR/proofs"
  [ -e "$conf" ] || tr -d '\r' < "$REPO/codex/ckore-models.conf" > "$conf"
  STRONG="$(codex_conf strong)"
  WORKER="$(codex_conf worker)"
  if [ -z "$STRONG" ] || [ -z "$WORKER" ]; then
    echo "error: $conf needs a strong=<model> and a worker=<model> line. Fix it, or delete it to get the defaults back." >&2
    exit 1
  fi
  if [ "$CODEX_SKILLS" -ef "$CLAUDE_DIR/skills" ]; then
    # Leaving skills out here would delete Claude Code's own links.
    echo "note: $CODEX_SKILLS is the same folder as $CLAUDE_DIR/skills, so Codex also lists the Claude-only skills."
  else
    link_skills "$REPO/skills" "$CODEX_SKILLS" "$CLAUDE_ONLY" "codex  "
    if [ -n "$OVERLAY" ]; then link_skills "$OVERLAY/skills" "$CODEX_SKILLS" "$CLAUDE_ONLY" "codex  "; fi
  fi
  link_skills "$REPO/codex/skills" "$CODEX_SKILLS" "" "codex  "
  write_codex_agents_md
  write_codex_agents
  [ -e "$CODEX_DIR/AGENTS.override.md" ] && echo "note: $CODEX_DIR/AGENTS.override.md exists, so Codex reads it instead of AGENTS.md."
  cat <<EOF

Codex: the ckore skills expect these models:
  strong (planning, review):            $STRONG
  worker (building one task, searches): $WORKER
Want something different? Ask Codex: \$ckore-codex-setup. Or edit $conf and re-run this.

Add to $CODEX_DIR/config.toml if it isn't there. The first line goes above any [table]:
  project_doc_fallback_filenames = ["CLAUDE.md"]   # read a repo's CLAUDE.md when it has no AGENTS.md
  [sandbox_workspace_write]
  writable_roots = ["$(native_path "$CLAUDE_DIR/handoffs")", "$(native_path "$CLAUDE_DIR/proofs")"]   # shared with Claude Code

EOF
}

link_skills "$REPO/skills" "$CLAUDE_DIR/skills"
link_profiles "$REPO"
link_agents "$REPO"
mkdir -p "$CLAUDE_DIR/hooks"
link_file "$REPO/hooks/red_first_guard.py" "$CLAUDE_DIR/hooks/red_first_guard.py" "hook    red_first_guard.py"
if [ -n "$OVERLAY" ]; then
  link_skills "$OVERLAY/skills" "$CLAUDE_DIR/skills"
  link_profiles "$OVERLAY"
  link_agents "$OVERLAY"
  # Lets the public repo's leak check find the deny list (tests/test_leak_denylist.py).
  echo "$OVERLAY" > "$CLAUDE_DIR/claude-workflow-overlay"
  [ -e "$OVERLAY/ledger/LESSONS.md" ] && link_file "$OVERLAY/ledger/LESSONS.md" "$CLAUDE_DIR/retro/LESSONS.md" "ledger  ~/.claude/retro/LESSONS.md"
fi

case "$REPO" in
  "$HOME"/*) IMPORT="@~/${REPO#"$HOME"/}/CLAUDE.md" ;;
  *)         IMPORT="@$REPO/CLAUDE.md" ;;
esac
touch "$CLAUDE_DIR/CLAUDE.md"
if [ "$IMPORT" != "@$REPO/CLAUDE.md" ] && grep -qxF "@$REPO/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"; then
  grep -vxF "@$REPO/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md" > "$CLAUDE_DIR/CLAUDE.md.tmp" || true
  mv "$CLAUDE_DIR/CLAUDE.md.tmp" "$CLAUDE_DIR/CLAUDE.md"
  echo "replaced the absolute import with $IMPORT"
fi
if ! grep -qxF "$IMPORT" "$CLAUDE_DIR/CLAUDE.md"; then
  tmp="$(mktemp)"
  { echo "$IMPORT"; echo; cat "$CLAUDE_DIR/CLAUDE.md"; } > "$tmp"
  mv "$tmp" "$CLAUDE_DIR/CLAUDE.md"
  echo "added   $IMPORT to $CLAUDE_DIR/CLAUDE.md"
fi

if [ -n "$CODEX" ]; then
  install_codex
fi

if ls -d "$CLAUDE_DIR"/plugins/cache/*/superpowers >/dev/null 2>&1; then
  echo "note: the superpowers plugin is no longer needed. Remove it with: claude plugin uninstall superpowers"
fi
if [ -e "$CLAUDE_DIR/skills/session-cost-review" ]; then
  echo "note: ~/.claude/skills/session-cost-review is now merged into ckore-retro; remove it so only one triggers."
fi
# Modern Web Guidance (frontend guides the design, tdd, build and review skills call) is a plugin, not
# one of this repo's skills. Offline or without the `claude` CLI the install still succeeds.
MWG="modern-web-guidance@claude-plugins-official"
if ls -d "$CLAUDE_DIR"/plugins/cache/*/modern-web-guidance >/dev/null 2>&1; then
  echo "plugin  modern-web-guidance (already installed)"
elif command -v claude >/dev/null 2>&1 && claude plugin install "$MWG" </dev/null >/dev/null 2>&1; then
  echo "plugin  modern-web-guidance"
else
  echo "note: couldn't install the Modern Web Guidance plugin. Run: claude plugin install $MWG (until then the skills reach it through npx)."
fi
command -v node >/dev/null 2>&1 || echo "note: node isn't on PATH; ckore-design's visual companion needs it."
echo "done. Private profiles, skills and your lessons ledger belong in an overlay repo (--overlay), never in this one."
