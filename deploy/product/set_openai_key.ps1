# Owner only: stores the OpenAI API key as a new version of the secret openai-api-key.
# Run it in your own PowerShell 7 window. The key is typed hidden and goes straight to gcloud's
# standard input: not in the command line, the history, a file or the output.
$ErrorActionPreference = "Stop"
$secure = Read-Host -AsSecureString "OpenAI API key (hidden)"
$key = [System.Net.NetworkCredential]::new("", $secure).Password.Trim()
if ($key -notmatch '^sk-[A-Za-z0-9_\-]{20,}$') { throw "This does not look like an OpenAI API key; nothing was stored." }
$psi = [System.Diagnostics.ProcessStartInfo]::new("cmd.exe", "/d /c gcloud secrets versions add openai-api-key --project=scholarlens-dev --data-file=- --format=value(name)")
$psi.RedirectStandardInput = $true
$psi.StandardInputEncoding = [System.Text.Encoding]::ASCII
$psi.UseShellExecute = $false
$p = [System.Diagnostics.Process]::Start($psi)
$p.StandardInput.Write($key)   # no trailing newline
$p.StandardInput.Close()
$p.WaitForExit()
Remove-Variable key, secure
if ($p.ExitCode -ne 0) { throw "gcloud failed ($($p.ExitCode)); nothing was stored." }
Write-Host "Stored. Tell Claude only the version number shown above, never the key."
