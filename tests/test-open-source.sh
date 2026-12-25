#!/usr/bin/env bash
# The repository is public: its files must be complete and must not hold anything personal.
# Static checks of the tracked files; no network and no account.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
PASS=0; FAIL=0
ok()  { echo "  ✓ $1"; PASS=$((PASS + 1)); }
bad() { echo "  ✗ $1"; FAIL=$((FAIL + 1)); }
none() { # <name> <hits>: passes when there are no hits
  if [ -z "$2" ]; then ok "$1"; else bad "$1"; printf '%s\n' "$2" | head -5 | sed 's/^/      /'; fi
}
FILES="$(git ls-files 2>/dev/null)"
[ -n "$FILES" ] || { echo "  not a git checkout: skipped"; exit 0; }

echo "── the files a visitor looks for"
for f in LICENSE README.md CONTRIBUTING.md SECURITY.md CHANGELOG.md .github/pull_request_template.md \
         .github/ISSUE_TEMPLATE/bug_report.yml .github/dependabot.yml; do
  if [ -s "$f" ]; then ok "$f"; else bad "$f is missing or empty"; fi
done
grep -q '^MIT License' LICENSE && ok "the licence is MIT, as pyproject says" || bad "LICENSE is not the MIT licence"

echo "── links inside the repository"
missing=""
for doc in README.md CONTRIBUTING.md SECURITY.md; do
  while IFS= read -r target; do
    case "$target" in http*|\#*|mailto:*) continue ;; esac
    path="${target%%#*}"; [ -n "$path" ] || continue
    [ -e "$path" ] || missing="$missing$doc -> $target"$'\n'
  done < <(grep -o -E '\]\([^)]+\)' "$doc" | sed 's/^](//; s/)$//')
done
none "every relative link in the README, CONTRIBUTING and SECURITY exists" "${missing%$'\n'}"

echo "── nothing personal"
none "no home folder with a real name, no private address" \
  "$(git grep -n -I -E -e '/Users/[A-Za-z0-9_.-]+|/home/[a-z][a-z0-9_-]+' -- . ':!tests' | grep -v -E '/Users/(me|you|user|demo|name|someone)\b' | head -5)"
none "no email address except GitHub's noreply and examples" \
  "$(git grep -n -I -E -e '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' -- . ':!tests' | grep -v -E 'noreply\.github\.com|@example\.|@users\.noreply' | head -5)"
none "no file that holds a token, key or cache" \
  "$(printf '%s\n' "$FILES" | grep -E '(^|/)(\.env[^/]*|id_[a-z0-9]+|[^/]*\.pem|[^/]*\.key|[^/]*token[^/]*\.json|credentials[^/]*|session\.json|history\.json|library\.json)$')"
none "no private key" "$(git grep -l -I -e '-----BEGIN [A-Z ]*PRIVATE KEY' -- . ':!tests' | head -3)"

echo "── the workflow"
unpinned=""
while IFS= read -r ref; do
  case "$ref" in ./*) continue ;; esac
  printf '%s' "$ref" | grep -Eq '@[0-9a-f]{40}$' || unpinned="$unpinned$ref"$'\n'
done < <(sed 's/[[:space:]]#.*$//' .github/workflows/*.yml | grep -E '^[[:space:]-]*uses:' | sed -E 's/.*uses:[[:space:]]*//; s/[[:space:]].*$//')
none "every action is pinned to a full commit" "${unpinned%$'\n'}"
none "no trigger that runs outside code with the base repository's rights" \
  "$(sed 's/[[:space:]]#.*$//' .github/workflows/*.yml | grep -n -E '^[[:space:]]*(pull_request_target|workflow_run|issue_comment):' | head -3)"

echo ""
echo "  passed: $PASS  failed: $FAIL"
[ "$FAIL" -eq 0 ]
