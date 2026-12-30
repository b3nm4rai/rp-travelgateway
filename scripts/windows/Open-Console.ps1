[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9.-]*$')][string]$PiHost,
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z_][a-zA-Z0-9_.-]*$')][string]$UserName,
    [Parameter(Mandatory)][string]$IdentityFile
)
$ErrorActionPreference = 'Stop'
Write-Host 'After SSH connects, open https://127.0.0.1:8443/ on this computer.'
Write-Host 'Keep this window open. Press Ctrl+C to stop the tunnel.'
ssh -o ExitOnForwardFailure=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -i $IdentityFile -N -L 127.0.0.1:8443:127.0.0.1:8443 -l $UserName $PiHost
if ($LASTEXITCODE -ne 0) { throw 'SSH tunnel failed or closed.' }
