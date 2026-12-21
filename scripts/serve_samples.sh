#!/usr/bin/env sh
# Serve the fake company sites at http://127.0.0.1:8765 (Ctrl-C to stop).
# The pipeline and the app start this server by themselves when needed; this script is for browsing the sites.
cd "$(dirname "$0")/.." || exit 1
exec "${PYTHON:-python3}" -m http.server 8765 --bind 127.0.0.1 --directory sample_sites
