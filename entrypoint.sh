#!/bin/sh
# YouTube changes often and yt-dlp ships fixes weekly; pick up the latest on each start.
pip install --user --no-cache-dir -q -U "yt-dlp[default,curl-cffi]" || echo "yt-dlp update skipped"
exec python server.py --http --host 0.0.0.0 --port ${PORT:-8010}
