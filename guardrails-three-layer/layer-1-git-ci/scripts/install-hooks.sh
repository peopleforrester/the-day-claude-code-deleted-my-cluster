#!/usr/bin/env bash
# ABOUTME: One-shot installer for Layer 1 client-side hooks.
# ABOUTME: Sets core.hooksPath, marks hooks executable, says how to run the pre-commit framework.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

git config core.hooksPath .githooks
chmod +x .githooks/* 2>/dev/null || true
chmod +x scripts/*.sh 2>/dev/null || true

# Git runs hooks from one directory, and that is .githooks. `pre-commit install`
# writes to .git/hooks and exits 1 while core.hooksPath is set, so the framework
# is run by hand here and is not installed as a hook.
if command -v pre-commit >/dev/null 2>&1; then
    echo "pre-commit framework found. Check staged files with: pre-commit run"
else
    cat <<'EOF'
pre-commit framework not installed. Install it with:

    pip install --user pre-commit
    # or
    brew install pre-commit

Then check staged files with: pre-commit run
EOF
fi

echo
echo "Layer 1 client-side hooks ready."
echo "Verify with:"
echo "    echo 'kubectl delete ns kube-system' > bad.sh"  # guardrails:allow-destructive
cat <<'EOF'
    git add bad.sh
    git commit -m "feat: trigger the destructive-pattern guard"
    # expect: x BLOCKED: Destructive pattern in bad.sh
    git rm -q -f bad.sh
EOF
