# Manual release only. Never auto-select a certificate, alter trust, or overwrite a signed file.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Package,
    [Parameter(Mandatory)][ValidatePattern('^[A-Fa-f0-9]{40}$')][string] $Thumbprint,
    [Parameter(Mandatory)][uri] $TimestampUrl,
    [string] $Sdk
)
$ErrorActionPreference = 'Stop'
if (-not $TimestampUrl.IsAbsoluteUri -or $TimestampUrl.Scheme -ne 'https' -or $TimestampUrl.UserInfo) {
    throw 'Supply an approved HTTPS RFC 3161 timestamp URL without credentials.'
}
$inputFile = Get-Item -LiteralPath $Package
if ($inputFile.PSIsContainer -or $inputFile.Name -notmatch '^GeoDesignApp-[0-9.]+-x64\.unsigned\.msix$') {
    throw 'Specify a GeoDesignApp unsigned x64 MSIX produced by build_windows.py.'
}
$output = Join-Path $inputFile.DirectoryName ($inputFile.Name -replace '\.unsigned\.msix$', '.msix')
if (Test-Path -LiteralPath $output) { throw 'A signed release already exists. Do not overwrite it.' }

$certificate = Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint" -ErrorAction SilentlyContinue
$purposes = $certificate.Extensions |
    Where-Object { $_ -is [Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension] } |
    ForEach-Object { $_.EnhancedKeyUsages } | ForEach-Object { $_.Value }
if (-not $certificate -or -not $certificate.HasPrivateKey -or $purposes -notcontains '1.3.6.1.5.5.7.3.3' -or
    $certificate.NotBefore -gt (Get-Date) -or $certificate.NotAfter -lt (Get-Date)) {
    throw 'No valid matching code-signing certificate with a private key in CurrentUser\My.'
}
if (-not $Sdk) {
    $kits = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Windows Kits\10\bin'
    $Sdk = Get-ChildItem -Path "$kits\10.*\x64\signtool.exe" |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty DirectoryName
}
$signTool = (Get-Item -LiteralPath (Join-Path $Sdk 'signtool.exe')).FullName
if ((Get-AuthenticodeSignature -LiteralPath $signTool).Status -ne 'Valid') {
    throw 'Cannot verify the Windows SDK SignTool signature.'
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$temp = Join-Path $inputFile.DirectoryName ("review-" + [guid]::NewGuid().ToString('N') + '.msix')
[IO.File]::Copy($inputFile.FullName, $temp, $false)
try {
    $zip = [IO.Compression.ZipFile]::OpenRead($temp)
    try {
        if ($zip.GetEntry('AppxSignature.p7x')) { throw 'Package is already signed.' }
        $entry = $zip.GetEntry('AppxManifest.xml')
        if (-not $entry -or $entry.Length -gt 65536) { throw 'Unexpected package manifest.' }
        $settings = New-Object System.Xml.XmlReaderSettings
        $settings.DtdProcessing = 'Prohibit'
        $reader = [Xml.XmlReader]::Create($entry.Open(), $settings)
        try {
            $xml = New-Object System.Xml.XmlDocument
            $xml.XmlResolver = $null
            $xml.Load($reader)
        } finally { $reader.Dispose() }
        $identity = $xml.DocumentElement.SelectSingleNode("*[local-name()='Identity']")
        if (-not $identity -or $identity.GetAttribute("Name") -cne 'GeoDesignApp.Desktop' -or
            $identity.GetAttribute("Publisher") -cne $certificate.Subject) {
            throw 'Manifest publisher or name mismatch. Rebuild using the approved certificate subject.'
        }
    } finally { $zip.Dispose() }
    & $signTool sign /fd SHA256 /sha1 $Thumbprint /s My /tr $TimestampUrl.AbsoluteUri /td SHA256 $temp
    if ($LASTEXITCODE -ne 0) { throw 'MSIX signing or timestamping failed.' }
    & $signTool verify /pa /tw /v $temp
    if ($LASTEXITCODE -ne 0) { throw 'MSIX verification failed.' }
    [IO.File]::Move($temp, $output)
    Get-FileHash -LiteralPath $output -Algorithm SHA256
} finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
}
