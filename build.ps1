# H3 動画スタジオの EXE を作る。NAS 上では遅く、PyInstaller の作業先は出力と同じドライブが要るので
# 作業と出力はローカルの $Out に置く。
# 使い方: powershell -ExecutionPolicy Bypass -File build.ps1 [-Out <出力先>] [-Python <python.exe>]
param(
    [string]$Out = "$env:LOCALAPPDATA\h3studio_build",
    [string]$Python = ""
)
$ErrorActionPreference = "Stop"

# 使う Python を決める（指定がなければ py -3.10、なければ PATH の python）
if ($Python -ne "") {
    $py = @($Python)
} else {
    $py = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        # 3.10 が無い PC では py が失敗するので、エラー停止を一時的にやめて終了コードで判断する
        $oldEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & py -3.10 -c "import sys" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $py = @("py", "-3.10") }
        } catch { }
        $ErrorActionPreference = $oldEap
    }
    if ($null -eq $py -and (Get-Command python -ErrorAction SilentlyContinue)) { $py = @("python") }
    if ($null -eq $py) { throw "Python 3.10 が見つかりません。-Python で python.exe の場所を指定してください。" }
}
Write-Host ("使う Python: " + ($py -join " "))
$pyExe = $py[0]
$pyArgs = @()
if ($py.Count -gt 1) { $pyArgs = $py[1..($py.Count - 1)] }

$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# EXE を作るのに要る部品が入っているか、先に確かめる
$oldEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $pyExe @pyArgs -c "import PIL, PyInstaller, pytest" 2>$null | Out-Null
$depsOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $oldEap
if (-not $depsOk) {
    throw ("Pillow・PyInstaller・pytest のどれかが入っていません。次のコマンドで入れてください: " +
           ($py -join " ") + " -m pip install -r `"$root\requirements-dev.txt`"")
}
& $pyExe @pyArgs -m pytest -q "$root\tests"
if ($LASTEXITCODE -ne 0) { throw "テストが通らないので EXE を作りません" }
# テストで出来た __pycache__（作業場所のパスを含む古い .pyc）を EXE に入れない
Get-ChildItem "$root\h3studio\scripts" -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
& $pyExe @pyArgs -m PyInstaller --noconfirm --onefile --windowed --name "H3動画スタジオ" `
  --distpath "$Out\dist" --workpath "$Out\work" --specpath "$Out" `
  --paths "$root" --add-data "$root\h3studio\scripts;h3studio\scripts" "$root\main.py"
if ($LASTEXITCODE -ne 0) { throw "EXE を作れませんでした" }
Get-Item "$Out\dist\H3動画スタジオ.exe" | Select-Object FullName, Length, LastWriteTime
