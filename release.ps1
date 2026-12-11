# -*- coding: utf-8 -*-
# IN-code-Pro 一键发布脚本
# 用法：
#   1. 先把 config/settings.py 和 installer.iss 里的版本号改好
#   2. 改好代码，测试通过
#   3. 运行：.\release.ps1 "v3.1.4 发布说明"
#
# 脚本自动完成：
#   - PyInstaller 打包
#   - Inno Setup 编译安装包
#   - git add / commit / push
#   - 创建 GitHub Release
#   - 上传安装包到 Release

param(
    [Parameter(Mandatory=$true)]
    [string]$ReleaseNotes
)

$ErrorActionPreference = "Stop"
$PROJECT_DIR = "c:\Users\PC\Desktop\IN-code-Pro"
$ISCC = "C:\Users\PC\AppData\Local\Programs\Inno Setup 6\ISCC.exe"

# 从代码里读版本号
$settingsContent = Get-Content "$PROJECT_DIR\config\settings.py" -Raw
$versionMatch = [regex]::Match($settingsContent, 'APP_VERSION\s*=\s*"([\d.]+)"')
if (-not $versionMatch.Success) {
    Write-Error "无法从 config/settings.py 读取版本号"
    exit 1
}
$version = $versionMatch.Groups[1].Value
$tag = "v$version"
$setupName = "IN-code-Pro-Setup-$version.exe"
$setupPath = "$PROJECT_DIR\installer\$setupName"

Write-Host "=== 发布 IN-code-Pro $tag ===" -ForegroundColor Cyan

# 1. PyInstaller 打包
Write-Host "`n[1/5] PyInstaller 打包..." -ForegroundColor Yellow
Set-Location $PROJECT_DIR
python -m PyInstaller --noconfirm IN-code-quick.spec
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller 失败"; exit 1 }

# 改名
if (Test-Path "$PROJECT_DIR\dist\IN-code") {
    Remove-Item -Recurse -Force "$PROJECT_DIR\dist\IN-code"
}
Rename-Item "$PROJECT_DIR\dist\IN-code-quick" "IN-code"

# 2. Inno Setup 编译安装包
Write-Host "`n[2/5] Inno Setup 编译安装包..." -ForegroundColor Yellow
& $ISCC "$PROJECT_DIR\installer.iss"
if ($LASTEXITCODE -ne 0) { Write-Error "Inno Setup 失败"; exit 1 }
if (-not (Test-Path $setupPath)) { Write-Error "安装包不存在: $setupPath"; exit 1 }

$sizeMB = [math]::Round((Get-Item $setupPath).Length / 1MB, 1)
Write-Host "  安装包: $setupName ($sizeMB MB)" -ForegroundColor Green

# 3. git commit + push
Write-Host "`n[3/5] git 提交并推送..." -ForegroundColor Yellow
git add -A
git commit -m "$tag`: $ReleaseNotes"
if ($LASTEXITCODE -ne 0) {
    Write-Host "  没有新的改动，跳过 commit" -ForegroundColor Gray
}
git push origin main
if ($LASTEXITCODE -ne 0) { Write-Error "git push 失败"; exit 1 }

# 4. 创建 GitHub Release
Write-Host "`n[4/5] 创建 GitHub Release..." -ForegroundColor Yellow
$cred = (Get-Content ~/.git-credentials | Select-String "github.com").ToString()
$token = $cred -replace "https://ITNeurn:","" -replace "@github.com",""
$headers = @{ "Authorization" = "Bearer $token"; "Accept" = "application/vnd.github+json" }

$bodyObj = @{
    tag_name = $tag
    name = "$tag - $ReleaseNotes"
    body = "## 更新内容`n$ReleaseNotes`n`n### 安装包`n- $setupName ($sizeMB MB)"
}
$bodyJson = $bodyObj | ConvertTo-Json
$resp = Invoke-RestMethod -Uri "https://api.github.com/repos/ITNeurn/IN-code-Pro/releases" -Method Post -Headers $headers -Body $bodyJson -ContentType "application/json"
$releaseId = $resp.id
Write-Host "  Release ID: $releaseId" -ForegroundColor Green

# 5. 上传安装包到 Release
Write-Host "`n[5/5] 上传安装包到 Release..." -ForegroundColor Yellow
$uri = "https://uploads.github.com/repos/ITNeurn/IN-code-Pro/releases/$releaseId/assets?name=$setupName"
$resp2 = Invoke-RestMethod -Uri $uri -Method Post -Headers $headers -InFile $setupPath -ContentType "application/octet-stream"
Write-Host "`n=== 发布完成 ===" -ForegroundColor Green
Write-Host "下载地址: $($resp2.browser_download_url)" -ForegroundColor Cyan
