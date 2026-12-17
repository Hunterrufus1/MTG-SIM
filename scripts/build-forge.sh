#!/usr/bin/env bash
# Clone Forge at the pinned commit, apply our patches, and install it into the local Maven repo.
# Usage: scripts/build-forge.sh [forge_dir]   (default: .forge in the repo root)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="${1:-$ROOT/.forge}"
COMMIT="$(cat "$ROOT/forge/FORGE_COMMIT")"

if [ ! -d "$DIR/.git" ]; then
  git init -q "$DIR"
  git -C "$DIR" remote add origin https://github.com/Card-Forge/forge.git
fi
git -C "$DIR" fetch -q --depth 1 origin "$COMMIT"
git -C "$DIR" checkout -q --force "$COMMIT"
git -C "$DIR" clean -qfd -e res
for p in "$ROOT"/forge/patches/*.patch; do
  git -C "$DIR" -c user.email=build@mtg-sim -c user.name=mtg-sim am -q "$p"
done
# Maven Central sometimes fails a download on a cold cache ("Failed to read artifact descriptor"), so
# retry each request and, failing that, the whole build. Downloads that worked stay in ~/.m2.
MVN_NET=(-Dmaven.wagon.http.retryHandler.count=3 -Daether.connector.http.retryHandler.count=3)
for attempt in 1 2 3; do
  if (cd "$DIR" && mvn -q -B "${MVN_NET[@]}" -DskipTests -Dcheckstyle.skip -pl forge-gui-desktop -am install); then
    break
  fi
  if [ "$attempt" = 3 ]; then
    echo "Forge build failed after 3 attempts" >&2
    exit 1
  fi
  echo "Forge build failed (attempt $attempt), retrying in $((attempt * 20))s" >&2
  sleep $((attempt * 20))
done

# Forge uses ${revision} in its poms without the flatten plugin, so the installed poms still say
# ${revision} and nothing outside the Forge build can resolve them. Write the real version in.
VERSION="$(cd "$DIR" && mvn -q -B help:evaluate -Dexpression=project.version -DforceStdout)"
M2="${MAVEN_REPO:-$HOME/.m2/repository}/forge"
for pom in "$M2"/*/"$VERSION"/*.pom; do
  sed -i "s/\${revision}/$VERSION/g" "$pom"
done
rm -rf "$M2/forge/\${revision}"
echo "Forge $COMMIT (+patches) installed as $VERSION. Assets: $DIR/forge-gui/"
