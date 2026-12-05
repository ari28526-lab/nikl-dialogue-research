#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet(71631,109,130,118,119,120,121,122,71517,71558)]
    [int]$Dataset = 71631,
    [switch]$PreflightOnly,
    [switch]$Download
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($PreflightOnly -and $Download) { throw 'Choose PreflightOnly or Download, not both.' }
$projectRoot = Split-Path -Parent $PSScriptRoot
$pathConfig = Get-Content -LiteralPath (Join-Path $projectRoot 'config\paths.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$pipelinePython = [Environment]::ExpandEnvironmentVariables([string]$pathConfig.pipeline_python)
$runnerPath = Join-Path $projectRoot 'scripts\python\download_aihub_text.py'
$runnerArgs = [Collections.Generic.List[string]]::new()
$runnerArgs.Add($runnerPath)
$runnerArgs.Add('--dataset')
$runnerArgs.Add([string]$Dataset)
if ($Download) { $runnerArgs.Add('--download') }
& $pipelinePython @runnerArgs
if ($LASTEXITCODE -ne 0) { throw 'AI Hub preparation/download stopped. See the message above; no completion claimed.' }
