#!/usr/bin/env bash
set -euo pipefail

GLAB_VERSION=$(curl -sI https://gitlab.com/gitlab-org/cli/-/releases/permalink/latest \
  | grep -i location \
  | sed 's|.*/v||;s/\r//')

echo "Installing glab v${GLAB_VERSION}..."

curl -Lo /tmp/glab.tar.gz \
  "https://gitlab.com/gitlab-org/cli/-/releases/v${GLAB_VERSION}/downloads/glab_${GLAB_VERSION}_linux_amd64.tar.gz"

tar -xzf /tmp/glab.tar.gz -C /tmp
mkdir -p ~/.local/bin
mv /tmp/bin/glab ~/.local/bin/
rm -rf /tmp/glab*

echo "glab $(glab --version) installed successfully."
