# Run from any directory. Missing tools and failed checks both stop the run.
[CmdletBinding()]
param(
    [ValidateSet('All', 'Python', 'Rust')]
    [string]$Scope = 'All'
)

$ErrorActionPreference = 'Stop'

function Invoke-CitiesSpireLint {
    param([string]$Tool, [string[]]$Arguments)
    Write-Host "> $Tool $Arguments"
    & $Tool @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Tool $Arguments failed with exit code $LASTEXITCODE"
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Scope -in 'All', 'Python') {
        Invoke-CitiesSpireLint ruff @('check', '.')
        Invoke-CitiesSpireLint ruff @('format', '--check', '.')
        Invoke-CitiesSpireLint pyright
    }
    if ($Scope -in 'All', 'Rust') {
        Invoke-CitiesSpireLint cargo @('fmt', '--all', '--check')
        Invoke-CitiesSpireLint cargo @('clippy', '--workspace', '--all-targets', '--all-features', '--frozen', '--', '-D', 'warnings')
    }
}
finally {
    Pop-Location
}
