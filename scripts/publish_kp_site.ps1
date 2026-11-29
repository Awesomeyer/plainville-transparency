#requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [string]$PythonPath = "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
    [string]$AuthPath = "$env:LOCALAPPDATA\PlainvilleTransparency\kp-sites-auth.clixml",
    [switch]$VerifyOnly
)
$ErrorActionPreference = 'Stop'
$savedService = $env:KP_SITE_SERVICE_TOKEN
$savedUpload = $env:KP_SITE_UPLOAD_TOKEN
try {
    $auth = Import-Clixml -LiteralPath $AuthPath
    $env:KP_SITE_SERVICE_TOKEN = [pscredential]::new('service', $auth.ServiceToken).GetNetworkCredential().Password
    $env:KP_SITE_UPLOAD_TOKEN = [pscredential]::new('upload', $auth.UploadToken).GetNetworkCredential().Password
    $publishArgs = @('-B', '-m', 'scripts.publish_kp_site', '--directory', $OutputDirectory)
    if ($VerifyOnly) { $publishArgs += '--verify-only' }
    & $PythonPath @publishArgs
    $result = $LASTEXITCODE
}
finally {
    $env:KP_SITE_SERVICE_TOKEN = $savedService
    $env:KP_SITE_UPLOAD_TOKEN = $savedUpload
}
exit $result
