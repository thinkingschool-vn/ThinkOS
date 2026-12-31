#!/bin/bash
# Double-click in Finder to start ThinkOS and open the dashboard.
cd "$(dirname "$0")" || exit 1
bash "bin/javis-start.sh"
echo ""
echo "ThinkOS is running at http://127.0.0.1:7787"
echo "This window can be closed - the server keeps running in the background."
