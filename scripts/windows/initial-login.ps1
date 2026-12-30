[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9.-]*$')][string]$PiHost,
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z_][a-zA-Z0-9_.-]*$')][string]$UserName,
    [Parameter(Mandatory)][string]$PublicKeyFile
)
$ErrorActionPreference = 'Stop'
$line = (Get-Content -Raw -LiteralPath $PublicKeyFile).Trim()
if ($line -cnotmatch '^(ssh-ed25519 [A-Za-z0-9+/]+={0,2})(?:[ \t]+[^\r\n]*)?$') {
    throw 'Expected a single Ed25519 public key.'
}
# Only the validated key goes into the remote command. Drop any optional comment.
$key = $Matches[1]
Write-Host "Enter the SSH password for $UserName on $PiHost."
ssh -o StrictHostKeyChecking=yes -o PreferredAuthentications=password -l $UserName $PiHost "set -eu; umask 077; mkdir -p .ssh; chmod 700 .ssh; touch .ssh/authorized_keys; chmod 600 .ssh/authorized_keys; grep -Fxq '$key' .ssh/authorized_keys || printf '\n%s\n' '$key' >> .ssh/authorized_keys"
if ($LASTEXITCODE -ne 0) { throw 'Key installation failed.' }
Write-Host 'Key installed. Verify key access in a second session.'
