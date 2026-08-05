# Installazione locale: venv dedicato + comando CLI nel PATH utente.
#
# Uso:
#   .\install.ps1
#
# Dopo l'installazione, apri un nuovo terminale e lancia:
#   run_research --manufacturer VBC --model "C2/C" --profile cimatrice -o results/vbc_c2c.json

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallRoot = Join-Path $env:LOCALAPPDATA "tavily-firecrawl-mcp-pipeline"
$VenvPath = Join-Path $InstallRoot ".venv"
$ScriptsPath = Join-Path $VenvPath "Scripts"

Write-Host "Progetto:   $ProjectRoot"
Write-Host "Install in: $InstallRoot"

New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null

if (-not (Test-Path (Join-Path $VenvPath "Scripts\python.exe"))) {
    Write-Host "Creo venv..."
    python -m venv $VenvPath
}

$Python = Join-Path $ScriptsPath "python.exe"
$Pip = Join-Path $ScriptsPath "pip.exe"

Write-Host "Aggiorno pip..."
& $Python -m pip install --upgrade pip setuptools wheel | Out-Null

Write-Host "Installo tavily-firecrawl-mcp-pipeline..."
& $Pip install $ProjectRoot

# profiles/ e schemas/ sono risolti a runtime come sibling di pipeline/ e models/
# (Path(__file__).parent.parent). Dopo pip install vanno copiati in site-packages.
$SitePackages = & $Python -c "import site; print(site.getsitepackages()[0])"
foreach ($RelDir in @("profiles", "schemas")) {
    $Source = Join-Path $ProjectRoot $RelDir
    $Target = Join-Path $SitePackages $RelDir
    if (-not (Test-Path $Source)) {
        throw "Directory dati mancante: $Source"
    }
    if (Test-Path $Target) {
        Remove-Item $Target -Recurse -Force
    }
    Copy-Item $Source $Target -Recurse -Force
    Write-Host "Copiato $RelDir in: $Target"
}

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
$PathEntries = @()
if ($UserPath) {
    $PathEntries = $UserPath -split ";" | Where-Object { $_ -and $_.Trim() -ne "" }
}

if ($PathEntries -notcontains $ScriptsPath) {
    Write-Host "Aggiungo al PATH utente: $ScriptsPath"
    $NewPath = ($PathEntries + $ScriptsPath) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    $env:Path = "$env:Path;$ScriptsPath"
} else {
    Write-Host "Il PATH utente contiene gia' $ScriptsPath"
}

Write-Host ""
Write-Host "Installazione completata."
Write-Host ""
Write-Host "Apri un NUOVO terminale, poi prova:"
Write-Host "  run_research --help"
Write-Host ""
Write-Host "Esempio:"
Write-Host '  run_research --manufacturer VBC --model "C2/C" --market Italy --profile cimatrice --official-domain vbcitalia.com --max-turns 6 -o results/vbc_c2c.json'
Write-Host ""
Write-Host "Imposta le chiavi API prima dell'uso (oppure copia .env.example in .env nella cwd):"
Write-Host '  $env:TAVILY_API_KEY = "..."'
Write-Host '  $env:FIRECRAWL_API_KEY = "fc-..."'
Write-Host '  $env:OPENAI_API_KEY = "sk-..."'
Write-Host ""
Write-Host "Per disinstallare:"
Write-Host "  $Pip uninstall tavily-firecrawl-mcp-pipeline"
Write-Host "  (opzionale) rimuovi $InstallRoot e togli $ScriptsPath dal PATH utente"
