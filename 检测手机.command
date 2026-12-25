#!/bin/sh
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
python3 scripts/check_device.py --wait 180 --show-paths
status=$?
printf '\n按回车键退出…'
read -r answer
exit "$status"
