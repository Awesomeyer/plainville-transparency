#requires -Version 5.1
param([string]$AuthPath = "$env:LOCALAPPDATA\PlainvilleTransparency\kp-sites-auth.clixml")
$ErrorActionPreference = 'Stop'
# Read-Host suppresses terminal echo. Never put credentials in command arguments.
$hidden = Read-Host 'Site credentials JSON (hidden)' -AsSecureString
$data = [pscredential]::new('input', $hidden).GetNetworkCredential().Password | ConvertFrom-Json
if (!$data.service_token -or !$data.upload_token) { throw 'Both Site credentials are required.' }
$directory = Split-Path -Parent $AuthPath
New-Item -ItemType Directory -Path $directory -Force | Out-Null
[pscustomobject]@{
    ServiceToken = ConvertTo-SecureString $data.service_token -AsPlainText -Force
    UploadToken = ConvertTo-SecureString $data.upload_token -AsPlainText -Force
} | Export-Clixml -LiteralPath $AuthPath
Write-Output 'Private Site credentials stored with Windows current-user encryption.'
