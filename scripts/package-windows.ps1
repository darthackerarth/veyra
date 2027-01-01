$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$root = Split-Path $PSScriptRoot
Push-Location $root
try {
    $target = 'x86_64-pc-windows-msvc'
    $output = Join-Path $root 'dist'
    $working = Join-Path $root 'target/windows'
    $payload = Join-Path $working 'Veyra'
    New-Item -ItemType Directory -Path $output, $working -Force | Out-Null

    $messages = Join-Path $working 'cargo-build.jsonl'
    cargo build --release --locked --target $target --message-format=json-render-diagnostics > $messages
    $icon = Join-Path $root 'assets/veyra.ico'
    $freeze = @('--noconfirm', '--clean', '--windowed', '--onedir', '--name', 'Veyra',
        '--paths', 'apps/desktop', '--icon', $icon, '--add-data', "${icon}:assets",
        '--hidden-import', 'pystray._win32', '--collect-submodules', 'zeroconf', '--distpath', $working,
        '--workpath', (Join-Path $working 'build'), '--specpath', $working, 'apps/desktop/veyra_desktop.py')
    python -m PyInstaller @freeze
    Copy-Item "target/$target/release/veyra-daemon.exe", LICENSE $payload

    $compiledMetadata = Join-Path $working 'compiled-metadata.json'
    cargo metadata --locked --format-version 1 --filter-platform $target |
        python scripts/select-compiled-rust.py $messages > $compiledMetadata
    Get-Content -Raw $compiledMetadata | python scripts/linux-sbom.py > (Join-Path $output 'veyra-windows-rust.cdx.json')
    Get-Content -Raw $compiledMetadata | python scripts/collect-notices.py (Join-Path $payload 'licenses')
    python scripts/windows-inventory.py (Join-Path $payload 'licenses') > (Join-Path $output 'veyra-windows-desktop.cdx.json')

    $nsis = Join-Path ${env:ProgramFiles(x86)} 'NSIS/makensis.exe'
    $installer = Join-Path $output 'Veyra-Setup-x64.exe'
    & $nsis "/DPAYLOAD=$payload" "/DOUTPUT=$installer" 'packaging/windows/veyra.nsi'
    $wix = Join-Path ${env:ProgramFiles(x86)} 'WiX Toolset v3.14/bin'
    if (Test-Path (Join-Path $wix 'heat.exe')) {
        $files = Join-Path $working 'payload.wxs'
        & (Join-Path $wix 'heat.exe') dir $payload -nologo -ag -srd -sreg -scom -dr INSTALLFOLDER -cg VeyraFiles -var var.Payload -out $files
        $installer = Join-Path $output 'Veyra-x64.msi'
        $mainObject = Join-Path $working 'main.wixobj'
        $filesObject = Join-Path $working 'payload.wixobj'
        & (Join-Path $wix 'candle.exe') -nologo -arch x64 "-dPayload=$payload" -out $filesObject $files
        & (Join-Path $wix 'candle.exe') -nologo -arch x64 "-dAppIcon=$icon" -out $mainObject 'packaging/windows/veyra.wxs'
        & (Join-Path $wix 'light.exe') -nologo -sice:ICE57 -out $installer $mainObject $filesObject
        Remove-Item (Join-Path $output 'Veyra-x64.wixpdb')
    }
    $portable = Join-Path $output 'Veyra-Portable-x64.zip'
    Compress-Archive -Path "$payload/*" -DestinationPath $portable -Force
    Get-ChildItem $output -File |
        Where-Object Extension -in '.exe', '.msi', '.zip', '.json' |
        Sort-Object Name | ForEach-Object {
            '{0}  {1}' -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant(), $_.Name
        } | Set-Content -Encoding ascii (Join-Path $output 'veyra-windows.SHA256SUMS')
} finally {
    Pop-Location
}
