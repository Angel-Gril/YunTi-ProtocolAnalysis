#!/usr/bin/env pwsh
#Requires -Version 5.1
<#
.SYNOPSIS
    YunTi-ProtocolAnalysis 一键运行

.DESCRIPTION
    1. 环境自检（python / cryptography）
    2. 从客户端 libapp.so 取内嵌证书 + 反推 OSS XOR 密钥
    3. 全链路：OSS → 登录 → access_key → APXS → YAML
    4. 打印汇总

.EXAMPLE
    .\scripts\local.ps1 -LibApp .\out\libapp.so -OssRaw .\out\oss_raw.bin
    $env:YT_EMAIL="a@b.com"; $env:YT_PASSWORD="***"; .\scripts\local.ps1 -SkipExtract
#>
[CmdletBinding()]
param(
    [string]$LibApp   = "out/libapp.so",
    [string]$OssRaw   = "out/oss_raw.bin",
    [string]$OutDir   = "out",
    [string]$Email    = $env:YT_EMAIL,
    [string]$Password = $env:YT_PASSWORD,
    [switch]$SkipExtract
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    Write-Host "==> 环境自检" -ForegroundColor Cyan
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $py) { throw "找不到 python" }
    Write-Host "    python: $py"
    python -c "import cryptography, sys; print('    cryptography:', cryptography.__version__)" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "    安装 cryptography ..." -ForegroundColor Yellow
        python -m pip install cryptography --quiet
    }

    if (-not $SkipExtract) {
        Write-Host "==> 提取内嵌身份材料" -ForegroundColor Cyan
        python tools/extract_embedded.py --lib $LibApp --out "$OutDir/certs" `
               --payload $OssRaw --key-out "$OutDir/xor_key.txt"
        if ($LASTEXITCODE -ne 0) { throw "提取失败" }
    }

    if (-not $Email -or -not $Password) {
        $Email = Read-Host "账号邮箱"
        $sec = Read-Host "密码" -AsSecureString
        $Password = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    }

    Write-Host "==> 拉取订阅" -ForegroundColor Cyan
    python src/fetch_all.py --email $Email --password $Password --out $OutDir
    if ($LASTEXITCODE -ne 0) { throw "拉取失败" }

    Write-Host "==> 汇总" -ForegroundColor Cyan
    $yaml = Join-Path $OutDir "sub.yaml"
    if (Test-Path $yaml) {
        $bytes = (Get-Item $yaml).Length
        $nodes = (Select-String -Path $yaml -Pattern '^\s*- \{' | Measure-Object).Count
        Write-Host ("    输出: {0} ({1:N0} B, {2} 节点)" -f $yaml, $bytes, $nodes) -ForegroundColor Green
    }
}
finally {
    Pop-Location
}
