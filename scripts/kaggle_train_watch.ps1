# Log the training kernel status until it finishes, so the overnight run can be
# reconstructed afterwards.
$ErrorActionPreference = "Continue"
Set-Location D:\MagicChess
$env:KAGGLE_API_TOKEN = (Get-Content .kaggle\access_token).Trim()
$log = "kaggle\train-watch.log"
$deadline = (Get-Date).AddHours(14)
while ((Get-Date) -lt $deadline) {
    $status = (kaggle kernels status qun1122/mc-train 2>&1 | Out-String).Trim()
    "$(Get-Date -Format "yyyy-MM-dd HH:mm:ss") $status" | Out-File -Append -Encoding utf8 $log
    if ($status -match "COMPLETE|ERROR|CANCEL") { break }
    Start-Sleep -Seconds 600
}