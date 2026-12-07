#!/usr/bin/env bash
# Set the project version, commit it and tag the commit as v{VERSION}.
# Usage: ./build.sh [VERSION]   (without VERSION: increment the patch number)
set -euo pipefail

cd "$(dirname "$0")"

if [[ $# -gt 1 ]]; then
	echo "usage: $0 [VERSION]" >&2
	exit 2
fi

if [[ -n "$(git status --porcelain)" ]]; then
	echo "error: the working tree has uncommitted changes" >&2
	exit 1
fi

if [[ $# -eq 1 ]]; then
	target=("$1")
else
	target=(--bump patch)
fi

version="$(uv version "${target[@]}" --dry-run --short)"
tag="v${version}"

if git rev-parse -q --verify "refs/tags/${tag}" >/dev/null; then
	echo "error: tag ${tag} exists" >&2
	exit 1
fi

uv version "${target[@]}" >&2

commit() {
	git commit -m "Release ${version}" -- pyproject.toml uv.lock
}

if ! git diff --quiet -- pyproject.toml uv.lock; then
	if ! commit && ! commit; then
		git checkout -- pyproject.toml uv.lock
		echo "error: the release commit failed; the version change is reverted" >&2
		exit 1
	fi
fi

git tag -a "${tag}" -m "stacfs ${version}"

echo "Tagged ${tag}. To publish: git push --atomic origin HEAD ${tag}" >&2
