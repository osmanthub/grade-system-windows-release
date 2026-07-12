#!/bin/zsh
set -euo pipefail

root_dir="$(cd "$(dirname "$0")/.." && pwd)"
source_dir="${1:-$HOME/Library/Application Support/学生一体化成绩系统}"
output_root="${2:-$root_dir/data/user_data_backups}"

if [[ ! -d "$source_dir" ]]; then
    print -u2 "未找到需要备份的成绩数据目录：$source_dir"
    exit 2
fi

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
destination="$output_root/$timestamp/学生一体化成绩系统"

mkdir -p "$(dirname "$destination")"
ditto --norsrc --noextattr "$source_dir" "$destination"
printf '%s\n' "$destination"
