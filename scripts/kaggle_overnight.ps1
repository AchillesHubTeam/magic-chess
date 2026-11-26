# Drive the overnight Kaggle pipeline: wait for the data session, then train,
# then run the gate match. Runs detached and logs to kaggle/pipeline.log so the
# whole night can be audited afterwards.
$ErrorActionPreference = "Continue"
Set-Location D:\MagicChess
$env:KAGGLE_API_TOKEN = (Get-Content .kaggle\access_token).Trim()
$log = "kaggle\pipeline.log"

function Log($message) {
    "$(Get-Date -Format "yyyy-MM-dd HH:mm:ss") $message" | Out-File -Append -Encoding utf8 $log
}

function Wait-Kernel($ref, $maxMinutes) {
    $deadline = (Get-Date).AddMinutes($maxMinutes)
    while ((Get-Date) -lt $deadline) {
        $status = kaggle kernels status $ref 2>&1 | Out-String
        $status = $status.Trim()
        Log "$ref -> $status"
        if ($status -match "COMPLETE") { return $true }
        if ($status -match "ERROR|CANCEL") { return $false }
        Start-Sleep -Seconds 300
    }
    Log "$ref timed out"
    return $false
}

Log "pipeline start"
$data = Wait-Kernel "qun1122/mc-data" 800
Log "data finished: $data"
if ($data) { python scripts\kaggle_run.py fetch --stage data 2>&1 | Out-File -Append -Encoding utf8 $log }

python scripts\kaggle_run.py upload 2>&1 | Out-File -Append -Encoding utf8 $log
python scripts\kaggle_run.py push --stage train --train-minutes 240 2>&1 | Out-File -Append -Encoding utf8 $log
$trained = Wait-Kernel "qun1122/mc-train" 660
Log "train finished: $trained"
if ($trained) { python scripts\kaggle_run.py fetch --stage train 2>&1 | Out-File -Append -Encoding utf8 $log }
if (Test-Path "kaggle\out\train\candidate.nnue") {
    python scripts\kaggle_run.py push --stage gate --games 400 --gate-nodes 15000 2>&1 | Out-File -Append -Encoding utf8 $log
    $gated = Wait-Kernel "qun1122/mc-gate" 240
    Log "gate finished: $gated"
    if ($gated) { python scripts\kaggle_run.py fetch --stage gate 2>&1 | Out-File -Append -Encoding utf8 $log }
} else {
    Log "no candidate network; skipping the gate"
}
Log "pipeline done"