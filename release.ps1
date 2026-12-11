# -*- coding: utf-8 -*-
# IN-code-Pro 一键发布脚本
# 用法：
#   1. 先把 config/settings.py 和 installer.iss 里的版本号改好
#   2. 改好代码，测试通过
#   3. 运行：.\release.ps1 "v3.1.4 发布说明"
#
# 脚本自动完成：
#   - PyInstaller 打包
#   - Inno Setup 编译完整安装包（Setup-{ver}.exe）
#   - 构建增量更新包（update-{ver}.zip，软件内自动更新用）
#   - git add / commit / push
#   - 创建 GitHub Release
#   - 上传两个包到 Release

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
$updateZipName = "update-$version.zip"
$updateZipPath = "$PROJECT_DIR\installer\$updateZipName"

Write-Host "=== 发布 IN-code-Pro $tag ===" -ForegroundColor Cyan

# 1. PyInstaller 打包
Write-Host "`n[1/6] PyInstaller 打包..." -ForegroundColor Yellow
Set-Location $PROJECT_DIR
python -m PyInstaller --noconfirm IN-code-quick.spec
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller 失败"; exit 1 }

# 改名
if (Test-Path "$PROJECT_DIR\dist\IN-code") {
    Remove-Item -Recurse -Force "$PROJECT_DIR\dist\IN-code"
}
Rename-Item "$PROJECT_DIR\dist\IN-code-quick" "IN-code"

# 2. 打包独立 updater.exe 并放到主程序目录
Write-Host "`n[2/6] 打包独立 updater.exe..." -ForegroundColor Yellow
python -m PyInstaller --noconfirm updater.spec
if ($LASTEXITCODE -ne 0) { Write-Error "updater.exe 打包失败"; exit 1 }
Copy-Item "$PROJECT_DIR\dist\updater.exe" "$PROJECT_DIR\dist\IN-code\updater.exe" -Force

# 3. Inno Setup 编译完整安装包
Write-Host "`n[3/6] Inno Setup 编译完整安装包..." -ForegroundColor Yellow
& $ISCC "$PROJECT_DIR\installer.iss"
if ($LASTEXITCODE -ne 0) { Write-Error "Inno Setup 失败"; exit 1 }
if (-not (Test-Path $setupPath)) { Write-Error "安装包不存在: $setupPath"; exit 1 }

$setupSizeMB = [math]::Round((Get-Item $setupPath).Length / 1MB, 1)
Write-Host "  完整安装包: $setupName ($setupSizeMB MB)" -ForegroundColor Green

# 4. 构建增量更新包（update-{ver}.zip）
Write-Host "`n[4/6] 构建增量更新包..." -ForegroundColor Yellow
python -c "
from pathlib import Path
from core.updater import build_update_package
build_update_package(Path(r'$PROJECT_DIR\dist\IN-code'), Path(r'$updateZipPath'), '$version')
print('  增量包构建完成')
"
if (-not (Test-Path $updateZipPath)) { Write-Error "增量包不存在: $updateZipPath"; exit 1 }

$updateSizeMB = [math]::Round((Get-Item $updateZipPath).Length / 1MB, 1)
Write-Host "  增量更新包: $updateZipName ($updateSizeMB MB)" -ForegroundColor Green

# 5. git commit + push
Write-Host "`n[5/6] git 提交并推送..." -ForegroundColor Yellow
git add -A
git commit -m "$tag`: $ReleaseNotes"
if ($LASTEXITCODE -ne 0) {
    Write-Host "  没有新的改动，跳过 commit" -ForegroundColor Gray
}
git push origin main
if ($LASTEXITCODE -ne 0) { Write-Error "git push 失败（代码已 commit，网络恢复后手动 push）"; }

# 6. 创建 GitHub Release
Write-Host "`n[6/6] 创建 GitHub Release..." -ForegroundColor Yellow
$cred = (Get-Content ~/.git-credentials | Select-String "github.com").ToString()
$token = $cred -replace "https://ITNeurn:","" -replace "@github.com",""
$headers = @{ "Authorization" = "Bearer $token"; "Accept" = "application/vnd.github+json" }

$bodyObj = @{
    tag_name = $tag
    name = "$tag - $ReleaseNotes"
    body = "## 更新内容`n$ReleaseNotes`n`n### 下载`n- **完整安装包**（首次安装）：$setupName ($setupSizeMB MB)`n- **增量更新包**（软件内自动更新）：$updateZipName ($updateSizeMB MB)"
}
$bodyJson = $bodyObj | ConvertTo-Json
$resp = Invoke-RestMethod -Uri "https://api.github.com/repos/ITNeurn/IN-code-Pro/releases" -Method Post -Headers $headers -Body $bodyJson -ContentType "application/json"
$releaseId = $resp.id
Write-Host "  Release ID: $releaseId" -ForegroundColor Green

# 7. 上传两个包
Write-Host "`n[7/7] 上传安装包和增量包到 Release..." -ForegroundColor Yellow

$uri1 = "https://uploads.github.com/repos/ITNeurn/IN-code-Pro/releases/$releaseId/assets?name=$setupName"
$resp1 = Invoke-RestMethod -Uri $uri1 -Method Post -Headers $headers -InFile $setupPath -ContentType "application/octet-stream"
Write-Host "  完整安装包: $($resp1.browser_download_url)" -ForegroundColor Green

$uri2 = "https://uploads.github.com/repos/ITNeurn/IN-code-Pro/releases/$releaseId/assets?name=$updateZipName"
$resp2 = Invoke-RestMethod -Uri $uri2 -Method Post -Headers $headers -InFile $updateZipPath -ContentType "application/octet-stream"
Write-Host "  增量更新包: $($resp2.browser_download_url)" -ForegroundColor Green

Write-Host "`n=== 发布完成 ===" -ForegroundColor Green
