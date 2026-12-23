# QuickBite demo data: restaurants, drivers and (optionally) sample orders, added through the APIs.
# Safe to run again: anything that already exists is skipped.
#   .\scripts\seed-demo-data.ps1               -> restaurants + drivers
#   .\scripts\seed-demo-data.ps1 -WithOrders   -> also 3 sample orders
param(
    [string]$ManagementApi = "http://localhost:8002",
    [string]$OrderApi = "http://localhost:8000",
    [string]$Pin = "1234",
    [switch]$WithOrders
)

# Emojis are built from their codes, so the file works in any PowerShell encoding
function Emoji([int]$code) { [char]::ConvertFromUtf32($code) }

function Send-Json([string]$Method, [string]$Url, $Body, [hashtable]$Headers = @{}) {
    $json = $Body | ConvertTo-Json -Depth 5
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
    try {
        Invoke-RestMethod -Method $Method -Uri $Url -Headers $Headers -ContentType "application/json; charset=utf-8" -Body $bytes | Out-Null
        return "added"
    } catch {
        $status = $_.Exception.Response.StatusCode.value__
        if ($status -eq 409) { return "already exists" }
        return "FAILED ($status) $($_.ErrorDetails.Message)"
    }
}

# 0. Are the APIs running?
try {
    Invoke-RestMethod "$ManagementApi/health" | Out-Null
} catch {
    Write-Host "The Management API is not reachable at $ManagementApi. Start Docker and run 'docker compose up -d' in infra first." -ForegroundColor Red
    exit 1
}
$admin = @{ "X-Admin-Pin" = $Pin }

# 1. Restaurants (the 3 originals are created automatically by the Management API)
$restaurants = @(
    @{ name = "Shawarma House"; emoji = (Emoji 0x1F32F); menu = @("Chicken Shawarma", "Beef Shawarma", "Falafel Wrap") },
    @{ name = "Kabsa Corner";   emoji = (Emoji 0x1F35B); menu = @("Chicken Kabsa", "Lamb Mandi", "Saleeg") }
)
Write-Host "`nRestaurants" -ForegroundColor Cyan
foreach ($r in $restaurants) {
    $result = Send-Json "POST" "$ManagementApi/admin/restaurants" $r $admin
    Write-Host ("  {0,-16} {1}" -f $r.name, $result)
}

# 2. Drivers
$drivers = @(
    @{ id = "sami"; restaurants = @("pizza-palace", "burger-barn") },
    @{ id = "ali";  restaurants = @("pizza-palace", "shawarma-house") },
    @{ id = "mona"; restaurants = @("sushi-spot", "kabsa-corner") }
)
Write-Host "`nDrivers" -ForegroundColor Cyan
foreach ($d in $drivers) {
    $result = Send-Json "POST" "$ManagementApi/admin/drivers" $d $admin
    Write-Host ("  {0,-16} {1}" -f $d.id, $result)
}

# 3. Sample orders (only with -WithOrders, because orders are never "already there")
if ($WithOrders) {
    $orders = @(
        @{ restaurant = "pizza-palace"; customer_name = "Sara";   delivery_address = "Olaya Street, Riyadh";  items = @(@{ name = "Margherita"; quantity = 2 }) },
        @{ restaurant = "burger-barn";  customer_name = "Khalid"; delivery_address = "King Fahd Road, Riyadh"; items = @(@{ name = "Double Burger"; quantity = 1 }, @{ name = "Fries"; quantity = 2 }) },
        @{ restaurant = "sushi-spot";   customer_name = "Noura";  delivery_address = "Tahlia Street, Jeddah"; items = @(@{ name = "Salmon Roll"; quantity = 3 }) }
    )
    Write-Host "`nSample orders" -ForegroundColor Cyan
    foreach ($o in $orders) {
        $result = Send-Json "POST" "$OrderApi/orders" $o
        Write-Host ("  {0,-16} {1}" -f "$($o.customer_name) @ $($o.restaurant)", $result)
    }
}

Write-Host "`nDone. Open Manage -> Restaurants and Drivers in the app (pull down to refresh)." -ForegroundColor Green
Write-Host "New restaurants become orderable once their Service Bus topic exists (restart Service Bus if they show 'waiting for restart')."