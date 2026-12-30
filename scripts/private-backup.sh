#!/bin/bash
# Keep full backups out of the web API. Require local root or SSH with a TTY.
set -euo pipefail
umask 077
test "$(id -u)" = 0
test -t 0 || { echo 'Run from an interactive terminal.' >&2; exit 1; }
export GPG_TTY="$(tty)"
dir=/var/backups/travel-gateway
case "${1:-}" in
  create)
    source_file=$(bash /opt/travel-gateway/backup.sh)
    output="$source_file.gpg"
    gpg --no-symkey-cache --pinentry-mode loopback --cipher-algo AES256 --symmetric --output "$output" "$source_file"
    echo "Encrypted copy $output"
    echo "Original private snapshot retained at $source_file"
    ;;
  unpack)
    test "$#" -eq 2
    test -f "$2"
    work=$(mktemp -d "$dir/recovery-XXXXXXXX")
    gpg --no-symkey-cache --pinentry-mode loopback --output "$work/verified.tar.gz" --decrypt -- "$2"
    python3 - "$work" <<'PY'
import sys,tarfile,pathlib
root=pathlib.Path(sys.argv[1])
with tarfile.open(root/'verified.tar.gz') as archive:
    for m in archive:
        if not (m.isfile() or m.isdir()) or not m.name.startswith(('etc/','opt/travel-gateway')):
            raise ValueError('Unexpected archive member')
    archive.extractall(root/'review',filter='data')
PY
    echo "Review recovered files in $work/review. Live configuration is unchanged."
    ;;
  *) echo 'Use create or unpack FILE.gpg' >&2; exit 1 ;;
esac
