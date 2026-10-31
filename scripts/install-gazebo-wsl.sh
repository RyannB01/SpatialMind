#!/usr/bin/env bash
# Run as root inside Ubuntu 24.04. Gazebo is optional for SpatialMind.
set -euo pipefail
source /etc/os-release
if [[ "${ID}" != ubuntu || "${VERSION_ID}" != 24.04 ]]; then
  echo "This installer requires Ubuntu 24.04 (Noble)." >&2
  exit 1
fi
if [[ "${EUID}" != 0 ]]; then
  echo "Run this installer as root (or with sudo)." >&2
  exit 1
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y curl gnupg ca-certificates
key_file=$(mktemp)
trap 'rm -f "$key_file"' EXIT
curl --fail --location --retry 3 https://packages.osrfoundation.org/gazebo.gpg --output "$key_file"
gpg --show-keys "$key_file"
install -m 0644 "$key_file" /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg
printf 'deb [arch=%s signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable noble main\n' "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/gazebo-stable.list
apt-get update
apt-get install -y gz-jetty
gz sim --versions
bash "$(dirname "$0")/repair-wslg.sh"
