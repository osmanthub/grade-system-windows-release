#!/bin/zsh
set -euo pipefail

root_dir="$(cd "$(dirname "$0")/.." && pwd)"
test_root="$root_dir/output/verification/backup-safety-test"
source_dir="$test_root/source/学生一体化成绩系统"
output_root="$test_root/backups"

rm -rf "$test_root"
mkdir -p "$source_dir/科目草稿"
printf '%s\n' '{"course_name":"保护测试"}' > "$source_dir/科目草稿/default.json"
printf '%s\n' '[{"id":"default"}]' > "$source_dir/科目草稿索引.json"

before_hashes="$(find "$source_dir" -type f -exec shasum -a 256 {} + | sort)"
backup_path="$($root_dir/scripts/backup_user_grade_data.sh "$source_dir" "$output_root")"
after_hashes="$(find "$source_dir" -type f -exec shasum -a 256 {} + | sort)"

test "$before_hashes" = "$after_hashes"
test -f "$backup_path/科目草稿/default.json"
test -f "$backup_path/科目草稿索引.json"
test "$(cat "$backup_path/科目草稿/default.json")" = '{"course_name":"保护测试"}'

echo "backup safety test passed"
