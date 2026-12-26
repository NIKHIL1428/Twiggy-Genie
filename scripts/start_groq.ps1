# Start Twiggy with Groq; the key is prompted securely and never written to disk.
param(
    [string]$Model = "openai/gpt-oss-20b",
    [ValidateRange(1,65535)][int]$Port = 8000
)

$ErrorActionPreference = "Stop"
# Detect an old server before prompting for a key.
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
try {
    $listener.Start()
} catch {
    throw "Port $Port is already in use. Stop the previous server with Ctrl+C, or run -Port 8001."
} finally {
    $listener.Stop()
}
$variables = @("LLM_BASE_URL","LLM_MODEL","LLM_API_KEY")
$previous = @{}
foreach ($name in $variables) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

$secret = Read-Host "Paste Groq API key (hidden input)" -AsSecureString
if ($secret.Length -eq 0) { throw "API key is required" }
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try {
    $env:LLM_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer).Trim()
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    $secret.Dispose()
}
$env:LLM_BASE_URL = "https://api.groq.com/openai/v1"
$env:LLM_MODEL = $Model

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    Write-Host "Verifying Groq before starting the server..."
    python -m scripts.groq_probe
    if ($LASTEXITCODE -ne 0) { throw "Groq preflight failed. See the safe diagnostic code above." }
    Write-Host "Starting Genie with Groq model: $Model"
    Write-Host "Run python scripts/llm_smoke.py --base http://127.0.0.1:$Port in another terminal."
    python -m uvicorn backend.asgi:app --host 127.0.0.1 --port $Port
} finally {
    Pop-Location
    foreach ($name in $variables) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], "Process")
    }
}
