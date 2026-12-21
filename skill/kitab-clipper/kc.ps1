# Runs one Kitab Clipper engine command and prints its JSON lines.
#   kc.ps1 list
#   kc.ps1 post-texts -InputFile in.json
#   kc.ps1 render <book_id> 60 am_michael cover gentle on en on -OptionsFile options.json
param(
  [Parameter(Mandatory = $true, Position = 0)][string]$Command,
  [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest,
  [string]$InputFile,
  [string]$OptionsFile,
  [string]$AppFolder = $env:KITAB_CLIPPER
)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

if (-not $AppFolder) {
  $key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\KitabClipper"
  if (Test-Path $key) { $AppFolder = (Get-ItemProperty $key).InstallLocation }
}
if (-not $AppFolder) { $AppFolder = Join-Path $env:LOCALAPPDATA "Programs\Kitab Clipper" }

$engine = Join-Path $AppFolder "engine"
$python = Join-Path $AppFolder "python\python.exe"
if (-not (Test-Path $python)) { $python = Join-Path $AppFolder ".venv\Scripts\python.exe" }
if (-not (Test-Path (Join-Path $engine "kitab")) -or -not (Test-Path $python)) {
  '{"ok": false, "error": "Kitab Clipper is not installed on this computer. Get the installer from https://github.com/kitabclipper/kitab-clipper/releases/latest"}'
  exit 1
}

$text = "{}"
if ($InputFile) { $text = [IO.File]::ReadAllText((Resolve-Path $InputFile), [Text.Encoding]::UTF8) }
$all = @($Command) + @($Rest | Where-Object { $_ -ne $null })
# Windows PowerShell drops quotes inside arguments, so they are escaped here.
if ($OptionsFile) { $all += [IO.File]::ReadAllText((Resolve-Path $OptionsFile), [Text.Encoding]::UTF8).Trim() -replace '\s*\r?\n\s*', ' ' }
$line = (@("-E", "-s", "-X", "utf8", "-m", "kitab.api") + $all | ForEach-Object { '"' + ($_ -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"' }) -join " "

$info = New-Object Diagnostics.ProcessStartInfo
$info.FileName = $python
$info.Arguments = $line
$info.WorkingDirectory = $engine
$info.UseShellExecute = $false
$info.CreateNoWindow = $true
$info.RedirectStandardInput = $true
$info.RedirectStandardOutput = $true
$info.StandardOutputEncoding = New-Object System.Text.UTF8Encoding $false
$p = [Diagnostics.Process]::Start($info)
$bytes = (New-Object System.Text.UTF8Encoding $false).GetBytes($text)
$p.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
$p.StandardInput.Close()
while ($null -ne ($out = $p.StandardOutput.ReadLine())) { $out }
$p.WaitForExit()
exit $p.ExitCode
