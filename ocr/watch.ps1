param([string]$Url = "http://127.0.0.1:8081/metrics")
while ($true) {
    $data = Invoke-RestMethod -Uri $Url -ErrorAction Stop
    Clear-Host
    $data | Select-Object backend,model,status,stage,current_page,last_page,current_page_s,completed,elapsed_s,avg_page_s,tables,formulas | Format-List
    $data.pages | Select-Object page,page_s,render_s,inference_s,tables,formulas | Format-Table -AutoSize
    Start-Sleep -Seconds 2
}
