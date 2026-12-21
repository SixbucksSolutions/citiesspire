# Build on Windows. Expose only the static release and a new results directory
# to the Linux run. Neither the runner nor the simulation starts Python.
[CmdletBinding()]
param(
    [string]$Distribution = 'Ubuntu',
    [string]$OutputDirectory = (Join-Path $PSScriptRoot ('.private/commute-' + [guid]::NewGuid()))
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function ConvertTo-CommuteLinuxPath([string]$Path) {
    $linux = wsl.exe -d $Distribution --exec wslpath -a -u $Path
    if ($LASTEXITCODE -ne 0 -or !$linux -or !$linux.StartsWith('/')) {
        throw "Cannot map $Path into WSL"
    }
    return $linux
}

function Invoke-CommuteSandbox([string[]]$Mounts, [string[]]$Command) {
    wsl.exe -d $Distribution --exec bwrap --die-with-parent --unshare-all --clearenv `
        --ro-bind $binary /case --proc /proc --dev /dev @Mounts /case @Command
    if ($LASTEXITCODE -ne 0) {
        throw "Standalone commute failed. Inspect $folder before starting a new run."
    }
}

$dest = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
if (Test-Path -LiteralPath $dest) { throw 'Select a new output directory' }
$previous = $env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER = 'rust-lld'
    $build = cargo build --release --frozen -p traffic-case --target x86_64-unknown-linux-musl --message-format=json
    if ($LASTEXITCODE -ne 0) { throw 'Offline Linux build failed' }
    $artifacts = @($build | ConvertFrom-Json | Where-Object {
        $_.reason -eq 'compiler-artifact' -and $_.target.name -eq 'traffic-case' -and $_.executable
    })
    if ($artifacts.Count -ne 1) { throw 'Expected one traffic-case executable' }
    $binary = ConvertTo-CommuteLinuxPath $artifacts[0].executable
    $folder = (New-Item -ItemType Directory -Path $dest).FullName
    $run = (New-Item -ItemType Directory -Path (Join-Path $folder 'run')).FullName
    $check = (New-Item -ItemType Directory -Path (Join-Path $folder 'verify')).FullName
    $output = ConvertTo-CommuteLinuxPath $run
    $verification = ConvertTo-CommuteLinuxPath $check
    $summary = Invoke-CommuteSandbox -Mounts @('--bind', $output, '/out') `
        -Command @('--commute-check', '/out/commute') | ConvertFrom-Json
    $verified = Invoke-CommuteSandbox -Mounts @('--ro-bind', $output, '/original', '--bind', $verification, '/out') `
        -Command @('--commute-verify', '/original/commute', '/out/comparison') | ConvertFrom-Json
    if ($summary.passed -ne $true -or $verified.passed -ne $true -or $summary.host.build -ne 'release' -or
        $summary.host.os -ne 'linux' -or $summary.runs.Count -ne 6 -or !$summary.host.cpu) {
        throw "Incomplete Linux evidence in $folder"
    }
    foreach ($sample in $summary.runs) {
        if ($sample.peak_kib -le 0 -or $sample.native_ns -le 0) { throw 'Missing Linux measurements' }
    }
    Write-Host "$($summary.host.cpu)  /  $($summary.host.arch)  /  Linux  /  $($summary.host.parallelism) available"
    $summary.runs | Format-Table stage, workers, steps, native_ns, output_ns, process_ns, peak_kib | Out-Host
    Write-Host 'Verified full runs, both saves and both restarts in a second sandbox.'
    Join-Path $run 'commute'
} finally {
    $env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER = $previous
    Pop-Location
}
