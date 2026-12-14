#!/bin/sh
set -e
exec python3 -u /app/main.py --options /data/options.json --data /data
